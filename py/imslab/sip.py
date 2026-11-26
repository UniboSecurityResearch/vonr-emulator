"""SIP for the clients and the application servers of the VoNR Emulator lab.

  - Msg: parsing and building of SIP messages (compact forms, repeated headers and comma-separated values,
    Content-Length recomputed), from the MC servers of the 5G-MCPTT lab;
  - Loop: single-threaded event loop (selectors) with timers;
  - Stack: UDP transport with the transactions of RFC 3261 clause 17: client transactions with the
    retransmissions and the timeouts (timers A/B for INVITE, E/F for the other methods, the ACK of the
    negative final responses, timer D), server transactions that answer the retransmitted requests with the
    last response, the retransmission of the 2xx to INVITE until the ACK (RFC 3261 clause 13.3.1.4);
  - Dialog: state of one side of a dialog (clause 12) and its in-dialog requests.

The users of the Stack (the transaction user, TU) implement on_request(req, stx) and, optionally,
on_stray_response(resp) for the 2xx retransmitted after the end of the client transaction.
"""
import hashlib
import heapq
import itertools
import random
import re
import selectors
import socket
import sys
import time
import traceback

T1, T2, T4 = 0.5, 4.0, 5.0
COMPACT = {"v": "via", "f": "from", "t": "to", "i": "call-id", "c": "content-type", "l": "content-length",
           "m": "contact", "o": "event", "k": "supported", "s": "subject", "e": "content-encoding",
           "a": "accept-contact", "u": "allow-events", "r": "refer-to", "b": "referred-by", "x": "session-expires"}
CANON = {"via": "Via", "from": "From", "to": "To", "call-id": "Call-ID", "cseq": "CSeq", "contact": "Contact",
         "content-type": "Content-Type", "content-length": "Content-Length", "max-forwards": "Max-Forwards",
         "route": "Route", "record-route": "Record-Route", "event": "Event", "expires": "Expires",
         "p-asserted-identity": "P-Asserted-Identity", "p-preferred-identity": "P-Preferred-Identity",
         "p-served-user": "P-Served-User", "p-charging-vector": "P-Charging-Vector",
         "p-access-network-info": "P-Access-Network-Info", "user-agent": "User-Agent", "server": "Server",
         "allow": "Allow", "supported": "Supported", "require": "Require", "rseq": "RSeq", "rack": "RAck",
         "refer-to": "Refer-To", "referred-by": "Referred-By", "history-info": "History-Info",
         "www-authenticate": "WWW-Authenticate", "authorization": "Authorization", "privacy": "Privacy",
         "service-route": "Service-Route", "path": "Path", "session-expires": "Session-Expires",
         "subscription-state": "Subscription-State", "reason": "Reason", "retry-after": "Retry-After",
         "alert-info": "Alert-Info", "accept-contact": "Accept-Contact", "security-client": "Security-Client"}
MULTI = {"via", "route", "record-route", "contact", "allow", "supported", "require", "path", "service-route"}
REASONS = {100: "Trying", 180: "Ringing", 181: "Call Is Being Forwarded", 182: "Queued", 183: "Session Progress",
           200: "OK", 202: "Accepted", 302: "Moved Temporarily", 400: "Bad Request", 403: "Forbidden",
           404: "Not Found", 408: "Request Timeout", 433: "Anonymity Disallowed", 480: "Temporarily Unavailable",
           481: "Call/Transaction Does Not Exist", 482: "Loop Detected", 483: "Too Many Hops",
           484: "Address Incomplete", 486: "Busy Here", 487: "Request Terminated", 488: "Not Acceptable Here",
           491: "Request Pending", 500: "Server Internal Error", 501: "Not Implemented", 502: "Bad Gateway",
           503: "Service Unavailable", 504: "Server Time-out", 580: "Precondition Failure", 600: "Busy Everywhere",
           603: "Decline", 606: "Not Acceptable"}


def gen_tag():
    return "%08x" % random.getrandbits(32)


def gen_branch(seed=None):
    if seed is None:
        return "z9hG4bK" + "%016x" % random.getrandbits(64)
    return "z9hG4bK" + hashlib.md5(seed.encode()).hexdigest()[:16]


def gen_call_id(host):
    return "%016x@%s" % (random.getrandbits(64), host)


