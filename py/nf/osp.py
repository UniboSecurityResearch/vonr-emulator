#!/usr/bin/env python3
"""OSP clearinghouse on the inter-operator network (ETSI TS 101 321, imslab.osp): authorises the calls between the
providers and collects their usage, for the settlement between them.

An AuthorisationRequest names the calling and the called number. The clearinghouse knows where every number is
served: the provider emulator for the numbers of the other provider, the SLEVOOSP of an operator for its service
numbers. It answers with the signalling address of that destination and a token signed with the key of the
settlement points, valid for a minute; a number it does not know is not authorised (status 404). The usage that the
settlement points report at the end of the calls goes to the event log of the run (kind "osp_usage").

Faults of the run (control/faults.json, device "osp", within their window, for the calls between their caller and
callee): "deny" answers 403 (the call is not authorised, e.g. a provider without an agreement or out of credit),
"drop" does not answer (the clearinghouse unreachable or overloaded).
"""
import http.server
import json
import os
import random
import sys
import threading
import time
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # py/: imslab
from imslab import numbering, osp, runlog  # noqa: E402

ENV = os.environ
FAULTS = "/shared/control/faults.json"
DEVICE = os.uname().nodename
log = runlog.Log(DEVICE)
lock = threading.Lock()           # the requests are served in threads


def event(kind, **kw):
    with lock:
        log.write(kind, **kw)


def fault(source, destination):
    try:
        faults = json.load(open(FAULTS))
    except (OSError, ValueError):
        return None
    now = time.time()
    for f in faults:
        if f.get("device") == DEVICE and f.get("start", 0) <= now < f.get("end", 1e12) and \
                (not f.get("caller") or f["caller"] == source) and \
                (not f.get("callee") or f["callee"] == destination) and random.random() < f.get("prob", 1.0):
            return f
    return None


def destination_of(number):
    kind, op = numbering.classify(number)
    if kind == "provider":
        return f"[{ENV['PROVIDER_IP']}]:5060"
    if kind == "svc" and numbering.operator_var(op, "SLEVOOSP_IP"):
        return f"[{numbering.operator_var(op, 'SLEVOOSP_IP')}]:5060"
    return None


class Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode(errors="replace")
        try:
            kind, f = osp.parse(body)
        except Exception:
            self.send_error(400)
            return
        if kind == "AuthorisationRequest":
            self.authorise(f)
        elif kind == "UsageIndication":
            event("osp_usage", call_id=f.get("CallId"), role=f.get("Role"), transaction=f.get("TransactionId"),
                      source=f.get("SourceInfo"), destination=f.get("DestinationInfo"), duration=f.get("Amount"),
                      cause=f.get("TerminationCause"), client=self.client_address[0])
            self.reply(osp.usage_confirmation())
        else:
            self.send_error(400)

    def authorise(self, f):
        src, dst, call_id = f.get("SourceInfo", ""), f.get("DestinationInfo", ""), f.get("CallId", "")
        flt = fault(src, dst)
        if flt:
            event("fault", fault=flt.get("id"), type=flt.get("type"), call_id=call_id, method="OSP")
            if flt.get("type") == "drop":
                # no answer: the client gives up at its timeout
                time.sleep(30)
                return
            if flt.get("type") == "deny":
                event("osp_auth", call_id=call_id, source=src, destination=dst, code=403)
                return self.reply(osp.authorisation_response(403, "not authorised"))
        address = destination_of(dst)
        if not address:
            event("osp_auth", call_id=call_id, source=src, destination=dst, code=404)
            return self.reply(osp.authorisation_response(404, "destination not found"))
        transaction = uuid.uuid4().hex[:16]
        now = time.time()
        token = osp.sign(ENV["OSP_KEY"], {"tid": transaction, "src": src, "dst": dst, "nbf": int(now),
                                          "exp": int(now) + osp.TOKEN_VALIDITY, "net": f.get("SourceAlternate", "")})
        event("osp_auth", call_id=call_id, source=src, destination=dst, code=200, transaction=transaction,
                  address=address, client=self.client_address[0])
        self.reply(osp.authorisation_response(200, "success", transaction, dst, address, token, call_id))

    def reply(self, text):
        data = text.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def main():
    srv = http.server.ThreadingHTTPServer((ENV["OSP_IP"], osp.PORT), Handler)
    print(f"[{DEVICE}] OSP clearinghouse on {ENV['OSP_IP']}:{osp.PORT}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
