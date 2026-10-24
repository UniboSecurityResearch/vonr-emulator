#!/usr/bin/env python3
"""MSC server of an operator: the circuit-switched subscribers of the operator (2G/3G access), seen by the IMS as
SIP lines of the MSC server (the CS access itself is not emulated).

Incoming calls (from the S-CSCF after its number analysis, or from the I-CSCF for the calls that reach the
operator from outside) are answered with the behaviour of the plan, like the IMS clients of the UEs. The calls
of the CS subscribers start here: towards the I-CSCF for the 5G subscribers of the operator, towards the GTW
(BGCF) for the PSTN and the other operators, with the IMS charging identifier and the asserted identity.
"""
import hashlib
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # py/: imslab
from imslab import faults, numbering, plan, runlog, sip as s, ua  # noqa: E402

ENV = os.environ
DOMAIN = ENV["IMS_DOMAIN"]
ICSCF = (ENV["ICSCF_IP"], 4060)
GTW = (ENV["GTW_IP"], 5060)


class Msc(ua.Endpoint):
    def route_for(self, line, p):
        target = p["target"]
        kind, op = numbering.classify(target)
        if kind == "ims" and op == ENV["OP"]:
            return f"sip:{target}@{DOMAIN};user=phone", ICSCF, []
        return f"sip:{target}@{DOMAIN};user=phone", GTW, []

    def extra_headers(self, line, p):
        icid = hashlib.md5(f"{line.number}{time.time()}{p.get('id')}".encode()).hexdigest()[:20]
        return [("P-Charging-Vector", f"icid-value={icid};icid-generated-at={self.ip};orig-ioi={DOMAIN}"),
                ("P-Asserted-Identity", f"<tel:+{line.number}>")]


def main():
    device = os.uname().nodename
    log = runlog.Log(device)
    loop = s.Loop()
    ep = Msc(loop, ENV["MSC_IP"], 5060, log, name="msc", rtp_base=40000)
    # faults of the MSC server (anomaly msc-500): replies to the incoming calls of its subscribers
    ep.faults = faults.Faults(device, log)
    for i in range(1, int(ENV.get("CS_USERS", "0")) + 1):
        num = f"{ENV['CS_MSISDN_PREFIX']}{i:02d}"
        ep.add_line(ua.Line(ep, num, f"sip:{num}@msc.{DOMAIN}", DOMAIN))
    plan.PlanWatcher(loop, [ep], log, device)
    print(f"[{device}] MSC server on {ep.ip}:5060, {len(ep.lines)} CS subscribers", flush=True)
    loop.run()


if __name__ == "__main__":
    main()
