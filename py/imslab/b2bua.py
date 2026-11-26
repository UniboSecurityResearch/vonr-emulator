"""Routing B2BUA for the application servers and gateways of the VoNR Emulator lab (TS 24.229 clause 5.7.5).

A call has an incoming leg A (the INVITE received, usually from the S-CSCF) and an outgoing leg B. The B2BUA
  - answers 100 Trying at once and builds the outgoing INVITE from the incoming one: new Call-ID, tags, Via and
    Contact, the same Request-URI (or the one chosen by the service), body and end-to-end headers (identities,
    P-Charging-Vector with the ICID, Supported/Require, Privacy, History-Info...), and towards the S-CSCF the
    Route with the Original Dialog Identifier that the S-CSCF put in the incoming request, so that it continues
    with the next iFC;
  - relays the responses (the provisional ones reliable, with their RSeq, when the other side asked for it), the
    PRACKs (RAck mapped onto the INVITE of the other leg), UPDATE, INFO, re-INVITE, REFER, NOTIFY and BYE between
    the two legs, each leg with its own CSeq; the ACK of a 2xx end to end, when the other side sends it;
  - CANCEL of A: 200 to the CANCEL, CANCEL of B, then 487 to A.
The services subclass B2bua: route(call) decides what to do with a new call (reject, connect to a target,
answer itself...), on_b_failure(call, resp) may continue the call elsewhere (e.g. call forwarding on busy),
on_b_provisional / on_b_answer observe the call. Every call is written to the event log of the run (callmap)
with the Call-IDs of its legs and its ICID: the dataset exporter puts the legs together.
"""
import re
import time

from . import sip as s

# headers copied from the incoming INVITE to the outgoing one (end to end in a routing B2BUA)
E2E_HEADERS = ("P-Asserted-Identity", "P-Charging-Vector", "P-Access-Network-Info", "P-Visited-Network-Id",
               "Supported", "Require", "Allow", "Accept-Contact", "P-Asserted-Service", "P-Preferred-Service",
               "Privacy", "History-Info", "P-Early-Media", "Session-Expires", "Min-Se", "Reason",
               "Alert-Info", "Diversion", "User-Agent")
# headers copied into the relayed responses
RESP_HEADERS = ("RSeq", "Require", "Supported", "Allow", "P-Asserted-Identity", "P-Early-Media",
                "Session-Expires", "Reason", "Retry-After", "Warning", "Alert-Info", "History-Info",
                "P-Charging-Vector")
# headers copied into the relayed in-dialog requests
REQ_HEADERS = ("RAck", "Require", "Supported", "Event", "Subscription-State", "Refer-To", "Referred-By",
               "Reason", "Info-Package", "Recv-Info", "Session-Expires", "P-Charging-Vector")


class Leg:
    def __init__(self, call, dlg, uas):
        self.call, self.dlg, self.uas = call, dlg, uas
        self.invite = None          # UAS: the server transaction of the INVITE; UAC: the client transaction
        self.invite_cseq = None
        self.state = "init"         # init, early, confirmed, terminated
        self.final = None


class Call:
    _seq = 0

    def __init__(self, b2b, req, stx):
        Call._seq += 1
        self.id = f"{b2b.name}-{Call._seq}"
        self.b2b, self.req = b2b, req
        self.icid = req.icid
        self.started = time.time()
        self.a = Leg(self, s.Dialog.from_request(b2b.stack, req, b2b.contact()), True)
        self.a.invite, self.a.invite_cseq = stx, req.cseq
        self.b = None
        self.old_b = []
        self.served = s.uri_of(req.get("P-Served-User"))
        self.sescase = s.param(req.get("P-Served-User"), "sescase") or ""
        self.odi_route = [r for r in req.values("Route") if ";odi=" in r]
        self.answered = False
        self.done = False
        self.timers = []
        self.pending = {}           # (leg id, CSeq) of a relayed request -> server transaction to answer
        self.data = {}              # service state

    def other(self, leg):
        return self.b if leg is self.a else self.a

    def later(self, delay, fn, *args):
        t = self.b2b.loop.call_later(delay, fn, *args)
        self.timers.append(t)
        return t

    def cancel_timers(self):
        for t in self.timers:
            t.cancel()
        self.timers = []


