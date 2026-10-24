#!/usr/bin/env python3
"""ATCF of an operator: the access transfer control function in the visited network of the roamers registered
through it (TS 23.237, TS 24.237 clause 6.3.2), where the sessions of a SRVCC-capable UE are anchored.

A stateless proxy (RFC 3261 clause 16.11), like the IBCF:
  - the REGISTER of a roamer from the P-CSCF of this network: the ATCF adds itself to the Path and sends it to the
    IBCF of this network (the home IMS domain is reached through it); in the 200 OK it adds itself in front of the
    Service-Route, so that the sessions of the roamer cross it in both directions (in this lab the P-CSCF routes the
    originating sessions along the Service-Route, without a configured ATCF URI);
  - requests with a Route: loose routing after its own entries; INVITE, SUBSCRIBE, REFER: Record-Route;
  - its own 100 Trying to every INVITE, the 100s of the next hop dropped.
"""
import os
import re
import signal
import socket
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # py/: imslab
from imslab import faults, runlog, sip as s  # noqa: E402

PORT = 5060


def log(msg):
    print(time.strftime("%H:%M:%S ") + msg, flush=True)


class Atcf:
    def __init__(self, env):
        self.ip = env["ATCF_IP"]
        self.ibcf = (env["IBCF_IP"], PORT)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
        self.sock.bind((self.ip, PORT))
        self.names = {}
        self.faults = faults.Faults(os.uname().nodename, runlog.Log())

    def resolve(self, host):
        if re.match(r"^[0-9.]+$", host):
            return host
        if host not in self.names:
            try:
                self.names[host] = socket.gethostbyname(host)
            except OSError:
                return None
        return self.names[host]

    def send(self, msg, dest):
        ip = self.resolve(dest[0])
        if ip:
            try:
                self.sock.sendto(msg.to_bytes(), (ip, int(dest[1])))
            except OSError as e:
                log(f"send to {dest} failed: {e}")

    def is_me(self, entry):
        hp = s.uri_hostport(s.uri_of(entry))
        return bool(hp) and hp[0] == self.ip

    def request(self, msg, src):
        vias = msg.values("Via")
        if not vias:
            return
        top = vias[0]
        if not top.split()[1].startswith(src[0]):
            top = re.sub(r";received=[^;]*", "", top) + f";received={src[0]}"
        if re.search(r";rport(?=;|$)", top):
            top = re.sub(r";rport(?=;|$)", f";rport={src[1]}", top)
        vias[0] = top
        msg.set_values("Via", vias)
        mf = msg.get("Max-Forwards")
        mf = int(mf) if mf.isdigit() else 70
        if mf <= 0:
            return self.send(msg.response(483), msg.top_via_addr() or src)
        msg.set("Max-Forwards", str(mf - 1))
        if msg.method == "INVITE" and not msg.to_tag:
            f = self.faults.active(msg, ("reply", "drop"))
            if f:
                self.faults.note(f, msg)
                if f["type"] == "reply":
                    self.send(msg.response(int(f.get("code", 500)), to_tag=s.gen_tag()), msg.top_via_addr() or src)
                return
            self.send(msg.response(100), msg.top_via_addr() or src)
        routes = msg.values("Route")
        while routes and self.is_me(routes[0]):
            routes.pop(0)
        msg.set_values("Route", routes)
        if msg.method == "REGISTER":
            msg.prepend("Path", f"<sip:term@{self.ip}:{PORT};lr>")
            dest = self.ibcf
        elif routes:
            dest = s.uri_hostport(s.uri_of(routes[0]))
        else:
            dest = s.uri_hostport(msg.ruri)
        if not dest:
            return self.send(msg.response(400, to_tag=s.gen_tag()), msg.top_via_addr() or src)
        if msg.method in ("INVITE", "SUBSCRIBE", "REFER") and not msg.to_tag:
            msg.prepend("Record-Route", f"<sip:{self.ip}:{PORT};lr>")
        msg.prepend("Via", f"SIP/2.0/UDP {self.ip}:{PORT};branch={s.gen_branch(s.param(vias[0], 'branch') or '')}")
        self.send(msg, dest)

    def response(self, msg):
        if msg.code == 100:
            return
        vias = msg.values("Via")
        if not vias:
            return
        hp = re.match(r"SIP/2\.0/\w+\s+([^;:\s]+)", vias[0])
        if not hp or hp.group(1) != self.ip:
            return
        vias.pop(0)
        if not vias:
            return
        msg.set_values("Via", vias)
        if msg.cseq_method == "REGISTER" and 200 <= msg.code < 300:
            msg.prepend("Service-Route", f"<sip:orig@{self.ip}:{PORT};lr>")
        dest = msg.top_via_addr()
        if dest:
            self.send(msg, dest)

    def loop(self):
        while True:
            try:
                data, src = self.sock.recvfrom(65535)
            except OSError:
                continue
            if not data.strip():
                continue
            try:
                msg = s.Msg.parse(data)
                if msg.is_request:
                    self.request(msg, src)
                else:
                    self.response(msg)
            except Exception as e:      # one bad message must not stop the function
                log(f"message from {src[0]}:{src[1]} not handled: {e!r}")


def main():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    atcf = Atcf(dict(os.environ))
    log(f"ATCF {os.environ['IMS_DOMAIN']} on {atcf.ip}:{PORT}, registrations towards the IBCF {atcf.ibcf[0]}")
    atcf.loop()


if __name__ == "__main__":
    main()
