#!/usr/bin/env python3
"""MTAS: multimedia telephony application server of an operator (MMTel supplementary services, TS 24.173), a
routing B2BUA on the originating and on the terminating services of every user (iFCs of the HSS).

Services of a user, from /shared/control/mmtel.json (written by the generator): {"<number>": {...}} or
{"<number>": [{"start": <epoch>, "end": <epoch>, ...}, ...]} for services active only in a time window:
  originating   baoc: true          outgoing calls barred (TS 24.611): 403, after an announcement if "announce"
                oir: true           identity restricted (TS 24.607): Privacy: id on the outgoing leg
  terminating   baic: true          incoming calls barred: 603
                acr: true           anonymous communication rejection (TS 24.611): 433 to anonymous callers
                cfu: <number>       communication forwarding unconditional (TS 24.604)
                cfb: <number>       on busy (486 of the callee)
                cfnr: <number>      on no reply, after cfnr_timer seconds (default 8) of alerting
                cfnrc: <number>     on not reachable (unregistered callee, or 480/408/503 of the network)
                announce: true      an announcement of the MRF before the rejection (early media)
Forwarding: 181 Call Is Being Forwarded towards the caller, History-Info with the cause (RFC 7044, TS 24.604),
at most MAX_DIVERSIONS diversions per call (then 480).
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # py/: imslab
from imslab import app, b2bua, sip as s  # noqa: E402


DOMAIN = os.environ.get("IMS_DOMAIN", "")
MRF = (os.environ.get("MRF_IP", ""), 5060)
MAX_DIVERSIONS = 5
CAUSE = {"cfu": 302, "cfb": 486, "cfnr": 408, "cfnrc": 503}


def services(number):
    conf = app.control("mmtel.json", {}).get(number)
    if isinstance(conf, list):
        now = time.time()
        active = [c for c in conf if c.get("start", 0) <= now < c.get("end", 1e12)]
        conf = max(active, key=lambda c: c.get("start", 0)) if active else None
    return conf or {}


class Mtas(b2bua.B2bua):
    name = "mtas"

    def route(self, call):
        loop = self.faults.loops.pop(call.req.call_id, None) if self.faults else None
        if loop and call.odi_route:
            # fault "loop" (a misconfigured iFC chain): the session goes back to the S-CSCF without the original
            # dialog identifier, as a new request
            return self.connect(call, call.req.ruri, next_hop=s.uri_hostport(s.uri_of(call.odi_route[0])))
        served = s.number_of(call.served)
        call.data["svc"] = svc = services(served) if served else {}
        call.data["served"] = served
        call.data["diversions"] = len(call.req.values("History-Info"))
        if call.sescase == "orig":
            if svc.get("baoc"):
                return self.refuse(call, 403, "Forbidden", svc)
            hdrs = [("Privacy", "id")] if svc.get("oir") else []
            return self.connect(call, call.req.ruri, headers=hdrs)
        # terminating
        if svc.get("baic"):
            return self.refuse(call, 603, "Decline", svc)
        anonymous = "id" in call.req.get("Privacy") or "anonymous" in call.req.get("From").lower()
        if svc.get("acr") and anonymous:
            return self.refuse(call, 433, "Anonymity Disallowed", svc)
        if svc.get("cfu"):
            return self.forward(call, "cfu")
        if "regstate=unreg" in call.req.get("P-Served-User") and svc.get("cfnrc"):
            return self.forward(call, "cfnrc")
        self.connect(call, call.req.ruri)

    def refuse(self, call, code, reason, svc):
        if svc.get("announce") and MRF[0]:
            return self.announce(call, code, reason)
        self.reject(call, code, reason)

    # ------------------------------------------------------------ announcements (MRF)
    def announce(self, call, code, reason, seconds=3.0):
        """Early media from the MRF (183 towards the caller), then the final response."""
        call.data["announce"] = (code, reason)
        target = f"sip:announcement@{MRF[0]}:{MRF[1]};play=code-{code}"
        leg = self.connect(call, target, next_hop=MRF)
        leg.announcement = True
        call.later(seconds, self._announce_end, call)

    def _announce_end(self, call):
        code, reason = call.data["announce"]
        leg = call.b
        if leg and leg.state == "confirmed":
            leg.dlg.request("BYE")
            leg.state = "terminated"
        elif leg:
            leg.cancelled = True
            self.cancel_b(call)
        self.reject(call, code, reason)

    def on_b_answer(self, call, resp):
        if getattr(call.b, "announcement", False):
            # the MRF answers the media leg: towards the caller it is early media, not an answer
            call.b.suppress = True

    # ------------------------------------------------------------ forwarding
    def forward(self, call, kind):
        svc = call.data["svc"]
        target = svc.get(kind)
        if call.data["diversions"] >= MAX_DIVERSIONS:
            return self.reject(call, 480, "Too Many Diversions")
        call.data["diversions"] += 1
        self.event("cdiv", call=call.id, icid=call.icid, service=kind, served=call.data["served"], target=target)
        self.provisional(call, 181)
        hist = list(call.req.values("History-Info"))
        n = len(hist) + 1
        if not hist:
            hist.append(f"<{s.uri_of(call.req.ruri)}>;index=1")
        hist.append(f"<sip:{target}@{DOMAIN};user=phone?Reason=SIP%3Bcause%3D{CAUSE[kind]}>;index={n}.1;mp={n}")
        hdrs = [("History-Info", ", ".join(hist))]
        self.connect(call, f"sip:{target}@{DOMAIN};user=phone", headers=hdrs)

    def on_b_provisional(self, call, resp):
        svc = call.data.get("svc", {})
        if call.sescase != "orig" and svc.get("cfnr") and resp.code == 180 and not call.data.get("cfnr_timer"):
            call.data["cfnr_timer"] = call.later(float(svc.get("cfnr_timer", 8)), self._no_reply, call)

    def _no_reply(self, call):
        if call.answered or call.done:
            return
        self.cancel_b(call, 'SIP;cause=408;text="no reply"')
        self.forward(call, "cfnr")

    def on_b_failure(self, call, resp):
        if call.sescase == "orig":
            return False
        svc = call.data.get("svc", {})
        code = resp.code if resp else 408
        if code == 486 and svc.get("cfb"):
            self.forward(call, "cfb")
            return True
        if code in (480, 408, 503) and svc.get("cfnrc"):
            self.forward(call, "cfnrc")
            return True
        return False


if __name__ == "__main__":
    app.run(Mtas, "MTAS_IP")