def split_values(value):
    """Comma-separated values outside <...> and "..." (Via, Route, Record-Route, Contact)."""
    out, cur, depth, quote = [], "", 0, False
    for ch in value:
        if ch == '"' and depth == 0:
            quote = not quote
        elif not quote and ch == "<":
            depth += 1
        elif not quote and ch == ">":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0 and not quote:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


def param(value, name):
    """Parameter ;name=value of a header value (tag, branch, received, rport, expires...)."""
    m = re.search(r";\s*" + re.escape(name) + r"(?:=([^;,>\s]*))?", value or "", re.I)
    if not m:
        return None
    return m.group(1) if m.group(1) is not None else ""


def uri_of(value):
    """URI of a name-addr (<sip:...>) or of an addr-spec."""
    m = re.search(r"<([^>]+)>", value or "")
    if m:
        return m.group(1)
    return (value or "").split(";")[0].strip()


def uri_user(uri):
    m = re.match(r"(?:sips?|tel):([^@;>]+)", uri or "")
    return m.group(1) if m else ""


def uri_host(uri):
    m = re.match(r"sips?:(?:[^@]+@)?(\[[^\]]+\]|[^:;>]+)", uri or "")
    return m.group(1) if m else ""


def uri_hostport(uri, default_port=5060):
    m = re.match(r"sips?:(?:[^@]+@)?(\[[^\]]+\]|[^:;>]+)(?::(\d+))?", uri or "")
    if not m:
        return None
    return m.group(1), int(m.group(2) or default_port)


def number_of(uri):
    """Digits of the user part of a tel or sip URI (without '+' and parameters), or ''."""
    u = uri_user(uri).split(";")[0].lstrip("+")
    return u if u.isdigit() else ""


