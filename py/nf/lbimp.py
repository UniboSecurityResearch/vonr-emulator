#!/usr/bin/env python3
"""LBIMP of an operator: the load balancer in front of its service platforms (svcp.py, the service numbers), a B2BUA
on the IMS segment that the S-CSCF reaches for the calls towards the service numbers.

Every platform instance has a capacity of simultaneous calls. The LBIMP sends a new call to the instance with the
fewest calls among those that answer its probes (OPTIONS every 5 s; two probes not answered within 2 s take an instance
out until it answers again). An instance that does not answer the INVITE within 2 s, or answers it with a server error,
is taken out and the call goes to the next one. With no instance available it rejects the call (503 with Retry-After).
Every choice goes to the event log (kind "lb_select", with the calls of every instance).
"""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # py/: imslab
from imslab import app, b2bua, sip as s  # noqa: E402

ENV = os.environ
CAPACITY = 8                    # simultaneous calls of a platform instance
PROBE = 5.0                     # seconds between two probes of an instance
WAIT = 2.0                      # seconds for the answer to a probe, or for the first response to an INVITE


class Lbimp(b2bua.B2bua):
    name = "lbimp"

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.backends = [{"addr": (ENV["SVCP_IP"], int(p)), "up": True, "missed": 0, "active": 0, "probe": 0,
                          "answered": 0} for p in ENV.get("SVCP_PORTS", "5060").split()]
        self.loop.call_later(1, self.probe)

    # ------------------------------------------------------------ probes
    def probe(self):
        for b in self.backends:
            b["probe"] += 1
            n = b["probe"]
            dlg = s.Dialog.new(self.stack, self.contact(), f"<sip:lbimp@{self.ip}>", f"<sip:{b['addr'][0]}>")
            dlg.remote_target = f"sip:{b['addr'][0]}:{b['addr'][1]}"
            dlg.request("OPTIONS", lambda tx, r, b=b, n=n: r is not None and r.code < 300 and self.alive(b, n))
            self.loop.call_later(WAIT, self.probe_over, b, n)
        self.loop.call_later(PROBE, self.probe)

    def alive(self, b, n):
        b["answered"] = max(b["answered"], n)
        if not b["up"]:
            self.event("lb_backend", backend=self.name_of(b), up=True)
        b["up"], b["missed"] = True, 0

    def probe_over(self, b, n):
        if b["answered"] >= n:
            return
        b["missed"] += 1
        if b["up"] and b["missed"] >= 2:
            self.down(b)

    def down(self, b):
        if b["up"]:
            self.event("lb_backend", backend=self.name_of(b), up=False)
        b["up"] = False

    @staticmethod
    def name_of(b):
        return f"{b['addr'][0]}:{b['addr'][1]}"

    # ------------------------------------------------------------ calls
    def route(self, call):
        self.dispatch(call)

    def dispatch(self, call):
        tried = call.data.setdefault("tried", [])
        cands = [b for b in self.backends if b["up"] and b["active"] < CAPACITY and b not in tried]
        if not cands:
            self.event("lb_select", call=call.id, icid=call.icid, backend=None,
                       loads=[b["active"] if b["up"] else None for b in self.backends])
            return self.reject(call, 503, "Service Unavailable", headers=[("Retry-After", "30")])
        least = min(b["active"] for b in cands)
        b = random.choice([x for x in cands if x["active"] == least])
        tried.append(b)
        b["active"] += 1
        call.data["backend"] = b
        self.event("lb_select", call=call.id, icid=call.icid, backend=self.name_of(b),
                   loads=[x["active"] if x["up"] else None for x in self.backends])
        leg = self.connect(call, call.req.ruri, next_hop=b["addr"])
        call.later(WAIT, self.no_answer, call, leg, b)

    def no_answer(self, call, leg, b):
        """No response to the INVITE within WAIT: the instance out, the call to the next one."""
        if call.done or call.b is not leg or leg.state != "init" or leg.invite.provisional:
            return
        self.cancel_b(call)
        self.release(call)
        self.down(b)
        self.dispatch(call)

    def release(self, call):
        b = call.data.pop("backend", None)
        if b:
            b["active"] = max(0, b["active"] - 1)

    def on_b_failure(self, call, resp):
        self.release(call)
        if resp is not None and resp.code < 500:
            return False
        # a server error (or the end of the transaction) of the instance: the call to the next one
        self.dispatch(call)
        return True

    def on_ended(self, call, reason):
        self.release(call)


if __name__ == "__main__":
    app.run(Lbimp, "LBIMP_IP")
