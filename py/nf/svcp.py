#!/usr/bin/env python3
"""Service platforms of an operator behind its LBIMP: three instances (one SIP port each) that answer the service
numbers of the operator (SVC_PREFIX + two digits) with the behaviour of the plan, e.g. a recorded message that ends
the call. The LBIMP chooses the instance of every call and probes them with OPTIONS.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # py/: imslab
from imslab import plan, runlog, sip as s, ua  # noqa: E402

ENV = os.environ


def main():
    device = os.uname().nodename
    log = runlog.Log(device)
    loop = s.Loop()
    domain = ENV["IMS_DOMAIN"]
    eps = []
    for i, port in enumerate(int(p) for p in ENV.get("SVCP_PORTS", "5060").split()):
        ep = ua.Endpoint(loop, ENV["SVCP_IP"], port, log, name=f"svcp{i + 1}", rtp_base=40000 + 2000 * i)
        for n in range(1, int(ENV.get("SVC_USERS", "0")) + 1):
            num = f"{ENV['SVC_PREFIX']}{n:02d}"
            line = ep.add_line(ua.Line(ep, num, f"sip:{num}@{domain}", domain))
            if eps:
                # one plan for the instances: the one the LBIMP chooses takes the entry of the call from the others
                line.expect, line.taken = eps[0].lines[num].expect, eps[0].lines[num].taken
        eps.append(ep)
    plan.PlanWatcher(loop, eps[:1], log, device)
    print(f"[{device}] service platforms on {ENV['SVCP_IP']}, ports {ENV.get('SVCP_PORTS')}", flush=True)
    loop.run()


if __name__ == "__main__":
    main()
