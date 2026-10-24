#!/usr/bin/env python3
"""ASLI: application server for lawful interception of an operator (first iFC of the originating and of the
terminating services, DefaultHandling SESSION_CONTINUED).

For a user that is not a target the AS declines the session at once (100 Trying, then 500): the S-CSCF continues
with the next iFC, as in the operational networks whose signalling the SIP-Classifier paper studies. For a target
(the numbers in /shared/control/li_targets.json, a list) it stays in the session as a routing B2BUA, so that the
delivery function can copy the media.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # py/: imslab
from imslab import app, b2bua, sip as s  # noqa: E402


class Asli(b2bua.B2bua):
    name = "asli"

    def route(self, call):
        served = s.number_of(call.served) or s.number_of(s.uri_of(call.req.get("P-Asserted-Identity")))
        targets = app.control("li_targets.json", [])
        if served and served in targets:
            self.event("li_target", call=call.id, icid=call.icid, served=served)
            self.connect(call, call.req.ruri)
            return
        self.reject(call, 500, "Server Internal Error")


if __name__ == "__main__":
    app.run(Asli, "ASLI_IP")
