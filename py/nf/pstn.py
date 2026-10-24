#!/usr/bin/env python3
"""PSTN emulator on the inter-operator network: the fixed-line subscribers (PSTN_PREFIX + two digits) behind
the MGCFs of the operators. A call of a fixed-line subscriber goes to the GTW (MGCF) of the operator of the
called number; the calls from the operators are answered with the behaviour of the plan. The lines of the
emergency numbers are the PSAP.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # py/: imslab
from imslab import numbering, plan, runlog, sip as s, ua  # noqa: E402

ENV = os.environ


class Pstn(ua.Endpoint):
    def route_for(self, line, p):
        target = p["target"]
        kind, op = numbering.classify(target)
        op = op or numbering.operators()[0]
        dom = numbering.operator_var(op, "IMS_DOMAIN")
        return f"sip:{target}@{dom};user=phone", (numbering.operator_var(op, "GTW_IP"), 5060), []


def main():
    device = os.uname().nodename
    log = runlog.Log(device)
    loop = s.Loop()
    ep = Pstn(loop, ENV["PSTN_IP"], 5060, log, name="pstn", rtp_base=40000)
    for i in range(1, int(ENV.get("PSTN_USERS", "0")) + 1):
        num = f"{ENV['PSTN_PREFIX']}{i:02d}"
        ep.add_line(ua.Line(ep, num, f"sip:{num}@pstn.invalid", "pstn.invalid"))
    # the PSAP of the emergency numbers (the E-CSCFs of the operators reach it through their MGCF)
    for num in ENV.get("EMERGENCY_NUMBERS", "").split():
        ep.add_line(ua.Line(ep, num, f"sip:{num}@psap.invalid", "psap.invalid"))
    plan.PlanWatcher(loop, [ep], log, device)
    print(f"[{device}] PSTN emulator on {ep.ip}:5060, {len(ep.lines)} lines", flush=True)
    loop.run()


if __name__ == "__main__":
    main()
