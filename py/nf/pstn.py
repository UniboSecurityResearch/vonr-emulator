#!/usr/bin/env python3
"""PSTN emulator on the inter-operator network: the fixed-line subscribers (PSTN_PREFIX + two digits) behind
the MGCFs of the operators. A call of a fixed-line subscriber goes to the GTW (MGCF) of the operator of the
called number; the calls from the operators are answered with the behaviour of the plan. The lines of the
emergency numbers are the PSAP. A call towards a number of another provider enters through the MGCF of the operator
that gives the transit (via, in the plan), one towards a service number through the MGCF of its operator.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # py/: imslab
from imslab import numbering, plan, runlog, sip as s, ua  # noqa: E402

ENV = os.environ


class Pstn(ua.Endpoint):
    def on_request(self, req, stx):
        # a number that is not a line: the exchange releases the call (ISUP cause 28 "invalid number format" when the
        # number is incomplete, 1 "unallocated number" otherwise), 484 or 404 through the MGCF (TS 29.163)
        if req.method == "INVITE" and not req.to_tag and not self.line_for(req):
            num = s.number_of(req.ruri)
            incomplete = bool(num) and any(n.startswith(num) and n != num for n in self.lines)
            return self.stack.reply(stx, req.response(484 if incomplete else 404))
        return super().on_request(req, stx)

    def route_for(self, line, p):
        target = p["target"]
        kind, op = numbering.classify(target)
        op = op or p.get("via") or numbering.operators()[0]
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