class B2bua:
    """Base class of the B2BUA application servers: the transaction user of a Stack."""

    name = "b2bua"

    def __init__(self, loop, ip, port, log=None, faults=None):
        self.loop, self.ip, self.port = loop, ip, port
        self.stack = s.Stack(loop, ip, port, self)
        self.log, self.faults = log, faults
        self.calls = {}             # (Call-ID, local tag) -> (call, leg)
        self.by_branch = {}         # branch of the incoming INVITE -> call (CANCEL)
        if faults:
            faults.attach(self)

    def contact(self):
        return f"<sip:{self.name}@{self.ip}:{self.port}>"

    def event(self, kind, **kw):
        if self.log:
            self.log.write(kind, **kw)

    # ------------------------------------------------------------ dispatch
    def on_request(self, req, stx):
        if req.method == "CANCEL":
            return self._cancel(req, stx)
        key = (req.call_id, req.to_tag)
        if req.to_tag and key in self.calls:
            call, leg = self.calls[key]
            return self._in_dialog(call, leg, req, stx)
        if req.method == "ACK":
            return
        if req.to_tag:
            return self.stack.reply(stx, req.response(481))
        if req.method == "INVITE":
            if self.faults and self.faults.apply_request(self, req, stx):
                return
            self.stack.reply(stx, req.response(100))
            call = Call(self, req, stx)
            self.calls[(req.call_id, call.a.dlg.local_tag)] = (call, call.a)
            self.by_branch[req.branch] = call
            self.route(call)
            return
        self.on_out_of_dialog(req, stx)

    def on_out_of_dialog(self, req, stx):
        if req.method == "OPTIONS":
            return self.stack.reply(stx, req.response(200))
        if req.method == "REGISTER":
            return self.stack.reply(stx, req.response(200, headers=[("Contact", req.get("Contact"))]
                                                 if req.get("Contact") else ()))
        self.stack.reply(stx, req.response(405, headers=[("Allow", "INVITE, ACK, CANCEL, BYE, PRACK, UPDATE, "
                                                                   "INFO, REFER, NOTIFY, OPTIONS")]))

    def on_stray_response(self, resp):
        # a 2xx retransmitted after the end of the client transaction: the ACK again, if the call has one
        key = (resp.call_id, resp.from_tag)
        if key in self.calls and resp.method == "INVITE" and resp.code < 300:
            call, leg = self.calls[key]
            if leg.state == "confirmed" and getattr(leg, "last_ack", None):
                self.stack.request(leg.last_ack.copy(), leg.dlg.dest(), None)

    # ------------------------------------------------------------ services
    def route(self, call):
        """New call: by default connected to the same Request-URI (proxy-like routing B2BUA)."""
        self.connect(call, call.req.ruri)

    def on_b_failure(self, call, resp):
        """Final failure of the B leg (resp None at the timeout): True if the service took over."""
        return False

    def on_b_provisional(self, call, resp):
        pass

    def on_b_answer(self, call, resp):
        pass

    def on_ended(self, call, reason):
        pass

    # ------------------------------------------------------------ actions
    def reject(self, call, code, reason=None, headers=()):
        resp = call.req.response(code, reason, to_tag=call.a.dlg.local_tag, headers=headers)
        self._final_to_a(call, resp)

    def answer(self, call, sdp, headers=()):
        """The AS answers the call itself (e.g. an announcement): 200 OK with its SDP."""
        resp = call.req.response(200, to_tag=call.a.dlg.local_tag, headers=[("Contact", self.contact())] +
                                 list(headers), body=sdp)
        call.answered = True
        call.a.state = "confirmed"
        self.stack.reply(call.a.invite, resp)

    def provisional(self, call, code, headers=(), sdp=None):
        resp = call.req.response(code, to_tag=call.a.dlg.local_tag, headers=[("Contact", self.contact())] +
                                 list(headers), body=sdp or "")
        call.a.state = "early"
        self.stack.reply(call.a.invite, resp)

    def build_b_invite(self, call, target, next_hop=None, headers=()):
        req = call.req
        dlg = s.Dialog.new(self.stack, self.contact(), self.from_uri(call), re.sub(r";\s*tag=[^;>]*", "",
                                                                                   req.get("To")))
        dlg.remote_target = target
        m = s.Msg(f"INVITE {target} SIP/2.0")
        m.add("Via", self.stack.via())
        for r in ([] if next_hop else call.odi_route):
            m.add("Route", r)
        m.add("Max-Forwards", str(max(0, int(req.get("Max-Forwards") or 70) - 1)))
        m.add("From", f"{dlg.local_uri};tag={dlg.local_tag}")
        m.add("To", dlg.remote_uri)
        m.add("Call-ID", dlg.call_id)
        m.add("CSeq", f"{dlg.cseq} INVITE")
        m.add("Contact", self.contact())
        for h in E2E_HEADERS:
            vals = req.values(h) if h in ("Supported", "Require", "Allow") else [req.get(h)]
            for v in vals:
                if v:
                    m.add(h, v)
        for k, v in headers:
            m.set(k, v)
        if req.body:
            m.add("Content-Type", req.get("Content-Type"))
            m.body = req.body
        return dlg, m

    def from_uri(self, call):
        return re.sub(r";\s*tag=[^;>]*", "", call.req.get("From"))

    def connect(self, call, target, next_hop=None, headers=(), sdp=None):
        """Outgoing leg towards target (through the S-CSCF of the ODI Route unless next_hop is given)."""
        dlg, m = self.build_b_invite(call, target, next_hop, headers)
        if sdp is not None:
            m.set("Content-Type", "application/sdp")
            m.body = sdp
        if call.b:
            call.old_b.append(call.b)
        leg = Leg(call, dlg, False)
        leg.invite_cseq = dlg.cseq
        leg.msg = m
        call.b = leg
        self.calls[(dlg.call_id, dlg.local_tag)] = (call, leg)
        dest = next_hop or (s.uri_hostport(s.uri_of(m.values("Route")[0])) if m.values("Route")
                            else s.uri_hostport(target))
        leg.dest = dest
        leg.invite = self.stack.request(m, dest, lambda tx, r, leg=leg: self._b_response(call, leg, tx, r))
        self.event("callmap", call=call.id, icid=call.icid, leg_a=call.a.dlg.call_id, leg_b=dlg.call_id,
                   target=target, served=call.served, sescase=call.sescase)
        return leg

    def cancel_b(self, call, reason=None):
        leg = call.b
        if not leg or leg.state not in ("init", "early") or not leg.invite:
            return
        leg.cancelled = True
        if leg.state == "init" and not leg.invite.provisional:
            # CANCEL only after a provisional response (RFC 3261 clause 9.1)
            leg.cancel_pending = reason or True
            return
        self._send_cancel(leg, reason)

    def _send_cancel(self, leg, reason=None):
        inv = leg.msg
        c = s.Msg(f"CANCEL {inv.ruri} SIP/2.0")
        c.add("Via", inv.values("Via")[0])
        for r in inv.values("Route"):
            c.add("Route", r)
        c.add("From", inv.get("From"))
        c.add("To", inv.get("To"))
        c.add("Call-ID", inv.call_id)
        c.add("CSeq", f"{inv.cseq} CANCEL")
        c.add("Max-Forwards", "70")
        if reason and reason is not True:
            c.add("Reason", reason)
        self.stack.request(c, leg.dest, lambda tx, r: None)

    def hangup(self, call, reason=None):
        """BYE on the confirmed legs (or CANCEL/final response on the early ones)."""
        for leg in (call.a, call.b):
            if not leg or leg.state == "terminated":
                continue
            if leg.state == "confirmed":
                hdrs = [("Reason", reason)] if reason else []
                leg.dlg.request("BYE", headers=hdrs)
                leg.state = "terminated"
            elif leg is call.a:
                self.reject(call, 487)
            else:
                self.cancel_b(call)
        self.end(call, reason or "hangup")

    def end(self, call, reason):
        if call.done:
            return
        call.done = True
        call.cancel_timers()
        self.event("call_end", call=call.id, icid=call.icid, reason=reason, duration=round(time.time() -
                                                                                          call.started, 3))
        self.on_ended(call, reason)
        self.loop.call_later(40, self._forget, call)

    def _forget(self, call):
        for leg in [call.a, call.b] + call.old_b:
            if leg:
                self.calls.pop((leg.dlg.call_id, leg.dlg.local_tag), None)
        self.by_branch.pop(call.req.branch, None)

    # ------------------------------------------------------------ responses of B
    def _b_response(self, call, leg, tx, resp):
        if resp is None:
            leg.state = "terminated"
            if leg is call.b and not call.answered and not call.done and not getattr(leg, "cancelled", False):
                if not self.on_b_failure(call, None):
                    self.reject(call, 408)
            return
        if resp.code < 200:
            if getattr(leg, "cancel_pending", None) and resp.code >= 100:
                self._send_cancel(leg, leg.cancel_pending)
                leg.cancel_pending = None
            if resp.code == 100:
                return
            leg.dlg.confirm(resp)
            if resp.to_tag:
                leg.state = "early"
                self.calls[(leg.dlg.call_id, leg.dlg.local_tag)] = (call, leg)
            if leg is not call.b or call.done:
                return
            self.on_b_provisional(call, resp)
            if getattr(leg, "suppress", False):
                return
            self._relay_response(call, call.a, call.a.invite, resp)
            return
        if resp.code < 300:
            leg.dlg.confirm(resp)
            first = leg.state != "confirmed"
            leg.state = "confirmed"
            leg.final = resp.code
            if leg is not call.b or getattr(leg, "cancelled", False) or call.done:
                if first:
                    # answered while cancelled or replaced: ACK and BYE
                    self._ack(leg, resp)
                    leg.dlg.request("BYE")
                    leg.state = "terminated"
                return
            if not first:
                # 2xx retransmitted: our ACK was lost, or the caller has not acknowledged yet
                if getattr(leg, "last_ack", None):
                    self.stack.request(leg.last_ack.copy(), leg.dlg.dest(), None)
                return
            call.answered = True
            self.on_b_answer(call, resp)
            call.a.state = "confirmed"
            leg.pending_ack_cseq = resp.cseq
            self._relay_response(call, call.a, call.a.invite, resp)
            # fault "release" (imslab.faults): the network releases the answered call
            rel = self.faults.releases.pop(call.req.call_id, None) if self.faults else None
            if rel and not getattr(leg, "suppress", False):
                call.later(float(rel.get("after", 2.0)), self.hangup, call, rel.get("reason") or "Q.850;cause=16")
            return
        # final failure
        leg.state = "terminated"
        leg.final = resp.code
        if leg is not call.b or call.done:
            return
        if getattr(leg, "cancelled", False) and call.a.state == "terminated":
            return
        if not call.answered and self.on_b_failure(call, resp):
            return
        self._relay_response(call, call.a, call.a.invite, resp)
        if not call.answered:
            call.a.state = "terminated"
            self.end(call, f"failure {resp.code}")

    def _ack(self, leg, resp, body=None, ctype=None):
        ack = leg.dlg.build("ACK", body=body, ctype=ctype, cseq=resp.cseq)
        leg.last_ack = ack
        self.stack.request(ack.copy(), leg.dlg.dest(), None)

    def _relay_response(self, call, to_leg, stx, resp):
        """A response of the other leg, as the response of stx on to_leg."""
        if stx is None:
            return
        r = stx.req.response(resp.code, resp.reason, to_tag=to_leg.dlg.local_tag)
        for h in RESP_HEADERS:
            v = resp.get(h)
            if v:
                r.add(h, v)
        if resp.code > 100 and stx.req.method in ("INVITE", "UPDATE", "SUBSCRIBE", "REFER") and resp.code < 300:
            r.add("Contact", self.contact())
        if resp.body:
            r.add("Content-Type", resp.get("Content-Type"))
            r.body = resp.body
        if resp.code >= 200 and to_leg is call.a and stx is call.a.invite:
            to_leg.final = resp.code
        self.stack.reply(stx, r)

    def _final_to_a(self, call, resp):
        if call.a.state == "terminated" or call.a.invite is None or call.a.invite.final:
            return
        call.a.state = "terminated"
        self.stack.reply(call.a.invite, resp)
        self.end(call, f"rejected {resp.code}")

    # ------------------------------------------------------------ requests in the dialogs
    def _cancel(self, req, stx):
        call = self.by_branch.get(req.branch)
        if not call:
            return self.stack.reply(stx, req.response(481))
        self.stack.reply(stx, req.response(200))
        if call.answered or call.a.state == "terminated":
            return
        call.cancel_timers()
        if call.b and call.b.state in ("init", "early"):
            self.cancel_b(call, req.get("Reason") or None)
        self._final_to_a(call, call.req.response(487, to_tag=call.a.dlg.local_tag))

    def _in_dialog(self, call, leg, req, stx):
        other = call.other(leg)
        if req.method == "ACK":
            # end-to-end ACK of a 2xx to INVITE or re-INVITE: the ACK of the INVITE of the other leg
            if other and getattr(other, "pending_ack_cseq", None):
                ack = other.dlg.build("ACK", body=req.body or None, ctype=req.get("Content-Type") or None,
                                      cseq=other.pending_ack_cseq)
                other.last_ack = ack
                other.pending_ack_cseq = None
                self.stack.request(ack.copy(), other.dlg.dest(), None)
            return
        if self.on_in_dialog(call, leg, req, stx):
            return
        if other is None or other.state == "terminated":
            if req.method == "BYE":
                self.stack.reply(stx, req.response(200))
                leg.state = "terminated"
                self.end(call, "bye")
                return
            return self.stack.reply(stx, req.response(481))
        self._relay_request(call, leg, other, req, stx)

    def on_in_dialog(self, call, leg, req, stx):
        """Hook for the services (e.g. hold, transfer): True if handled."""
        return False

    def _relay_request(self, call, leg, other, req, stx):
        hdrs = []
        for h in REQ_HEADERS:
            v = req.get(h)
            if not v:
                continue
            if h == "RAck":
                # RAck: RSeq, CSeq and method of the INVITE of the leg the PRACK goes to (RFC 3262 clause 7.2)
                parts = v.split()
                if len(parts) == 3:
                    v = f"{parts[0]} {other.invite_cseq} {parts[2]}"
            hdrs.append((h, v))
        tx = other.dlg.request(req.method, lambda t, r: self._relayed_response(call, leg, other, req, stx, r),
                               headers=hdrs, body=req.body or None, ctype=req.get("Content-Type") or None)
        if req.method == "BYE":
            leg.state = "terminated"
            other.state = "terminated"
            self.end(call, "bye")
        return tx

    def _relayed_response(self, call, leg, other, req, stx, resp):
        if resp is None:
            resp = req.response(408)
        if resp.code == 100:
            return
        if req.method == "INVITE" and 200 <= resp.code < 300:
            # re-INVITE answered: the other side ACKs it through us; target refresh (RFC 3261 clause 12.2.1.2)
            other.pending_ack_cseq = resp.cseq
            c = s.uri_of(resp.get("Contact"))
            if c:
                other.dlg.remote_target = c
        self._relay_response(call, leg, stx, resp)
