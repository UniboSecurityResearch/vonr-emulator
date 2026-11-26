#!/usr/bin/env python3
"""SLEVOOSP of an operator: the interconnection with the other service providers, a B2BUA on the IMS segment, with the
authorisation and the settlement of the calls by the Open Settlement Protocol (ETSI TS 101 321, imslab.osp) through
the clearinghouse (osp.py).

  - From the S-CSCF (transit calls from the PSTN gateway towards the numbers of another provider, and the calls from
    the PSTN towards the service numbers of the operator): it asks the clearinghouse for the authorisation of the call
    and sends it, with the token, to the destination the clearinghouse gives: the other provider, or back to the
    S-CSCF for a service number of the operator (then to the LBIMP). A call that is not authorised is rejected (403);
    without an answer of the clearinghouse after two attempts, 503.
  - From another provider (its calls towards the service numbers of the operator): it validates the token of the
    INVITE (signature, validity, called number), starts the IMS session (IMS charging identifier, asserted identity)
    and sends it to the S-CSCF; an INVITE without a valid token is rejected (403).
At the end of every call it reports the usage (its role, the duration) to the clearinghouse.
"""
import hashlib
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # py/: imslab
from imslab import app, b2bua, osp, sip as s  # noqa: E402

ENV = os.environ
DOMAIN = ENV["IMS_DOMAIN"]
SCSCF = (ENV["SCSCF_IP"], 6060)
PROVIDER = ENV.get("PROVIDER_IP", "")
KEY = ENV.get("OSP_KEY", "")


class Slevoosp(b2bua.B2bua):
    name = "slevoosp"

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.osp = osp.Client(self.loop)

    def route(self, call):
        number = s.number_of(call.req.ruri)
        caller = s.number_of(s.uri_of(call.req.get("P-Asserted-Identity"))) or \
            s.number_of(s.uri_of(call.req.get("From")))
        call.data.update(number=number, caller=caller)
        if call.a.invite.addr[0] == PROVIDER:
            return self.from_provider(call, number, caller)
        call.data["role"] = "source"
        body = osp.authorisation_request(call.req.call_id, caller, number, DOMAIN)
        self.osp.request(body, lambda kind, f: self.authorised(call, kind, f), attempts=2)

    def from_provider(self, call, number, caller):
        claims = osp.verify(KEY, call.req.get(osp.TOKEN_HEADER), number)
        self.event("osp_token", call=call.id, valid=bool(claims), number=number)
        if not claims:
            return self.reject(call, 403, "Forbidden - no valid settlement token")
        call.data.update(role="destination", transaction=claims.get("tid"))
        icid = hashlib.md5(f"{call.req.call_id}{time.time()}".encode()).hexdigest()[:20]
        call.icid = icid
        hdrs = [("P-Charging-Vector", f"icid-value={icid};icid-generated-at={self.ip};orig-ioi={DOMAIN}"),
                ("P-Asserted-Identity", f"<tel:+{caller}>")]
        self.connect(call, f"sip:{number}@{DOMAIN};user=phone", next_hop=SCSCF, headers=hdrs)

    def authorised(self, call, kind, f):
        if call.done:
            return                      # cancelled while waiting for the clearinghouse
        if kind is None:
            self.event("osp_timeout", call=call.id, icid=call.icid, number=call.data["number"])
            return self.reject(call, 503, "Service Unavailable", headers=[("Retry-After", "30")])
        code = int(f.get("Code") or 500)
        self.event("osp_authorisation", call=call.id, icid=call.icid, number=call.data["number"], code=code,
                   transaction=f.get("TransactionId"))
        if code != 200:
            return self.reject(call, 404 if code == 404 else 403,
                               "Not Found" if code == 404 else "Forbidden - not authorised by the clearinghouse")
        call.data["transaction"] = f.get("TransactionId")
        m = re.match(r"\[?([\d.]+)\]?:(\d+)", f.get("DestinationSignalAddress", ""))
        hdrs = [(osp.TOKEN_HEADER, f.get("Token", ""))]
        number = call.data["number"]
        if not m or m.group(1) == self.ip:
            # a service number of this operator: back to the S-CSCF, authorised (then to the LBIMP)
            return self.connect(call, f"sip:{number}@{DOMAIN};user=phone", next_hop=SCSCF, headers=hdrs)
        self.connect(call, f"sip:{number}@{m.group(1)};user=phone", next_hop=(m.group(1), int(m.group(2))),
                     headers=hdrs)

    def on_b_answer(self, call, resp):
        call.data["answered"] = time.time()

    def on_ended(self, call, reason):
        if not call.data.get("transaction"):
            return
        duration = time.time() - call.data["answered"] if call.data.get("answered") else 0
        body = osp.usage_indication(call.data["role"], call.data["transaction"], call.req.call_id,
                                    call.data.get("caller", ""), call.data.get("number", ""), duration, reason)
        self.osp.request(body, lambda kind, f: None)


if __name__ == "__main__":
    app.run(Slevoosp, "SLEVOOSP_IP")
