#!/usr/bin/env python3
"""ue-agent: the IMS clients of the UEs of an operator (device <op>_ue, next to the UERANSIM UEs).

For every UE of /etc/lab.env (UE1..UE<UE_COUNT>) it waits for the address of its ims PDU session on the TUN
interfaces of UERANSIM, registers to the IMS through the P-CSCF with IMS-AKA (AKAv1-MD5, the keys of the USIM:
the same as UERANSIM, Open5GS and PyHSS) and keeps the registration. The calls come from the plan of the run:
when the generator publishes a run (/shared/control/run) the agent reads /shared/runs/<run>/plan/<device>.json
and every UE places and answers its calls (imslab.ua). Events in /shared/runs/<run>/events/<device>.jsonl.

With --roamers (device <op>_roam) the clients are those of the subscribers of other operators roaming in this
network (ROAM1..ROAM<ROAM_COUNT>): home identities and keys, home IMS domain, the P-CSCF of this network.

The UEs register without sec-agree (no IPsec SAs with the P-CSCF): the signalling of the core, the subject of the
dataset, is the same; the Gm interface is not part of the flows.
"""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # py/: imslab
from imslab import aka, plan, runlog, sip as s, ua  # noqa: E402

ENV = os.environ
DOMAIN = ENV["IMS_DOMAIN"]
PCSCF = (ENV.get("UE_PCSCF_IP") or ENV["PCSCF_IP"], 5060)
EXPIRES = 600


class UeEndpoint(ua.Endpoint):
    """Endpoint of one UE: its registration (IMS-AKA) and its line. ident: n, imsi, msisdn, k, opc, imei, ip, domain
    (the home IMS domain: of another operator for a roamer)."""

    def __init__(self, loop, ident, log):
        self.n = ident["n"]
        self.imsi, self.msisdn = ident["imsi"], ident["msisdn"]
        self.k, self.opc, self.imei = ident["k"], ident["opc"], ident.get("imei", "")
        self.domain = ident["domain"]
        # the P-CSCF of the UE: of this network, or of the home network for a roamer with a home-routed session
        self.pcscf = (ident["pcscf"], 5060) if ident.get("pcscf") else PCSCF
        super().__init__(loop, ident["ip"], 5060, log, name=ident["name"], rtp_base=40000)
        self.line = self.add_line(ua.Line(self, self.msisdn, f"sip:{self.msisdn}@{self.domain}", self.domain,
                                          contact_user=self.imsi, imsi=self.imsi))
        self.line.pani = f"3GPP-NR-FDD; nrcgi={ENV['MCC']}{ENV['MNC']}000000010"
        self.line.digest_password = ident.get("digest")
        self.line.next_hop = self.pcscf
        self.line.registered = False
        self.impu = f"sip:{self.imsi}@{self.domain}"
        self.impi = f"{self.imsi}@{self.domain}"
        self.reg_call_id = s.gen_call_id(self.ip)
        self.reg_tag = s.gen_tag()
        self.reg_cseq = 0

    def register(self, auth=None, expires=EXPIRES):
        self.reg_cseq += 1
        m = s.Msg(f"REGISTER sip:{self.domain} SIP/2.0")
        m.add("Via", self.stack.via())
        m.add("Max-Forwards", "70")
        m.add("From", f"<{self.impu}>;tag={self.reg_tag}")
        m.add("To", f"<{self.impu}>")
        m.add("Call-ID", self.reg_call_id)
        m.add("CSeq", f"{self.reg_cseq} REGISTER")
        inst = f';+sip.instance="<urn:gsma:imei:{self.imei[:8]}-{self.imei[8:14]}-0>"' if self.imei else ""
        m.add("Contact", f"<sip:{self.imsi}@{self.ip}:{self.port}>;expires={expires}{inst};{ua.MMTEL_REF}")
        m.add("Expires", str(expires))
        m.add("Authorization", auth or aka.empty_authorization(self.impi, self.domain, f"sip:{self.domain}"))
        m.add("Supported", "path, gruu")
        m.add("Allow", ua.ALLOW)
        m.add("P-Access-Network-Info", self.line.pani)
        self.stack.request(m, self.pcscf, lambda tx, r: self._reg_response(r, expires))

    def _reg_response(self, resp, expires):
        if resp is None:
            self.event("register", ue=self.name, code=408)
            return self.loop.call_later(5, self.register)
        if resp.code == 401:
            ch = aka.challenge(resp.get("WWW-Authenticate"))
            rand, autn = aka.split_nonce(ch.get("nonce", ""))
            res, _ck, _ik, ok = aka.milenage(self.k, self.opc, rand, autn)
            if not ok:
                self.event("register", ue=self.name, code=401, error="network authentication failed (MAC)")
                return self.loop.call_later(10, self.register)
            hdr = aka.authorization(self.impi, ch.get("realm", self.domain), ch["nonce"], f"sip:{self.domain}", "REGISTER",
                                    res, qop="auth" if "auth" in ch.get("qop", "") else None)
            return self.register(hdr, expires)
        if 200 <= resp.code < 300:
            if expires == 0:
                self.line.registered = False
                return
            self.line.registered = True
            # route set of the originating requests: the P-CSCF and the Service-Route (TS 24.229 clause 5.1.2A.1)
            self.line.route = [f"<sip:{self.pcscf[0]}:{self.pcscf[1]};lr>"] + resp.values("Service-Route")
            self.event("register", ue=self.name, code=resp.code, impu=self.impu,
                       associated=resp.values("P-Associated-URI"))
            self.loop.call_later(EXPIRES * 0.8, self.register)
            return
        self.event("register", ue=self.name, code=resp.code)
        self.loop.call_later(10, self.register)


