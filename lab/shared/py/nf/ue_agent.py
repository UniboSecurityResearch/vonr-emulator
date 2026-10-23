#!/usr/bin/env python3
"""ue-agent: the IMS clients of the UEs of an operator (device <op>_ue, next to the UERANSIM UEs).

For every UE of /etc/lab.env (UE1..UE<UE_COUNT>) it waits for the address of its ims PDU session on the TUN
interfaces of UERANSIM, registers to the IMS through the P-CSCF with IMS-AKA (AKAv1-MD5, the keys of the USIM:
the same as UERANSIM, Open5GS and PyHSS) and keeps the registration. The calls come from the plan of the run:
when the generator publishes a run (/shared/control/run) the agent reads /shared/runs/<run>/plan/<device>.json
and every UE places and answers its calls (imslab.ua). Events in /shared/runs/<run>/events/<device>.jsonl.

The UEs register without sec-agree (no IPsec SAs with the P-CSCF): the signalling of the core, the subject of the
dataset, is the same; the Gm interface is not part of the flows.
"""
import os
import subprocess
import sys
import time

sys.path.insert(0, "/shared/py")
from imslab import aka, plan, runlog, sip as s, ua  # noqa: E402

ENV = os.environ
DOMAIN = ENV["IMS_DOMAIN"]
PCSCF = (ENV.get("UE_PCSCF_IP") or ENV["PCSCF_IP"], 5060)
EXPIRES = 600


class UeEndpoint(ua.Endpoint):
    """Endpoint of one UE: its registration (IMS-AKA) and its line."""

    def __init__(self, loop, n, log):
        self.n = n
        self.imsi = ENV[f"UE{n}_IMSI"]
        self.msisdn = ENV[f"UE{n}_MSISDN"]
        self.k, self.opc = ENV[f"UE{n}_KI"], ENV[f"UE{n}_OPC"]
        self.imei = ENV.get(f"UE{n}_IMEI", "")
        super().__init__(loop, ENV[f"UE{n}_IPV4_IMS"], 5060, log, name=f"ue{n}", rtp_base=40000)
        self.line = self.add_line(ua.Line(self, self.msisdn, f"sip:{self.msisdn}@{DOMAIN}", DOMAIN,
                                          contact_user=self.imsi, imsi=self.imsi))
        self.line.pani = f"3GPP-NR-FDD; nrcgi={ENV['MCC']}{ENV['MNC']}000000010"
        self.line.next_hop = PCSCF
        self.line.registered = False
        self.impu = f"sip:{self.imsi}@{DOMAIN}"
        self.impi = f"{self.imsi}@{DOMAIN}"
        self.reg_call_id = s.gen_call_id(self.ip)
        self.reg_tag = s.gen_tag()
        self.reg_cseq = 0

    def register(self, auth=None, expires=EXPIRES):
        self.reg_cseq += 1
        m = s.Msg(f"REGISTER sip:{DOMAIN} SIP/2.0")
        m.add("Via", self.stack.via())
        m.add("Max-Forwards", "70")
        m.add("From", f"<{self.impu}>;tag={self.reg_tag}")
        m.add("To", f"<{self.impu}>")
        m.add("Call-ID", self.reg_call_id)
        m.add("CSeq", f"{self.reg_cseq} REGISTER")
        inst = f';+sip.instance="<urn:gsma:imei:{self.imei[:8]}-{self.imei[8:14]}-0>"' if self.imei else ""
        m.add("Contact", f"<sip:{self.imsi}@{self.ip}:{self.port}>;expires={expires}{inst};{ua.MMTEL_REF}")
        m.add("Expires", str(expires))
        m.add("Authorization", auth or aka.empty_authorization(self.impi, DOMAIN, f"sip:{DOMAIN}"))
        m.add("Supported", "path, gruu")
        m.add("Allow", ua.ALLOW)
        m.add("P-Access-Network-Info", self.line.pani)
        self.stack.request(m, PCSCF, lambda tx, r: self._reg_response(r, expires))

    def _reg_response(self, resp, expires):
        if resp is None:
            self.event("register", ue=self.n, code=408)
            return self.loop.call_later(5, self.register)
        if resp.code == 401:
            ch = aka.challenge(resp.get("WWW-Authenticate"))
            rand, autn = aka.split_nonce(ch.get("nonce", ""))
            res, _ck, _ik, ok = aka.milenage(self.k, self.opc, rand, autn)
            if not ok:
                self.event("register", ue=self.n, code=401, error="network authentication failed (MAC)")
                return self.loop.call_later(10, self.register)
            hdr = aka.authorization(self.impi, ch.get("realm", DOMAIN), ch["nonce"], f"sip:{DOMAIN}", "REGISTER",
                                    res, qop="auth" if "auth" in ch.get("qop", "") else None)
            return self.register(hdr, expires)
        if 200 <= resp.code < 300:
            if expires == 0:
                self.line.registered = False
                return
            self.line.registered = True
            # route set of the originating requests: the P-CSCF and the Service-Route (TS 24.229 clause 5.1.2A.1)
            self.line.route = [f"<sip:{PCSCF[0]}:{PCSCF[1]};lr>"] + resp.values("Service-Route")
            self.event("register", ue=self.n, code=resp.code, impu=self.impu,
                       associated=resp.values("P-Associated-URI"))
            self.loop.call_later(EXPIRES * 0.8, self.register)
            return
        self.event("register", ue=self.n, code=resp.code)
        self.loop.call_later(10, self.register)


def ue_addresses():
    out = subprocess.run(["ip", "-4", "-o", "addr", "show"], capture_output=True, text=True).stdout
    return {line.split()[3].split("/")[0] for line in out.splitlines() if "uesimtun" in line}


def main():
    device = os.uname().nodename
    log = runlog.Log(device)
    loop = s.Loop()
    count = int(ENV.get("UE_COUNT", "1"))
    wanted = {ENV[f"UE{n}_IPV4_IMS"]: n for n in range(1, count + 1)}
    eps = []
    started = set()
    deadline = time.time() + 300
    # the UEs come up one by one (attach and PDU session): each one registers as soon as it has its address
    while len(started) < len(wanted) and time.time() < deadline:
        for ip in ue_addresses() & set(wanted) - started:
            ep = UeEndpoint(loop, wanted[ip], log)
            eps.append(ep)
            started.add(ip)
            loop.call_later(0.2 * len(eps), ep.register)
            print(f"[ue-agent] UE{wanted[ip]} {ep.msisdn} on {ip}", flush=True)
        loop.run_once(0.5)
    missing = set(wanted) - started
    if missing:
        print(f"[ue-agent] no ims session for {sorted(missing)}", flush=True)
    plan.PlanWatcher(loop, eps, log, device)
    loop.run()


if __name__ == "__main__":
    main()
