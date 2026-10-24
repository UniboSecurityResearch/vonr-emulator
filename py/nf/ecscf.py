#!/usr/bin/env python3
"""E-CSCF of an operator: the emergency sessions that the P-CSCF of this network detects (urn:service:sos, the
emergency numbers), also those of the roamers attached here (TS 24.229 clause 5.11, TS 23.167). In place of a
location retrieval function, every session goes to the PSAP of the lab, a line of the PSTN emulator reached
through the MGCF (GTW) of the operator.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # py/: imslab
from imslab import app, b2bua  # noqa: E402

GTW = (os.environ["GTW_IP"], 5060)
PSAP = os.environ.get("EMERGENCY_NUMBERS", "112").split()[0]


class Ecscf(b2bua.B2bua):
    name = "ecscf"

    def route(self, call):
        self.event("emergency", call=call.id, icid=call.icid, ruri=call.req.ruri)
        self.connect(call, f"sip:{PSAP}@pstn.invalid;user=phone", next_hop=GTW,
                     headers=[("Priority", "emergency")])


if __name__ == "__main__":
    app.run(Ecscf, "ECSCF_IP")
