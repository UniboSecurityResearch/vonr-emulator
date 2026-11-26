#!/usr/bin/env python3
"""GTW of an operator: BGCF and MGCF towards the PSTN, a B2BUA (the PSTN side of the MGCF is the SIP of the PSTN
emulator, in place of ISUP over the TDM network).

  - from the IMS (the S-CSCF after the number analysis, the E-CSCF, the MSC server): to the PSTN emulator for its
    numbers and for the PSAP (emergency numbers);
    the numbers of the other operators (calls of the CS subscribers) leave through the IBCF of this operator;
  - from the PSTN: to the I-CSCF of this network (its 5G subscribers and, through the I-CSCF, its CS
    subscribers), with a new IMS charging identifier and the identity of the caller (tel URI), as an MGCF does;
    the calls towards the numbers of another provider (transit through this network) and towards the service numbers
    of this operator go to the S-CSCF, which routes them by number to the SLEVOOSP (transit function).
"""
import hashlib
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # py/: imslab
from imslab import app, b2bua, numbering, sip as s  # noqa: E402

ENV = os.environ
DOMAIN = ENV["IMS_DOMAIN"]
PSTN = (ENV["PSTN_IP"], 5060)
ICSCF = (ENV["ICSCF_IP"], 4060)
SCSCF = (ENV["SCSCF_IP"], 6060)
IBCF = (ENV["IBCF_IP"], 5060)


class Gtw(b2bua.B2bua):
    name = "mgcf"

    def route(self, call):
        number = s.number_of(call.req.ruri)
        caller = s.number_of(s.uri_of(call.req.get("P-Asserted-Identity"))) or s.number_of(s.uri_of(
            call.req.get("From")))
        if call.a.invite.addr[0] == PSTN[0]:
            # incoming from the PSTN: the MGCF starts the IMS session
            icid = hashlib.md5(f"{call.req.call_id}{time.time()}".encode()).hexdigest()[:20]
            call.icid = icid
            hdrs = [("P-Charging-Vector", f"icid-value={icid};icid-generated-at={self.ip};orig-ioi={DOMAIN}"),
                    ("P-Asserted-Identity", f"<tel:+{caller}>"), ("Supported", "100rel, precondition")]
            kind, _op = numbering.classify(number)
            hop = SCSCF if kind in ("provider", "svc") and ENV.get("SLEVOOSP_IP") else ICSCF
            return self.connect(call, f"sip:{number}@{DOMAIN};user=phone", next_hop=hop, headers=hdrs)
        kind, op = numbering.classify(number)
        if kind in ("provider", "svc") and ENV.get("SLEVOOSP_IP"):
            # e.g. a CS subscriber of this operator: transit through the S-CSCF, as for the calls from the PSTN
            return self.connect(call, f"sip:{number}@{DOMAIN};user=phone", next_hop=SCSCF)
        national = number.startswith(ENV.get("PSTN_PREFIX", "-")[:4]) and kind is None
        if kind == "pstn" or national or number in ENV.get("EMERGENCY_NUMBERS", "").split():
            return self.connect(call, f"sip:{number}@pstn.invalid;user=phone", next_hop=PSTN)
        if op and op != ENV["OP"]:
            return self.connect(call, f"sip:{number}@{numbering.operator_var(op, 'IMS_DOMAIN')};user=phone",
                                next_hop=IBCF)
        if op == ENV["OP"]:
            return self.connect(call, f"sip:{number}@{DOMAIN};user=phone", next_hop=ICSCF)
        self.reject(call, 404, "Not Found")


if __name__ == "__main__":
    app.run(Gtw, "GTW_IP")
