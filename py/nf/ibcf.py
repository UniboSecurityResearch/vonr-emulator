#!/usr/bin/env python3
"""IBCF of an operator of the 5G-roaming lab: the SIP border of its IMS network towards the other operators
(TS 23.228 clause 4.14, TS 24.229 clause 5.10), a stateless proxy with network topology hiding, on the IMS
segment of the operator and on the inter-operator network (ipx). From the IBCF of the 5G-MCPTT lab.

Routing (the border policy of the lab):
  - initial requests from this network: only to the IMS domains of the other operators (/etc/lab.env), to the
    IBCF of that operator; from another operator: only to the domain of this network, to its I-CSCF (which
    locates the user with a LIR to the HSS);
  - REGISTER of a user of another operator roaming here (from the P-CSCF of this network): the IBCF adds itself
    to the Path and sends it to the IBCF of the home operator; REGISTER of a user of this network roaming
    elsewhere (from the peer): it adds itself to the Path and sends it to the I-CSCF. In the 200 OK it adds
    itself in front of the Service-Route (TS 24.229 clauses 5.10.2.1, 5.10.3);
  - requests with a Route (route sets of the dialogs, Service-Route, Path): loose routing (RFC 3261 clause
    16.4), after its own entries;
  - INVITE, SUBSCRIBE, REFER: Record-Route with the addresses of its two interfaces.

Network topology hiding, THIG (TS 24.229 clause 5.10.4), when IBCF_THIG=1 (default): in the messages that leave
for another operator, each run of consecutive entries of Via, Record-Route, Path and Service-Route added by
entities of this network (its lab networks and UE pool, its domain) becomes one entry with an encrypted host
name, <token>.thig.<IMS domain>, and tokenized-by=<IMS domain> (clause 5.10.4.2); in the messages from the
other operators the IBCF puts its own entries back (clause 5.10.4.3). The tokens carry all the state, so the IBCF
is stateless (AES-128-GCM, a test key of the lab derived from the domain unless IBCF_THIG_KEY is given).

Stateless proxy (RFC 3261 clause 16.11), except for the 100 Trying: it answers every INVITE with its own and
drops the 100s of the next hop. The branch of its Via is derived from the one of the incoming request;
retransmissions and timers stay with the stateful elements at the two sides. Transport: UDP and TCP (the
responses on the connection of the request, whose number is in the cid parameter of its Via).
"""
import hashlib
import base64
import ipaddress
import os
import re
import select
import signal
import socket
import sys
import time
import zlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # py/: imslab
from imslab import faults, runlog, sip as s  # noqa: E402

PORT = 5060
TOPOLOGY = ("Via", "Record-Route", "Route", "Path", "Service-Route")
DIALOG_METHODS = ("INVITE", "SUBSCRIBE", "REFER")
THIG_LABEL = "thig"
FLAG_REVERSE, FLAG_ZLIB = 1, 2           # flags byte of the plaintext of a token


def frames(buf):
    """Complete SIP messages at the start of a TCP stream (Content-Length framing, RFC 3261 clause 18.3)
    and the rest of the buffer; the CRLF keep-alives are dropped."""
    out = []
    while True:
        buf = buf.lstrip(b"\r\n")
        end = buf.find(b"\r\n\r\n")
        if end < 0:
            return out, buf
        m = re.search(rb"(?im)^(?:content-length|l)[ \t]*:[ \t]*(\d+)", buf[:end])
        total = end + 4 + (int(m.group(1)) if m else 0)
        if len(buf) < total:
            return out, buf
        out.append(buf[:total])
        buf = buf[total:]


def log(msg):
    print(time.strftime("%H:%M:%S ") + msg, flush=True)


def values(msg, name):
    """All the entries of a header (several lines, comma-separated values)."""
    out = []
    for k, v in msg.headers:
        if k.lower() == name.lower():
            out += s.split_values(v)
    return out