class Msg:
    def __init__(self, first, headers=None, body=""):
        self.first = first
        self.headers = headers or []        # [[canonical name, value]] in order
        self.body = body

    # ------------------------------------------------------------ parsing
    @classmethod
    def parse(cls, data):
        text = data.decode(errors="replace") if isinstance(data, (bytes, bytearray)) else data
        head, _, body = text.partition("\r\n\r\n")
        lines = head.split("\r\n")
        hdrs = []
        for line in lines[1:]:
            if line[:1] in (" ", "\t") and hdrs:
                hdrs[-1][1] += " " + line.strip()
            elif ":" in line:
                k, v = line.split(":", 1)
                k = k.strip().lower()
                k = COMPACT.get(k, k)
                hdrs.append([CANON.get(k, "-".join(w.capitalize() for w in k.split("-"))), v.strip()])
        msg = cls(lines[0].strip(), hdrs, body)
        n = msg.get("Content-Length")
        if n.isdigit():
            msg.body = body.encode()[:int(n)].decode(errors="replace")
        return msg

    def copy(self):
        return Msg(self.first, [list(h) for h in self.headers], self.body)

    @property
    def is_request(self):
        return not self.first.startswith("SIP/2.0")

    @property
    def method(self):
        return self.first.split(" ", 1)[0] if self.is_request else self.cseq_method

    @property
    def code(self):
        return int(self.first.split(" ", 2)[1]) if not self.is_request else 0

    @property
    def reason(self):
        parts = self.first.split(" ", 2)
        return parts[2] if len(parts) > 2 and not self.is_request else ""

    @property
    def ruri(self):
        return self.first.split(" ")[1] if self.is_request else ""

    @ruri.setter
    def ruri(self, uri):
        p = self.first.split(" ")
        p[1] = uri
        self.first = " ".join(p)

    # ------------------------------------------------------------ headers
    def get(self, name):
        name = CANON.get(name.lower(), name).lower()
        for k, v in self.headers:
            if k.lower() == name:
                return v
        return ""

    def values(self, name):
        """All the values of a header (several lines and comma-separated values)."""
        name = CANON.get(name.lower(), name).lower()
        out = []
        for k, v in self.headers:
            if k.lower() == name:
                out += split_values(v) if name in MULTI else [v]
        return out

    def has(self, name):
        name = CANON.get(name.lower(), name).lower()
        return any(k.lower() == name for k, _ in self.headers)

    def remove(self, name):
        name = CANON.get(name.lower(), name).lower()
        self.headers = [h for h in self.headers if h[0].lower() != name]

    def set(self, name, value):
        cname = CANON.get(name.lower(), name)
        for h in self.headers:
            if h[0].lower() == cname.lower():
                h[1] = value
                return
        self.headers.append([cname, value])

    def add(self, name, value):
        self.headers.append([CANON.get(name.lower(), name), value])

    def prepend(self, name, value):
        """In front of the other values of the same header (Via, Route, Record-Route)."""
        cname = CANON.get(name.lower(), name)
        for i, h in enumerate(self.headers):
            if h[0].lower() == cname.lower():
                self.headers.insert(i, [cname, value])
                return
        self.headers.insert(0 if cname == "Via" else len(self.headers), [cname, value])

    def set_values(self, name, values):
        """Replaces the header with one value per line, at the position of the first one."""
        cname = CANON.get(name.lower(), name)
        idx = next((i for i, h in enumerate(self.headers) if h[0].lower() == cname.lower()), None)
        self.remove(cname)
        if idx is None:
            idx = 0 if cname == "Via" else len(self.headers)
        for v in reversed(values):
            self.headers.insert(idx, [cname, v])

    def options(self, name):
        """Option tags of Supported/Require (lower case)."""
        return {o.strip().lower() for v in self.values(name) for o in v.split(",") if o.strip()}

    # ------------------------------------------------------------ common fields
    @property
    def call_id(self):
        return self.get("Call-ID")

    @property
    def cseq(self):
        parts = self.get("CSeq").split()
        return int(parts[0]) if parts and parts[0].isdigit() else 0

    @property
    def cseq_method(self):
        parts = self.get("CSeq").split()
        return parts[1] if len(parts) > 1 else ""

    @property
    def from_tag(self):
        return param(self.get("From"), "tag")

    @property
    def to_tag(self):
        return param(self.get("To"), "tag")

    @property
    def branch(self):
        vias = self.values("Via")
        return param(vias[0], "branch") if vias else None

    @property
    def icid(self):
        return param(";" + self.get("P-Charging-Vector"), "icid-value")

    def top_via_addr(self):
        """Address of the response: received/rport of the top Via, otherwise its sent-by."""
        vias = self.values("Via")
        if not vias:
            return None
        v = vias[0]
        m = re.match(r"SIP/2\.0/\w+\s+([^;:\s]+)(?::(\d+))?", v)
        if not m:
            return None
        host = param(v, "received") or m.group(1)
        rport = param(v, "rport")
        port = int(rport) if rport else int(m.group(2) or 5060)
        return host, port

    @property
    def sdp(self):
        if not self.body or not self.get("Content-Type").lower().startswith("application/sdp"):
            return ""
        return self.body

    # ------------------------------------------------------------ serialization
    def to_bytes(self):
        body = self.body.encode() if isinstance(self.body, str) else self.body
        lines = [self.first] + [f"{k}: {v}" for k, v in self.headers if k.lower() != "content-length"]
        lines += [f"Content-Length: {len(body)}", "", ""]
        return "\r\n".join(lines).encode() + body

    def response(self, code, reason=None, to_tag=None, headers=(), body="", ctype=None):
        """Response to this request: Via, From, To, Call-ID, CSeq copied, and the Record-Route of a dialog."""
        r = Msg(f"SIP/2.0 {code} {reason or REASONS.get(code, 'Unknown')}")
        for v in self.values("Via"):
            r.add("Via", v)
        if 100 < code < 300:
            for v in self.values("Record-Route"):
                r.add("Record-Route", v)
        r.add("From", self.get("From"))
        to = self.get("To")
        if code > 100 and to_tag and not param(to, "tag"):
            to += f";tag={to_tag}"
        r.add("To", to)
        r.add("Call-ID", self.call_id)
        r.add("CSeq", self.get("CSeq"))
        for k, v in headers:
            r.add(k, v)
        if body:
            r.add("Content-Type", ctype or "application/sdp")
            r.body = body
        return r


# ------------------------------------------------------------------ event loop
class Timer:
    __slots__ = ("when", "fn", "args", "cancelled")

    def __init__(self, when, fn, args):
        self.when, self.fn, self.args, self.cancelled = when, fn, args, False

    def cancel(self):
        self.cancelled = True


