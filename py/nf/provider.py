#!/usr/bin/env python3
"""Another service provider on the inter-operator network: its subscribers (PROVIDER_PREFIX + two digits), reached by
the operators through their SLEVOOSPs. Their calls towards the service numbers of an operator are authorised by the
clearinghouse first (ETSI TS 101 321, imslab.osp): the INVITE goes to the destination it gives (the SLEVOOSP of the
operator) with its token. The incoming calls are answered with the behaviour of the plan.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # py/: imslab
from imslab import numbering, osp, plan, runlog, sip as s, ua  # noqa: E402

ENV = os.environ
DOMAIN = "provider.invalid"
URL = f"http://{ENV.get('OSP_IP', '127.0.0.1')}:{osp.PORT}/osp"


class ProviderLine(ua.Line):
    """A subscriber of the provider: the authorisation of the clearinghouse first (without blocking the event loop of
    the emulator), then the call."""

    def originate(self, plan):
        if "_osp" in plan:
            return super().originate(plan)
        body = osp.authorisation_request(f"{plan.get('id')}@{self.ep.ip}", self.number, plan["target"], DOMAIN)
        self.ep.osp.request(body, lambda kind, f: self.authorised(plan, kind, f))

    def authorised(self, plan, kind, f):
        plan["_osp"] = f if kind else {}
        self.ep.event("osp_authorisation", plan_id=plan.get("id"), number=plan["target"], code=f.get("Code"))
        super().originate(plan)


class Provider(ua.Endpoint):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.osp = osp.Client(self.loop, URL)

    def route_for(self, line, p):
        target = p["target"]
        _kind, op = numbering.classify(target)
        f = p.get("_osp") or {}
        m = re.match(r"\[?([\d.]+)\]?:(\d+)", f.get("DestinationSignalAddress", ""))
        p["_token"] = f.get("Token", "") if m else ""
        if m:
            hop = (m.group(1), int(m.group(2)))
        else:
            # not authorised: towards the SLEVOOSP of the operator of the number, without a token
            hop = (numbering.operator_var(op or numbering.operators()[0], "SLEVOOSP_IP"), 5060)
        return f"sip:{target}@{hop[0]};user=phone", hop, []

    def extra_headers(self, line, p):
        return [(osp.TOKEN_HEADER, p["_token"])] if p.get("_token") else []


def main():
    device = os.uname().nodename
    log = runlog.Log(device)
    loop = s.Loop()
    ep = Provider(loop, ENV["PROVIDER_IP"], 5060, log, name="provider", rtp_base=40000)
    for i in range(1, int(ENV.get("PROVIDER_USERS", "0")) + 1):
        num = f"{ENV['PROVIDER_PREFIX']}{i:02d}"
        ep.add_line(ProviderLine(ep, num, f"sip:{num}@{DOMAIN}", DOMAIN))
    plan.PlanWatcher(loop, [ep], log, device)
    print(f"[{device}] provider emulator on {ep.ip}:5060, {len(ep.lines)} lines", flush=True)
    loop.run()


if __name__ == "__main__":
    main()