def set_values(msg, name, entries):
    """The header with these entries, one per line, at its position (removed if there are none)."""
    msg.set_values(name, entries)


def entry_host(name, entry):
    """Host of a Via entry (sent-by) or of a URI entry (Route, Record-Route, Path, Service-Route)."""
    if name == "Via":
        m = re.match(r"SIP/2\.0/\w+\s+(\[[^\]]+\]|[^;:\s]+)", entry)
        return m.group(1) if m else ""
    hp = s.uri_hostport(s.uri_of(entry))
    return hp[0] if hp else ""


def is_ip(host):
    try:
        ipaddress.ip_address(host.strip("[]"))
        return True
    except ValueError:
        return False


class Thig:
    """Topology hiding of TS 24.229 clause 5.10.4: hide() replaces each run of consecutive entries of
    the hiding network with one token, reveal() puts back the entries of the tokens of this IBCF."""

    def __init__(self, key, domain, nets, names):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        self.aead = AESGCM(key)
        self.domain = domain
        self.suffix = f".{THIG_LABEL}.{domain}".lower()
        self.nets = [ipaddress.ip_network(n, strict=False) for n in nets]
        self.names = [n.lower() for n in names if n]

    def hidden(self, host):
        """True for an address or a name of the hiding network (not a token)."""
        host = host.strip("[]").lower()
        if not host or host.endswith(self.suffix):
            return False
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            return any(host == n or host.endswith("." + n) for n in self.names)
        return any(ip in n for n in self.nets)

    def seal(self, entries, reverse):
        """Host name with the entries encrypted: base32 labels of at most 60 characters + suffix. The
        plaintext is a flags byte (FLAG_REVERSE, FLAG_ZLIB) and the entries, one per line, compressed
        when that makes them shorter (the Path of a registration must stay short, see the opensips image)."""
        text = "\n".join(entries).encode()
        packed = zlib.compress(text, 9)
        flags = FLAG_REVERSE if reverse else 0
        if len(packed) < len(text):
            flags, text = flags | FLAG_ZLIB, packed
        nonce = os.urandom(12)
        sealed = self.aead.encrypt(nonce, bytes([flags]) + text, self.domain.encode())
        b32 = base64.b32encode(nonce + sealed).decode().rstrip("=").lower()
        return ".".join(b32[i:i + 60] for i in range(0, len(b32), 60)) + self.suffix

    def open(self, host):
        """(entries, reverse) of a token of this IBCF, None for any other host."""
        host = host.lower()
        if not host.endswith(self.suffix):
            return None
        b32 = host[:-len(self.suffix)].replace(".", "").upper()
        try:
            raw = base64.b32decode(b32 + "=" * (-len(b32) % 8))
            plain = self.aead.decrypt(raw[:12], raw[12:], self.domain.encode())
            flags, text = plain[0], plain[1:]
            if flags & FLAG_ZLIB:
                text = zlib.decompress(text)
            return text.decode().split("\n"), bool(flags & FLAG_REVERSE)
        except Exception:
            return None

    def token(self, name, entries, reverse=False):
        host = self.seal(entries, reverse)
        if name == "Via":
            return f"SIP/2.0/UDP {host};tokenized-by={self.domain}"
        return f"<sip:{host};lr;tokenized-by={self.domain}>"

    def hide(self, name, entries, reverse=False):
        """Entries with each run of consecutive hidden entries replaced by one token (clause 5.10.4.2:
        the order is kept, separate runs give separate tokens)."""
        out, run = [], []
        for e in entries + [None]:
            if e is not None and self.hidden(entry_host(name, e)):
                run.append(e)
                continue
            if run:
                out.append(self.token(name, run, reverse))
                run = []
            if e is not None:
                out.append(e)
        return out

    def reveal(self, name, entries):
        """Entries with the tokens of this IBCF decrypted (clause 5.10.4.3). In a Route the entries of
        a token made from the Record-Route of a response come back in reverse order."""
        out = []
        for e in entries:
            opened = self.open(entry_host(name, e))
            if opened is None:
                out.append(e)
                continue
            items, reverse = opened
            out += list(reversed(items)) if (reverse and name == "Route") else items
        return out


