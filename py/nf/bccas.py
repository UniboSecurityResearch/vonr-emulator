#!/usr/bin/env python3
"""BCCAS of an operator: application server for broadcast call control (Table I of the SIP-Classifier paper:
group communication, broadcast and conferencing services), in the iFCs of the members of a group of the operator
(bcc_ifc.xml), originating and terminating, before the lawful interception AS.

For a call between two members of the group of the served user (BCC_MEMBERS) the AS stays in the session as a
routing B2BUA (the group service controls it); for any other call it declines at once (100 Trying, then 500) and the
S-CSCF continues with the next iFC (DefaultHandling SESSION_CONTINUED), as the application servers in the iFC
chains of the operational networks do. The conference focus of the operator is bccas_focus.py, port 5070.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # py/: imslab
from imslab import app, b2bua, sip as s  # noqa: E402

MEMBERS = set(os.environ.get("BCC_MEMBERS", "").split())


class Bccas(b2bua.B2bua):
    name = "bccas"

    def route(self, call):
        served = s.number_of(call.served)
        other = s.number_of(call.req.ruri) if call.sescase == "orig" else (
            s.number_of(s.uri_of(call.req.get("P-Asserted-Identity"))) or s.number_of(s.uri_of(call.req.get("From"))))
        if served in MEMBERS and other in MEMBERS:
            self.event("bcc_group_call", call=call.id, icid=call.icid, served=served, other=other)
            self.connect(call, call.req.ruri)
            return
        self.reject(call, 500, "Server Internal Error")


if __name__ == "__main__":
    app.run(Bccas, "BCCAS_IP")