class Loop:
    """Event loop: sockets (selectors) and timers, one thread."""

    def __init__(self):
        self.sel = selectors.DefaultSelector()
        self.heap = []
        self.seq = itertools.count()
        self.running = True

    def call_later(self, delay, fn, *args):
        t = Timer(time.time() + max(0.0, delay), fn, args)
        heapq.heappush(self.heap, (t.when, next(self.seq), t))
        return t

    def call_at(self, when, fn, *args):
        return self.call_later(when - time.time(), fn, *args)

    def add_reader(self, sock, fn):
        self.sel.register(sock, selectors.EVENT_READ, fn)

    def remove_reader(self, sock):
        try:
            self.sel.unregister(sock)
        except (KeyError, ValueError):
            pass

    def run_once(self, max_wait=0.5):
        now = time.time()
        wait = max_wait
        while self.heap and self.heap[0][2].cancelled:
            heapq.heappop(self.heap)
        if self.heap:
            wait = max(0.0, min(wait, self.heap[0][0] - now))
        for key, _ in self.sel.select(wait):
            self._call(key.data)
        now = time.time()
        while self.heap and self.heap[0][0] <= now:
            _, _, t = heapq.heappop(self.heap)
            if not t.cancelled:
                self._call(t.fn, *t.args)

    @staticmethod
    def _call(fn, *args):
        # one failing callback (a bug, an unexpected message) must not stop the network function
        try:
            fn(*args)
        except Exception:
            traceback.print_exc()
            sys.stderr.flush()

    def run(self):
        while self.running:
            self.run_once()


# ------------------------------------------------------------------ transactions
class ClientTx:
    """Client transaction (RFC 3261 clause 17.1) over UDP: on_response(tx, resp) for every response, with
    resp None at the timeout (timer B or F)."""

    def __init__(self, stack, msg, addr, on_response):
        self.stack, self.msg, self.addr, self.cb = stack, msg, addr, on_response
        self.data = msg.to_bytes()
        self.invite = msg.method == "INVITE"
        self.branch = msg.branch
        # RFC 3261 clause 17.1.3: a response matches the branch and the method of its CSeq (a CANCEL has the
        # branch of its INVITE)
        self.key = (msg.branch, msg.method)
        self.provisional = False
        self.final = None
        self.ack = None
        self.interval = T1
        self.timer = stack.loop.call_later(T1, self._retransmit)
        self.timeout = stack.loop.call_later(64 * T1, self._timeout)

    def _retransmit(self):
        if self.final is not None or (self.invite and self.provisional):
            return
        self.stack.send_raw(self.data, self.addr)
        self.interval = self.interval * 2 if self.invite else min(self.interval * 2, T2)
        self.timer = self.stack.loop.call_later(self.interval, self._retransmit)

    def _timeout(self):
        if self.final is None:
            self.final = 408
            self.timer.cancel()
            self.stack.client.pop(self.key, None)
            self.cb(self, None)

    def _done(self, linger):
        self.timer.cancel()
        self.timeout.cancel()
        self.stack.loop.call_later(linger, self.stack.client.pop, self.key, None)

    def on_response(self, resp):
        if resp.code < 200:
            if self.final is None:
                self.provisional = True
                if not self.invite:
                    # non-INVITE in Proceeding: retransmissions every T2 (clause 17.1.2.2)
                    self.interval = T2
                self.cb(self, resp)
            return
        if self.final is not None:
            # retransmitted final response: the ACK again (non-2xx), the TU for a 2xx to INVITE
            if self.invite and resp.code >= 300 and self.ack:
                self.stack.send_raw(self.ack, self.addr)
            elif self.invite and resp.code < 300:
                self.cb(self, resp)
            return
        self.final = resp.code
        if self.invite and resp.code >= 300:
            ack = Msg(f"ACK {self.msg.ruri} SIP/2.0")
            ack.add("Via", self.msg.values("Via")[0])
            for r in self.msg.values("Route"):
                ack.add("Route", r)
            ack.add("From", self.msg.get("From"))
            ack.add("To", resp.get("To"))
            ack.add("Call-ID", self.msg.call_id)
            ack.add("CSeq", f"{self.msg.cseq} ACK")
            ack.add("Max-Forwards", "70")
            self.ack = ack.to_bytes()
            self.stack.send_raw(self.ack, self.addr)
            self._done(32)
        elif self.invite:
            self._done(32)          # 2xx retransmissions still reach the TU through this transaction
        else:
            self._done(T4)
        self.cb(self, resp)

    def cancel_timers(self):
        self.timer.cancel()
        self.timeout.cancel()