class Ibcf:
    def __init__(self, env, send):
        self.in_ip, self.out_ip = env["IBCF_IP"], env["IBCF_IPX_IP"]
        self.icscf = (env["ICSCF_IP"], 4060)
        self.own_domains = {env["IMS_DOMAIN"].lower()}
        # IMS domain -> address of the IBCF of every other operator on ipx
        self.peers = {}
        for o in env["OPERATORS"].split():
            if o != env["OP"]:
                self.peers[env[f"{o.upper()}_IMS_DOMAIN"].lower()] = env[f"{o.upper()}_IBCF_IPX_IP"]
        self.peer_ips = set(self.peers.values())
        self.send = send                 # send(side, data, (ip, port)), side "in" or "out"
        self.faults = None
        self.forgotten = {}              # Call-ID of a call whose state is lost (fault "forget") -> time
        self.rejected = {}               # branch of an INVITE answered here with a final response -> time
        self.nets = [env["LAB_NETWORK"], env["UE_IPV4_IMS"]]
        self.thig = None
        if env.get("IBCF_THIG", "1") == "1":
            key = env.get("IBCF_THIG_KEY") or hashlib.sha256(f"5g-roaming-thig-{env['IMS_DOMAIN']}".encode()
                                                              ).hexdigest()[:32]
            self.thig = Thig(bytes.fromhex(key), env["IMS_DOMAIN"], self.nets, [env["IMS_DOMAIN"]])

    # ------------------------------------------------------------ helpers
    def is_me(self, entry, name="Route"):
        host = entry_host(name, entry)
        return host in (self.in_ip, self.out_ip)

    def own_address(self, host):
        """True for an address of this IMS network (IBCF_HIDDEN_NETS)."""
        try:
            ip = ipaddress.ip_address(host.strip("[]"))
        except ValueError:
            return False
        return any(ip in ipaddress.ip_network(n, strict=False) for n in self.nets)

    def side(self, addr):
        """Interface towards an address: "out" for the IBCF of another operator, "in" for this network."""
        return "out" if addr[0] in self.peer_ips else "in"

    def iface_ip(self, side):
        return self.out_ip if side == "out" else self.in_ip

    def transmit(self, side, data, dest, conn=None):
        """send() of the main loop: over UDP, or over a TCP connection (its number, or "tcp" for a new
        one to dest)."""
        if conn is None:
            self.send(side, data, dest)
        else:
            self.send(side, data, dest, conn)

    def reply(self, req, src, code, reason, conn=None):
        if req.method == "INVITE":
            # the ACK of this final response ends here (hop by hop), not at the next hop
            now = time.time()
            self.rejected = {b: t for b, t in self.rejected.items() if now - t < 64}
            self.rejected[req.branch] = now
        resp = req.response(code, reason, to_tag=s.gen_tag())
        log(f"[{req.call_id}] {req.method} {req.ruri}: {code} {reason}")
        self.transmit(self.side(src), resp.to_bytes(), req.top_via_addr() or src, conn)

    def reveal_all(self, msg):
        for name in TOPOLOGY:
            entries = values(msg, name)
            if entries:
                opened = self.thig.reveal(name, entries)
                if opened != entries:
                    set_values(msg, name, opened)

    def hide(self, msg, names, reverse_rr=False):
        n = 0
        for name in names:
            entries = values(msg, name)
            if entries:
                hidden = self.thig.hide(name, entries, reverse=reverse_rr and name == "Record-Route")
                if hidden != entries:
                    set_values(msg, name, hidden)
                    n += sum(1 for e in entries if self.thig.hidden(entry_host(name, e)))
        return n

    # ------------------------------------------------------------ messages
    def receive(self, data, src, conn=None):
        """A message from src, over UDP or over the TCP connection number conn."""
        if not data.strip():
            return                       # keep-alive (CRLF)
        head, sep, body = data.partition(b"\r\n\r\n")
        try:
            msg = s.Msg.parse(head.decode(errors="replace") + "\r\n\r\n")
        except Exception:
            return
        n = msg.get("Content-Length")
        msg.body = body[:int(n)] if n.isdigit() else body
        if not msg.first or not values(msg, "Via"):
            return
        if msg.is_request:
            self.request(msg, src, conn)
        else:
            self.response(msg, src)

    def request(self, msg, src, conn=None):
        if msg.call_id in self.forgotten:
            return
        if msg.method == "ACK" and msg.branch in self.rejected:
            return
        from_peer = src[0] in self.peer_ips
        vias = values(msg, "Via")
        top = vias[0]
        # Via of the sender: received/rport for the responses (RFC 3261 clause 18.2.1, RFC 3581)
        sent_by = entry_host("Via", top)
        if sent_by != src[0]:
            top = re.sub(r";received=[^;]*", "", top) + f";received={src[0]}"
        if re.search(r";rport(?=;|$)", top):
            top = re.sub(r";rport(?=;|$)", f";rport={src[1]}", top)
        vias[0] = top
        set_values(msg, "Via", vias)
        mf = msg.get("Max-Forwards")
        mf = int(mf) if mf.isdigit() else 70
        if mf <= 0:
            return self.reply(msg, src, 483, "Too Many Hops", conn)
        forget = False
        if self.faults and msg.method == "INVITE" and not msg.to_tag:
            # injected faults (imslab.faults): a border policy that rejects the session, a border that does not
            # answer, or one that loses the state of the call after forwarding its INVITE; the matching is done
            # before the THIG tokens are opened (caller and callee numbers only)
            f = self.faults.active(msg, ("reply", "drop", "forget"))
            if f:
                self.faults.note(f, msg)
                forget = f["type"] == "forget"
                if f["type"] == "reply":
                    self.transmit(self.side(src), msg.response(100).to_bytes(), msg.top_via_addr() or src, conn)
                    return self.reply(msg, src, int(f.get("code", 403)), f.get("reason") or "Forbidden", conn)
                if not forget:
                    return
        msg.set("Max-Forwards", str(mf - 1))
        if msg.method == "INVITE":
            # 100 Trying of its own, as the border elements of the operators (stateful towards the 100s: the
            # 100 of the next hop is not forwarded, RFC 3261 clause 16.7)
            self.transmit(self.side(src), msg.response(100).to_bytes(), msg.top_via_addr() or src, conn)
        if from_peer and self.thig:
            self.reveal_all(msg)
        method = msg.method
        # loose routing: its own entries at the top of the Route (one per interface, double Record-Route)
        routes = values(msg, "Route")
        while routes and self.is_me(routes[0]):
            routes.pop(0)
        set_values(msg, "Route", routes)
        rdomain = (s.uri_hostport(msg.ruri) or ("", 0))[0].lower()

        if method == "REGISTER":
            if from_peer:
                dest = self.icscf
            else:
                if rdomain not in self.peers:
                    return self.reply(msg, src, 403, "Forbidden - not a domain of another operator", conn)
                dest = (self.peers[rdomain], PORT)
            msg.prepend("Path", f"<sip:term@{self.iface_ip(self.side(dest))}:{PORT};lr>")
        elif routes:
            hp = s.uri_hostport(s.uri_of(routes[0]))
            if not hp:
                return self.reply(msg, src, 400, "Bad Route", conn)
            dest = hp
        elif from_peer:
            if is_ip(rdomain) and self.own_address(rdomain):
                dest = s.uri_hostport(msg.ruri)     # e.g. a target of a dialog without Record-Route
            elif rdomain in self.own_domains:
                dest = self.icscf
            else:
                return self.reply(msg, src, 404, "Not a domain of this network", conn)
        else:
            if rdomain not in self.peers:
                return self.reply(msg, src, 403, "Forbidden - not a domain of another operator", conn)
            dest = (self.peers[rdomain], PORT)
        out = self.side(dest)
        if out == "out" and from_peer:
            return self.reply(msg, src, 482, "Loop Detected", conn)
        if out == "in" and not from_peer:
            return self.reply(msg, src, 403, "Forbidden - the IBCF only crosses the border", conn)

        if method in DIALOG_METHODS and not msg.to_tag:
            # double Record-Route: the entry of the interface towards the next hop on top
            first, second = (self.out_ip, self.in_ip) if out == "out" else (self.in_ip, self.out_ip)
            msg.prepend("Record-Route", f"<sip:{second}:{PORT};lr>")
            msg.prepend("Record-Route", f"<sip:{first}:{PORT};lr>")
        seed = f"{s.param(vias[0], 'branch')}|{msg.ruri}|{self.iface_ip(out)}"
        # transport of the next hop: TCP only if its URI asks for it
        next_uri = s.uri_of(routes[0]) if routes and method != "REGISTER" else msg.ruri
        proto = "TCP" if (s.param(next_uri, "transport") or "").lower() == "tcp" else "UDP"
        via = f"SIP/2.0/{proto} {self.iface_ip(out)}:{PORT};branch={s.gen_branch(seed)}"
        if conn is not None:
            via += f";cid={conn}"          # the response goes back on this TCP connection
        msg.prepend("Via", via)
        hidden = 0
        if out == "out" and self.thig:
            hidden = self.hide(msg, ("Via", "Record-Route", "Path"))
        log(f"[{msg.call_id}] {method} {msg.ruri} from {src[0]}:{src[1]}{'/tcp' if conn is not None else ''} "
            f"-> {dest[0]}:{dest[1]}{'/tcp' if proto == 'TCP' else ''}"
            + (f" (THIG: {hidden} entries hidden)" if hidden else ""))
        self.transmit(out, msg.to_bytes(), dest, "tcp" if proto == "TCP" else None)
        if forget:
            now = time.time()
            self.forgotten = {c: t for c, t in self.forgotten.items() if now - t < 120}
            self.forgotten[msg.call_id] = now

    def response(self, msg, src):
        if msg.code == 100 or msg.call_id in self.forgotten:
            return
        from_peer = src[0] in self.peer_ips
        if from_peer and self.thig:
            self.reveal_all(msg)
        vias = values(msg, "Via")
        if not self.is_me(vias[0], "Via"):
            log(f"[{msg.call_id}] {msg.code} for {msg.cseq_method}: top Via not of this IBCF, dropped")
            return
        cid = s.param(vias.pop(0), "cid")
        if not vias:
            return
        set_values(msg, "Via", vias)
        if msg.cseq_method == "REGISTER" and 200 <= msg.code < 300:
            # the requests of the registered user cross the IBCF: in front of the Service-Route
            side = "in" if from_peer else "out"
            msg.prepend("Service-Route", f"<sip:orig@{self.iface_ip(side)}:{PORT};lr>")
            if from_peer and self.thig:
                # visited network: the URI of the IBCF in the Path sent to the home network
                # (TS 24.229 clause 5.10.4.1, restoration procedures of the UE)
                msg.add("Feature-Caps", f'*;+g.3gpp.thig-path="<sip:term@{self.out_ip}:{PORT};lr>"')
        hidden = 0
        if not from_peer and self.thig:
            # Record-Route of a response: the caller of the other network reverses it
            hidden = self.hide(msg, ("Record-Route", "Path", "Service-Route"), reverse_rr=True)
        dest = msg.top_via_addr()
        if not dest:
            return
        conn = int(cid) if cid and cid.isdigit() else ("tcp" if re.match(r"SIP/2\.0/TCP", vias[0], re.I) else None)
        log(f"[{msg.call_id}] {msg.code} {msg.reason} ({msg.cseq_method}) from {src[0]} -> {dest[0]}:{dest[1]}"
            + ("/tcp" if conn is not None else "") + (f" (THIG: {hidden} entries hidden)" if hidden else ""))
        self.transmit(self.side(dest), msg.to_bytes(), dest, conn)