def ue_addresses():
    out = subprocess.run(["ip", "-4", "-o", "addr", "show"], capture_output=True, text=True).stdout
    return {line.split()[3].split("/")[0] for line in out.splitlines() if "uesimtun" in line}


def main():
    device = os.uname().nodename
    log = runlog.Log(device)
    loop = s.Loop()
    idents = []
    if "--roamers" in sys.argv:
        # subscribers of other operators roaming here: their home identities, an address of this network
        for m in range(1, int(ENV.get("ROAM_COUNT", "0")) + 1):
            idents.append({"n": m, "name": f"roam{m}", "imsi": ENV[f"ROAM{m}_IMSI"], "msisdn": ENV[f"ROAM{m}_MSISDN"],
                           "k": ENV[f"ROAM{m}_KI"], "opc": ENV[f"ROAM{m}_OPC"], "imei": ENV.get(f"ROAM{m}_IMEI", ""),
                           "ip": ENV[f"ROAM{m}_IPV4_IMS"], "domain": ENV[f"ROAM{m}_DOMAIN"],
                           "pcscf": ENV.get(f"ROAM{m}_PCSCF_IP")})
    else:
        for n in range(1, int(ENV.get("UE_COUNT", "1")) + 1):
            idents.append({"n": n, "name": f"ue{n}", "imsi": ENV[f"UE{n}_IMSI"], "msisdn": ENV[f"UE{n}_MSISDN"],
                           "k": ENV[f"UE{n}_KI"], "opc": ENV[f"UE{n}_OPC"], "imei": ENV.get(f"UE{n}_IMEI", ""),
                           "ip": ENV[f"UE{n}_IPV4_IMS"], "domain": DOMAIN,
                           "digest": ENV.get(f"UE{n}_DIGEST_PASSWORD")})
    wanted = {i["ip"]: i for i in idents}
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
            print(f"[ue-agent] {ep.name} {ep.msisdn} ({ep.domain}) on {ip}", flush=True)
        loop.run_once(0.5)
    missing = set(wanted) - started
    if missing:
        print(f"[ue-agent] no ims session for {sorted(missing)}", flush=True)
    plan.PlanWatcher(loop, eps, log, device)
    loop.run()


if __name__ == "__main__":
    main()