class ServerTx:
    """Server transaction: the last response is repeated for the retransmitted requests; a final response to
    INVITE is retransmitted (T1, doubling up to T2) until the ACK, for 64*T1 (then on_no_ack(stx) for a 2xx)."""

    def __init__(self, stack, req, addr):
        self.stack, self.req, self.addr = stack, req, addr
        self.last = None
        self.final = None
        self.retr = None
        self.on_no_ack = None

    @property
    def key(self):
        return (self.req.branch, self.req.method)

    def respond(self, resp):
        data = resp.to_bytes()
        self.last = data
        self.stack.send_raw(data, self.addr)
        if resp.code >= 200 and self.final is None:
            self.final = resp.code
            if self.req.method == "INVITE":
                self.retr_data, self.retr_interval = data, T1
                self.retr_end = time.time() + 64 * T1
                self.retr = self.stack.loop.call_later(T1, self._retransmit)
            self.stack.loop.call_later(32, self.stack.server.pop, self.key, None)

    def _retransmit(self):
        if self.retr is None:
            return
        if time.time() >= self.retr_end:
            self.retr = None
            if self.on_no_ack and self.final < 300:
                self.on_no_ack(self)
            return
        self.stack.send_raw(self.retr_data, self.addr)
        self.retr_interval = min(self.retr_interval * 2, T2)
        self.retr = self.stack.loop.call_later(self.retr_interval, self._retransmit)

    def acked(self):
        if self.retr is not None:
            self.retr.cancel()
        self.retr = None


class Stack:
    """SIP over UDP on one address: transactions and the dispatch to the transaction user (tu)."""

    def __init__(self, loop, ip, port, tu, name="VoNR-Emulator"):
        self.loop, self.ip, self.port, self.tu, self.name = loop, ip, port, tu, name
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
        self.sock.bind((ip, port))
        self.client = {}                 # (branch, method) -> ClientTx
        self.server = {}                 # (branch, method) -> ServerTx
        self.invite_2xx = {}             # (Call-ID, CSeq) -> ServerTx waiting for the ACK of its 2xx
        self.filters = []                # f(msg, direction, addr) -> False to drop (fault injection)
        loop.add_reader(self.sock, self._read)

    def via(self, branch=None):
        return f"SIP/2.0/UDP {self.ip}:{self.port};branch={branch or gen_branch()};rport"

    def send_raw(self, data, addr):
        try:
            self.sock.sendto(data, (addr[0], int(addr[1])))
        except OSError:
            pass

    def send(self, msg, addr):
        for f in self.filters:
            if f(msg, "out", addr) is False:
                return
        self.send_raw(msg.to_bytes(), addr)

    def request(self, msg, addr, on_response):
        """Sends a request in a new client transaction (an ACK is sent without one)."""
        if not msg.values("Via"):
            msg.prepend("Via", self.via())
        if not msg.get("Max-Forwards"):
            msg.set("Max-Forwards", "70")
        for f in self.filters:
            if f(msg, "out", addr) is False:
                return None
        if msg.method == "ACK":
            self.send_raw(msg.to_bytes(), addr)
            return None
        tx = ClientTx(self, msg, addr, on_response)
        self.client[tx.key] = tx
        self.send_raw(tx.data, addr)
        return tx

    def reply(self, stx, resp):
        for f in self.filters:
            if f(resp, "out", stx.addr) is False:
                return
        stx.respond(resp)
        if stx.req.method == "INVITE" and 200 <= resp.code < 300:
            self.invite_2xx[(stx.req.call_id, stx.req.cseq)] = stx

    def _read(self):
        try:
            data, addr = self.sock.recvfrom(65535)
        except OSError:
            return
        if not data.strip():
            return
        try:
            msg = Msg.parse(data)
            msg.cseq       # noqa: B018 - malformed messages raise here
        except Exception:
            return
        for f in self.filters:
            if f(msg, "in", addr) is False:
                return
        if msg.is_request:
            self._request(msg, addr)
        else:
            self._response(msg)

    def _request(self, req, addr):
        vias = req.values("Via")
        if not vias:
            return
        top = vias[0]
        if param(top, "rport") == "":
            # RFC 3581: received and rport of the top Via
            req.set_values("Via", [f"{top.replace(';rport', '')};received={addr[0]};rport={addr[1]}"] + vias[1:])
        if req.method == "ACK":
            stx = self.server.get((req.branch, "INVITE"))
            if stx and stx.final and stx.final >= 300:
                stx.acked()          # ACK of a negative final response: absorbed by the transaction
                return
            waiting = self.invite_2xx.pop((req.call_id, req.cseq), None)
            if waiting:
                waiting.acked()
            self.tu.on_request(req, None)
            return
        key = (req.branch, req.method)
        stx = self.server.get(key)
        if stx:
            if stx.last:
                self.send_raw(stx.last, stx.addr)
            return
        stx = ServerTx(self, req, req.top_via_addr() or addr)
        self.server[key] = stx
        self.tu.on_request(req, stx)

    def _response(self, resp):
        tx = self.client.get((resp.branch, resp.cseq_method))
        if tx:
            tx.on_response(resp)
        elif hasattr(self.tu, "on_stray_response"):
            self.tu.on_stray_response(resp)

    def invite_server_tx(self, branch):
        return self.server.get((branch, "INVITE"))