class Transport:
    """UDP and TCP sockets of the two interfaces. send(side, data, addr[, conn]) for the Ibcf: over UDP, on
    the TCP connection number conn, or with conn = "tcp" on a connection to addr (reused, or opened)."""

    def __init__(self, ips):
        self.udp, self.listen = {}, {}
        for side, ip in ips.items():
            u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            u.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 21)
            u.bind((ip, PORT))
            self.udp[side] = u
            t = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            t.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            t.bind((ip, PORT))
            t.listen(64)
            self.listen[side] = t
        self.ips = ips
        self.conns = {}                  # number -> [socket, peer address, buffer]
        self.by_addr = {}                # peer address -> number
        self.next = 1

    def add(self, sock, addr):
        n, self.next = self.next, self.next + 1
        self.conns[n] = [sock, addr, b""]
        self.by_addr[addr] = n
        return n

    def drop(self, n):
        c = self.conns.pop(n, None)
        if c:
            self.by_addr.pop(c[1], None)
            c[0].close()

    def send(self, side, data, addr, conn=None):
        try:
            if conn is None:
                self.udp[side].sendto(data, addr)
                return
            if conn == "tcp":
                conn = self.by_addr.get(addr)
                if conn is None:
                    sock = socket.create_connection(addr, timeout=2, source_address=(self.ips[side], 0))
                    conn = self.add(sock, addr)
            if conn not in self.conns:
                log(f"TCP connection {conn} towards {addr[0]}:{addr[1]} closed: message dropped")
                return
            self.conns[conn][0].sendall(data)
        except OSError as e:
            log(f"send to {addr[0]}:{addr[1]} failed: {e}")
            if isinstance(conn, int):
                self.drop(conn)

    def loop(self, ibcf):
        while True:
            socks = list(self.udp.values()) + list(self.listen.values()) + [c[0] for c in self.conns.values()]
            ready, _, _ = select.select(socks, [], [])
            for sock in ready:
                if sock in self.udp.values():
                    try:
                        data, addr = sock.recvfrom(65535)
                    except OSError:
                        continue
                    messages, conn = [data], None
                elif sock in self.listen.values():
                    try:
                        csock, addr = sock.accept()
                    except OSError:
                        continue
                    self.add(csock, addr)
                    continue
                else:
                    conn = next(n for n, c in self.conns.items() if c[0] is sock)
                    addr = self.conns[conn][1]
                    try:
                        data = sock.recv(65536)
                    except OSError:
                        data = b""
                    if not data:
                        self.drop(conn)
                        continue
                    messages, self.conns[conn][2] = frames(self.conns[conn][2] + data)
                for data in messages:
                    try:
                        ibcf.receive(data, addr, conn)
                    except Exception as e:     # one bad message must not stop the border
                        log(f"message from {addr[0]}:{addr[1]} not handled: {e!r}")


def main():
    env = dict(os.environ)
    transport = Transport({"in": env["IBCF_IP"], "out": env["IBCF_IPX_IP"]})
    ibcf = Ibcf(env, transport.send)
    ibcf.faults = faults.Faults(os.uname().nodename, runlog.Log())
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    log(f"IBCF {env['IMS_DOMAIN']}: {ibcf.in_ip}:{PORT} (this network), {ibcf.out_ip}:{PORT} (ipx, peers "
        + ", ".join(f"{d}={ip}" for d, ip in ibcf.peers.items()) + f"), UDP and TCP, I-CSCF {ibcf.icscf[0]}:"
        f"{ibcf.icscf[1]}, THIG " + ("on" if ibcf.thig else "off"))
    transport.loop(ibcf)


if __name__ == "__main__":
    main()