# ------------------------------------------------------------------ dialogs
class Dialog:
    """One side of a dialog (RFC 3261 clause 12): Call-ID, tags, URIs, remote target, route set, CSeq."""

    def __init__(self, stack, contact):
        self.stack, self.contact = stack, contact
        self.call_id = self.local_tag = self.remote_tag = None
        self.local_uri = self.remote_uri = self.remote_target = None
        self.route = []
        self.cseq = random.randint(1, 10000)
        self.remote_cseq = None
        self.uas = False
        self.next_hop = None             # outbound proxy for the initial request (UE: its P-CSCF)

    @classmethod
    def from_request(cls, stack, req, contact):
        """UAS side: the dialog of a received initial request."""
        d = cls(stack, contact)
        d.uas = True
        d.call_id, d.remote_tag, d.local_tag = req.call_id, req.from_tag, gen_tag()
        d.remote_uri = re.sub(r";\s*tag=[^;>]*", "", req.get("From"))
        d.local_uri = re.sub(r";\s*tag=[^;>]*", "", req.get("To"))
        d.remote_target = uri_of(req.get("Contact")) or uri_of(req.get("From"))
        d.route = list(req.values("Record-Route"))
        d.remote_cseq = req.cseq
        return d

    @classmethod
    def new(cls, stack, contact, local_uri, remote_uri, call_id=None):
        """UAC side: the dialog of an initial request to send."""
        d = cls(stack, contact)
        d.call_id = call_id or gen_call_id(stack.ip)
        d.local_tag = gen_tag()
        d.local_uri, d.remote_uri = local_uri, remote_uri
        return d

    def confirm(self, resp):
        """UAC side: remote tag, target and route set from a 1xx with tag or a 2xx."""
        if resp.to_tag:
            self.remote_tag = resp.to_tag
        c = uri_of(resp.get("Contact"))
        if c:
            self.remote_target = c
        rr = resp.values("Record-Route")
        if rr:
            self.route = list(reversed(rr))

    def dest(self):
        if self.route:
            return uri_hostport(uri_of(self.route[0]))
        if self.next_hop:
            return self.next_hop
        return uri_hostport(self.remote_target)

    def build(self, method, headers=(), body=None, ctype=None, cseq=None):
        if method not in ("ACK", "CANCEL") and cseq is None:
            self.cseq += 1
        m = Msg(f"{method} {self.remote_target} SIP/2.0")
        m.add("Via", self.stack.via())
        for r in self.route:
            m.add("Route", r)
        m.add("From", f"{self.local_uri};tag={self.local_tag}")
        m.add("To", f"{self.remote_uri};tag={self.remote_tag}" if self.remote_tag else self.remote_uri)
        m.add("Call-ID", self.call_id)
        m.add("CSeq", f"{cseq if cseq is not None else self.cseq} {method}")
        m.add("Max-Forwards", "70")
        if method in ("INVITE", "UPDATE", "SUBSCRIBE", "NOTIFY", "REFER"):
            m.add("Contact", self.contact)
        for k, v in headers:
            m.add(k, v)
        if body is not None:
            m.add("Content-Type", ctype or "application/sdp")
            m.body = body
        return m

    def request(self, method, cb=None, headers=(), body=None, ctype=None, cseq=None):
        """In-dialog request (BYE, re-INVITE, UPDATE, PRACK, INFO, ...): its ClientTx, or the Msg for ACK."""
        m = self.build(method, headers, body, ctype, cseq)
        if method == "ACK":
            self.stack.request(m, self.dest(), None)
            return m
        return self.stack.request(m, self.dest(), cb or (lambda tx, r: None))
