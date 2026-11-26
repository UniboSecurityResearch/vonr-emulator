"""SIP user agents of the lab: the IMS clients of the UEs (ue-agent) and the subscribers of the PSTN and of the
circuit-switched network (the emulators behind the gateways and the MSC servers).

An Endpoint is the transaction user of one Stack and has one or more Lines (a subscriber each, by number). A Line
originates the calls of the plan of the run and answers the incoming ones with the behaviour that the plan gives
it (default: answer after 1 s). The voice sessions follow GSMA IR.92: AMR-WB and AMR, preconditions (RFC 3312)
with the reliable 183 (RFC 3262) and the UPDATE (RFC 3311) when both sides support them, 100rel otherwise, hold and
resume with re-INVITE, DTMF in INFO, RTP at 50 packets/s while the call is active.

Plan entries (JSON, written by the generator):
  caller: {"id", "t": <epoch>, "role": "caller", "line": <number>, "target": <number>, "variant",
           "precondition": true, "rel100": true, "anonymous": false, "cancel_after": <s>, "talk": <s>,
           "hangup": "caller"|"callee", "hold": [<s>, <s>], "dtmf": <s>, "update": <s>, "ua_fault": {...}}
  callee: {"id", "t", "role": "callee", "line", "from": <number or "">, "answer": "accept"|"busy"|"decline"|
           "noanswer"|"unavailable"|"reject", "code", "ring": <s>, "talk": <s>, "hangup", "ua_fault": {...},
           "early_media": true (a 183 with the answer instead of the 180, e.g. the ringback tone of a network)}
ua_fault (anomalies of the user equipment): no_ack, no_prack, no_update, double_bye, no_bye_response,
  bye_before_ack, wrong_rack, malformed_sdp, cancel_after_answer, no_answer_prack (UAS: never answers the PRACK),
  radio_loss (seconds after the answer: the UE leaves the coverage, no more media and no answer to the requests).
Every call writes "call" events to the log: plan id, Call-ID, role, final code, times.
"""
import os
import random
import re
import socket
import struct
import time

from . import aka
from . import sdp as sdpmod
from . import sip as s

MMTEL = "urn:urn-7:3gpp-service.ims.icsi.mmtel"
EMERGENCY = tuple(os.environ.get("EMERGENCY_NUMBERS", "112").split())
MMTEL_REF = '+g.3gpp.icsi-ref="urn%3Aurn-7%3A3gpp-service.ims.icsi.mmtel"'
ALLOW = "INVITE, ACK, CANCEL, BYE, PRACK, UPDATE, INFO, REFER, NOTIFY, OPTIONS, MESSAGE"


class Rtp:
    """RTP stream of a call: 20 ms packets with an AMR-WB-sized payload towards the media address of the peer."""

    def __init__(self, loop, ip, port):
        self.loop = loop
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((ip, port))
        self.sock.setblocking(False)
        self.peer = None
        self.ssrc = random.getrandbits(32)
        self.seq = random.getrandbits(16)
        self.ts = random.getrandbits(32)
        self.timer = None
        self.sent = self.received = 0
        self.sending = False
        loop.add_reader(self.sock, self._read)

    def start(self, peer, pt=97):
        self.peer, self.pt = peer, pt
        if not self.sending:
            self.sending = True
            self._tick()

    def pause(self):
        self.sending = False

    def _tick(self):
        if not self.sending or not self.peer:
            return
        hdr = struct.pack("!BBHII", 0x80, int(self.pt) & 0x7F, self.seq & 0xFFFF, self.ts & 0xFFFFFFFF, self.ssrc)
        try:
            self.sock.sendto(hdr + bytes(33), self.peer)
            self.sent += 1
        except OSError:
            pass
        self.seq += 1
        self.ts += 320
        self.timer = self.loop.call_later(0.02, self._tick)

    def _read(self):
        try:
            while True:
                self.sock.recv(2048)
                self.received += 1
        except (BlockingIOError, OSError):
            pass

    def close(self):
        self.sending = False
        if self.timer:
            self.timer.cancel()
        self.loop.remove_reader(self.sock)
        self.sock.close()


class UaCall:
    def __init__(self, line, role, plan):
        self.line, self.role, self.plan = line, role, plan or {}
        self.fault = self.plan.get("ua_fault") or {}
        self.dlg = None
        self.state = "init"
        self.invite = None           # UAC: the INVITE sent (Msg); UAS: the server transaction
        self.invite_tx = None
        self.sess = sdpmod.Session(line.ep.ip, line.ep.next_port())
        # the session name of the SDP carries the plan call: the callee finds its entry of the plan with it, whatever
        # the delays and the extra INVITEs that the anomalies of the network cause (the flows do not contain it)
        self.sess.name = self.plan.get("id") or "-"
        self.codec = "AMR-WB"
        self.rtp = None
        self.remote_media = None
        self.precondition = False
        self.rel100 = False
        self.rseq = random.randint(1, 1000)
        self.pending_rel = None      # UAS: reliable provisional waiting for its PRACK
        self.timers = []
        self.t0 = time.time()
        self.result = None
        self.answered = False
        self.updated = False
        self.ended = False

    def later(self, delay, fn, *args):
        t = self.line.ep.loop.call_later(delay, fn, *args)
        self.timers.append(t)
        return t

    def log(self, kind, **kw):
        self.line.ep.event("call", id=self.plan.get("id"), role=self.role, line=self.line.number, what=kind,
                           call_id=self.dlg.call_id if self.dlg else None, **kw)

    def start_media(self):
        if self.remote_media and not self.rtp:
            self.rtp = Rtp(self.line.ep.loop, self.line.ep.ip, self.sess.port)
        if self.rtp and self.remote_media:
            self.rtp.start(self.remote_media, sdpmod.CODECS.get(self.codec, ("97",))[0])

    def end(self, reason, code=None):
        if self.ended:
            return
        self.ended = True
        for t in self.timers:
            t.cancel()
        self.timers = []
        sent = self.rtp.sent if self.rtp else 0
        recv = self.rtp.received if self.rtp else 0
        if self.rtp:
            self.rtp.close()
        self.log("end", reason=reason, code=code, duration=round(time.time() - self.t0, 3), rtp_sent=sent,
                 rtp_received=recv)
        self.line.calls.discard(self)
        self.line.ep.forget(self)


class Line:
    """A subscriber: number, identities, the calls of the plan."""

    def __init__(self, ep, number, uri, domain, contact_user=None, imsi=None):
        self.ep, self.number, self.uri, self.domain = ep, number, uri, domain
        self.contact_user = contact_user or number
        self.imsi = imsi
        self.calls = set()
        self.expect = []             # callee plan entries
        self.taken = {}              # plan call -> its entry already matched (a second INVITE of the same call)
        self.route = []              # route set of the originating requests (P-CSCF, Service-Route)
        self.next_hop = None         # (ip, port) of the first hop
        self.registered = True
        self.pani = None
        self.digest_password = None  # SIP digest password, when the S-CSCF authenticates the INVITEs (407)

    def contact(self):
        c = f"<sip:{self.contact_user}@{self.ep.ip}:{self.ep.port}>"
        return c + (f";{MMTEL_REF}" if self.imsi else "")

    # ------------------------------------------------------------ originating
    def originate(self, plan):
        call = UaCall(self, "caller", plan)
        self.calls.add(call)
        target = plan["target"]
        ruri, next_hop, route = self.ep.route_for(self, plan)
        local = "<sip:anonymous@anonymous.invalid>" if plan.get("anonymous") else f"<{self.uri}>"
        dlg = s.Dialog.new(self.ep.stack, self.contact(), local, f"<{ruri}>")
        dlg.remote_target = ruri
        dlg.route = list(route)
        dlg.next_hop = next_hop
        call.dlg = dlg
        call.precondition = plan.get("precondition", True)
        call.rel100 = plan.get("rel100", True) or call.precondition
        hdrs = [("Allow", ALLOW)]
        sup = ["100rel"] if call.rel100 else []
        if call.precondition:
            sup.append("precondition")
        sup.append("timer")
        hdrs.append(("Supported", ", ".join(sup)))
        if call.precondition:
            hdrs.append(("Require", "precondition"))
        if self.imsi:
            hdrs += [("Accept-Contact", f"*;{MMTEL_REF}"), ("P-Preferred-Service", MMTEL),
                     ("P-Preferred-Identity", f"<{self.uri}>")]
            if self.pani:
                hdrs.append(("P-Access-Network-Info", self.pani))
        if plan.get("anonymous"):
            hdrs.append(("Privacy", "id"))
        for k, v in self.ep.extra_headers(self, plan):
            hdrs.append((k, v))
        body = call.sess.build(preconditions=call.precondition)
        if call.fault.get("malformed_sdp"):
            body = body.replace("m=audio", "m=audio  abc", 1)
        call.invite_hdrs, call.invite_body = hdrs, body
        m = dlg.build("INVITE", headers=hdrs, body=body)
        call.invite = m
        call.state = "calling"
        self.ep.track(call)
        call.log("invite", target=target, variant=plan.get("variant"))
        call.invite_tx = self.ep.stack.request(m, dlg.dest(), lambda tx, r: self._uac_response(call, tx, r))
        if plan.get("cancel_after") is not None:
            call.later(float(plan["cancel_after"]), self._cancel, call)
        return call

    def _cancel(self, call):
        if call.answered or call.ended:
            return
        tx = call.invite_tx
        if not tx or tx.final is not None:
            return
        if not tx.provisional:
            call.later(0.2, self._cancel, call)
            return
        inv = call.invite
        c = s.Msg(f"CANCEL {inv.ruri} SIP/2.0")
        c.add("Via", inv.values("Via")[0])
        for r in inv.values("Route"):
            c.add("Route", r)
        c.add("From", inv.get("From"))
        c.add("To", inv.get("To"))
        c.add("Call-ID", inv.call_id)
        c.add("CSeq", f"{inv.cseq} CANCEL")
        c.add("Max-Forwards", "70")
        call.log("cancel")
        self.ep.stack.request(c, call.dlg.dest(), lambda tx, r: None)

    def _uac_response(self, call, tx, resp):
        if resp is None:
            call.log("final", code=408, local=True)
            return call.end("timeout", 408)
        if call.ended and resp.code < 300:
            return
        if resp.code == 100:
            return
        if resp.code < 200:
            if resp.to_tag:
                call.dlg.confirm(resp)
                call.dlg.remote_target = s.uri_of(resp.get("Contact")) or call.dlg.remote_target
            call.log("provisional", code=resp.code)
            if resp.sdp:
                self._remote_sdp(call, resp.sdp)
            if "100rel" in resp.options("Require") and resp.get("RSeq"):
                self._prack(call, resp)
            return
        if resp.code < 300:
            if call.state == "confirmed":
                # 2xx retransmitted: the ACK again
                if getattr(call, "ack", None) and not call.fault.get("no_ack"):
                    self.ep.stack.request(call.ack.copy(), call.dlg.dest(), None)
                return
            call.dlg.confirm(resp)
            call.state = "confirmed"
            call.answered = True
            if resp.sdp:
                self._remote_sdp(call, resp.sdp)
            call.log("final", code=resp.code)
            if call.fault.get("cancel_after_answer"):
                self._cancel_late(call)
            ack = call.dlg.build("ACK", cseq=resp.cseq)
            call.ack = ack
            if call.fault.get("bye_before_ack"):
                self._bye(call)
                return
            if not call.fault.get("no_ack"):
                self.ep.stack.request(ack.copy(), call.dlg.dest(), None)
            call.start_media()
            self._schedule_talk(call)
            return
        if resp.code in (401, 407) and self.digest_password and not getattr(call, "authenticated", False):
            return self._authenticate(call, resp)
        call.log("final", code=resp.code)
        call.end("failure", resp.code)

    def _authenticate(self, call, resp):
        """A 407 (or 401) to the INVITE: the INVITE again, with the credentials of the SIP digest password (the ACK of
        the 407 left with its transaction)."""
        call.authenticated = True
        ch = aka.challenge(resp.get("Proxy-Authenticate" if resp.code == 407 else "WWW-Authenticate") or "")
        qop = "auth" if "auth" in ch.get("qop", "").split(",") else None
        cred = aka.authorization(self.number, ch.get("realm", ""), ch.get("nonce", ""), call.invite.ruri, "INVITE",
                                 self.digest_password.encode(), qop=qop, algorithm="MD5")
        hdrs = list(call.invite_hdrs) + [("Proxy-Authorization" if resp.code == 407 else "Authorization", cred)]
        call.invite = call.dlg.build("INVITE", headers=hdrs, body=call.invite_body)
        call.log("authenticate", code=resp.code)
        call.invite_tx = self.ep.stack.request(call.invite, call.dlg.dest(),
                                               lambda tx, r: self._uac_response(call, tx, r))

    def _cancel_late(self, call):
        # CANCEL racing with the 2xx (the UE pressed the red button as the callee answered)
        inv = call.invite
        c = s.Msg(f"CANCEL {inv.ruri} SIP/2.0")
        c.add("Via", inv.values("Via")[0])
        for r in inv.values("Route"):
            c.add("Route", r)
        c.add("From", inv.get("From"))
        c.add("To", inv.get("To"))
        c.add("Call-ID", inv.call_id)
        c.add("CSeq", f"{inv.cseq} CANCEL")
        c.add("Max-Forwards", "70")
        self.ep.stack.request(c, call.dlg.dest(), lambda tx, r: None)

    def _prack(self, call, resp):
        if call.fault.get("no_prack"):
            return
        rseq = int(resp.get("RSeq") or 0)
        if call.fault.get("wrong_rack"):
            rseq += 7
        tx = call.dlg.request("PRACK", lambda t, r: self._prack_response(call, resp, r),
                              headers=[("RAck", f"{rseq} {call.invite.cseq} INVITE")])
        return tx

    def _prack_response(self, call, prov, resp):
        if resp is None or resp.code >= 300 or call.ended:
            return
        # preconditions: once the 183 with the answer is acknowledged, the resources of this side are ready
        if call.precondition and prov.code == 183 and prov.sdp and not call.updated and \
                sdpmod.has_preconditions(prov.sdp) and not call.fault.get("no_update"):
            call.updated = True
            call.sess.local_qos = "sendrecv"
            call.dlg.request("UPDATE", lambda t, r: None, body=call.sess.build(preconditions=True))

    def _remote_sdp(self, call, sdp):
        m = sdpmod.media(sdp)
        if m:
            call.remote_media = (m[0], m[1])
            call.codec = sdpmod.choose(sdp, call.sess.codecs) or call.codec

    def _schedule_talk(self, call):
        p = call.plan
        talk = float(p.get("talk", 5))
        if p.get("hold"):
            at, back = p["hold"][0], p["hold"][1] if len(p["hold"]) > 1 else None
            call.later(float(at), self._reinvite, call, "sendonly")
            if back is not None:
                call.later(float(back), self._reinvite, call, "sendrecv")
        if p.get("dtmf") is not None:
            call.later(float(p["dtmf"]), self._info, call)
        if p.get("update") is not None:
            call.later(float(p["update"]), self._refresh, call)
        if p.get("invite") and call.role == "caller":
            # ad hoc conference (RFC 4579, TS 24.605): subscription to the conference state, then the focus is
            # asked to invite the participant
            call.later(0.3, self._conf_subscribe, call)
            call.later(1.0, self._conf_refer, call, p["invite"])
        if (p.get("hangup") or "caller") == call.role:
            call.later(talk, self._bye, call)
        if call.fault.get("radio_loss") is not None:
            call.later(float(call.fault["radio_loss"]), self._radio_loss, call)

    def _radio_loss(self, call):
        """ua_fault radio_loss: the UE leaves the radio coverage; the network notices it from the lack of media."""
        if call.ended:
            return
        call.lost = True
        call.log("radio_loss")
        call.end("radio_loss", 0)

    def _reinvite(self, call, direction):
        if call.ended or call.state != "confirmed":
            return
        call.sess.direction = direction
        call.log("reinvite", direction=direction)
        if direction != "sendrecv" and call.rtp:
            call.rtp.pause()

        def done(t, r):
            if r is not None and 200 <= r.code < 300:
                call.dlg.request("ACK", cseq=r.cseq)
                if direction == "sendrecv":
                    call.start_media()
        call.dlg.request("INVITE", done, body=call.sess.build(preconditions=False, direction=direction))

    def _conf_subscribe(self, call):
        if call.ended or call.state != "confirmed":
            return
        call.dlg.request("SUBSCRIBE", lambda t, r: None, headers=[("Event", "conference"), ("Expires", "600"),
                                                                    ("Accept", "application/conference-info+xml")])

    def _conf_refer(self, call, number):
        if call.ended or call.state != "confirmed":
            return
        call.log("refer", invite=number)
        call.dlg.request("REFER", lambda t, r: None,
                         headers=[("Refer-To", f"<sip:{number}@{self.domain};user=phone;method=INVITE>"),
                                  ("Referred-By", f"<{self.uri}>")])

    def _info(self, call):
        if call.ended or call.state != "confirmed":
            return
        call.dlg.request("INFO", lambda t, r: None, headers=[("Info-Package", "dtmf")],
                         body="Signal=5\r\nDuration=160\r\n", ctype="application/dtmf-relay")

    def _refresh(self, call):
        if call.ended or call.state != "confirmed":
            return
        call.dlg.request("UPDATE", lambda t, r: None, headers=[("Session-Expires", "1800;refresher=uac")])

    def _bye(self, call):
        if call.ended:
            return
        call.log("bye")

        def done(t, r):
            call.end("hangup", r.code if r else 408)
        call.dlg.request("BYE", done)
        if call.fault.get("double_bye"):
            call.later(0.5, lambda: call.dlg.request("BYE", lambda t, r: None))
        if call.rtp:
            call.rtp.pause()

    # ------------------------------------------------------------ terminating
    def incoming(self, req, stx):
        caller = s.number_of(s.uri_of(req.get("P-Asserted-Identity"))) or s.number_of(s.uri_of(req.get("From")))
        m = re.search(r"^s=(c\d+)\s*$", req.sdp or "", re.M)
        plan = self._take(m.group(1)) if m else self._match(caller)
        call = UaCall(self, "callee", plan)
        call.dlg = s.Dialog.from_request(self.ep.stack, req, self.contact())
        call.invite = stx
        self.calls.add(call)
        self.ep.track(call)
        call.log("incoming", caller=caller, variant=plan.get("variant") if plan else None, matched=bool(plan))
        offer = req.sdp
        if offer:
            self._remote_sdp(call, offer)
        call.precondition = sdpmod.has_preconditions(offer) and "precondition" in (req.options("Supported") |
                                                                                    req.options("Require"))
        call.rel100 = "100rel" in (req.options("Supported") | req.options("Require"))
        call.offer = offer
        what = (plan or {}).get("answer", "accept")
        delay = random.uniform(0.05, 0.25)
        if what in ("busy", "decline", "unavailable", "reject"):
            code = {"busy": 486, "decline": 603, "unavailable": 480}.get(what, int(plan.get("code", 488)))
            call.later(delay, self._reject, call, code)
            return
        if call.precondition:
            call.later(delay, self._send_183, call)
        else:
            call.later(delay, self._ring, call)

    def _take(self, call_id):
        """The plan entry of the plan call (session name of the SDP of the INVITE): the same one again for a second
        INVITE of the same call (e.g. sent again by an application server that restarted), None if not planned."""
        for p in self.expect:
            if p.get("id") == call_id:
                self.expect.remove(p)
                self.taken[call_id] = p
                return p
        return self.taken.get(call_id)

    def _match(self, caller):
        """The plan entry of an incoming call without a plan call in its SDP (e.g. the INVITE of a conference focus):
        of the same caller (when known), among the calls already started the most recent one; None if none."""
        now = time.time()
        started = [p for p in self.expect if now - 60 <= p["t"] <= now + 1
                   and not (p.get("from") and caller and p["from"] != caller)]
        best = max(started, key=lambda p: p["t"]) if started else None
        if best:
            self.expect.remove(best)
        return best

    def _reject(self, call, code):
        if call.ended:
            return
        resp = call.invite.req.response(code, to_tag=call.dlg.local_tag)
        self.ep.stack.reply(call.invite, resp)
        call.log("final", code=code)
        call.end("rejected", code)

    def _answer_sdp(self, call, preconditions):
        if preconditions:
            call.sess.local_qos = "none"
            call.sess.remote_qos = "none"
        return call.sess.build(codecs=[sdpmod.choose(call.offer, call.sess.codecs) or "AMR-WB"],
                               preconditions=preconditions, des_remote="mandatory")

    def _reliable(self, call, code, body=None):
        """Reliable provisional response (RFC 3262): retransmitted until its PRACK."""
        call.rseq += 1
        hdrs = [("Require", "100rel"), ("RSeq", str(call.rseq)), ("Contact", self.contact()), ("Allow", ALLOW)]
        if call.precondition and code == 183:
            hdrs[0] = ("Require", "100rel, precondition")
        resp = call.invite.req.response(code, to_tag=call.dlg.local_tag, headers=hdrs, body=body or "")
        call.pending_rel = (call.rseq, resp)
        self.ep.stack.reply(call.invite, resp)
        self._retransmit_rel(call, call.rseq, resp, s.T1)

    def _retransmit_rel(self, call, rseq, resp, interval):
        if call.ended or not call.pending_rel or call.pending_rel[0] != rseq or call.invite.final:
            return
        if interval > 32:
            return
        call.later(interval, self._retransmit_again, call, rseq, resp, interval)

    def _retransmit_again(self, call, rseq, resp, interval):
        if call.ended or not call.pending_rel or call.pending_rel[0] != rseq or call.invite.final:
            return
        self.ep.stack.send_raw(resp.to_bytes(), call.invite.addr)
        self._retransmit_rel(call, rseq, resp, interval * 2)

    def _send_183(self, call):
        if call.ended:
            return
        call.state = "early"
        self._reliable(call, 183, self._answer_sdp(call, True))
        call.waiting = "prack183"

    def _ring(self, call):
        if call.ended:
            return
        call.state = "early"
        # early media: a 183 with the answer instead of the 180 (reliable: the 200 then carries no answer again)
        early = bool(call.plan and call.plan.get("early_media"))
        code, body = (183, self._answer_sdp(call, False)) if early else (180, None)
        if call.rel100:
            self._reliable(call, code, body)
            call.waiting = "prack180"
            call.early_answer = early
        else:
            resp = call.invite.req.response(code, to_tag=call.dlg.local_tag, headers=[("Contact", self.contact())],
                                            body=body or "")
            self.ep.stack.reply(call.invite, resp)
            self._after_ring(call)

    def _after_ring(self, call):
        what = call.plan.get("answer", "accept") if call.plan else "accept"
        if what == "noanswer":
            return
        call.later(float(call.plan.get("ring", 1.0)) if call.plan else 1.0, self._answer, call)

    def _answer(self, call):
        if call.ended or call.answered or call.invite.final:
            return
        body = "" if call.precondition or getattr(call, "early_answer", False) else self._answer_sdp(call, False)
        resp = call.invite.req.response(200, to_tag=call.dlg.local_tag,
                                        headers=[("Contact", self.contact()), ("Allow", ALLOW),
                                                 ("Supported", "100rel, precondition, timer")], body=body)
        call.answered = True
        call.state = "confirmed"
        call.invite.on_no_ack = lambda stx: self._no_ack(call)
        self.ep.stack.reply(call.invite, resp)
        call.log("answer")
        call.start_media()
        if call.plan:
            self._schedule_talk(call)

    def _no_ack(self, call):
        # no ACK for the 2xx within 64*T1 (RFC 3261 clause 13.3.1.4): the session is terminated with a BYE
        call.log("no_ack")
        self._bye(call)

    # ------------------------------------------------------------ in the dialog
    def in_dialog(self, call, req, stx):
        if getattr(call, "lost", False):
            return                      # out of coverage: nothing reaches the UE
        m = req.method
        if m == "ACK":
            if call.role == "callee":
                call.log("ack")
            return
        if m == "PRACK":
            if call.fault.get("no_answer_prack"):
                return
            rack = req.get("RAck").split()
            if not call.pending_rel or not rack or int(rack[0]) != call.pending_rel[0]:
                return self.ep.stack.reply(stx, req.response(481))
            call.pending_rel = None
            self.ep.stack.reply(stx, req.response(200))
            w = getattr(call, "waiting", None)
            call.waiting = None
            if w == "prack183":
                call.waiting = "update"       # the caller will UPDATE when its resources are ready
                call.later(5, self._update_timeout, call)
            elif w == "prack180":
                self._after_ring(call)
            return
        if m == "UPDATE":
            if req.sdp:
                self._remote_sdp(call, req.sdp)
                call.sess.local_qos = "sendrecv"
                call.sess.remote_qos = "sendrecv"
                body = call.sess.build(codecs=[call.codec], preconditions=sdpmod.has_preconditions(req.sdp),
                                       des_remote="mandatory")
                self.ep.stack.reply(stx, req.response(200, to_tag=call.dlg.local_tag,
                                                      headers=[("Contact", self.contact())], body=body))
                if getattr(call, "waiting", None) == "update":
                    call.waiting = None
                    call.later(0.02, self._ring, call)
            else:
                self.ep.stack.reply(stx, req.response(200, headers=[("Contact", self.contact())]))
            return
        if m == "INVITE":
            # re-INVITE (hold, resume)
            if req.sdp:
                self._remote_sdp(call, req.sdp)
            d = sdpmod.media(req.sdp)
            mine = {"sendonly": "recvonly", "inactive": "inactive", "recvonly": "sendonly"}.get(d[3] if d else
                                                                                               "sendrecv", "sendrecv")
            call.sess.direction = mine
            body = call.sess.build(codecs=[call.codec], preconditions=False, direction=mine)
            self.ep.stack.reply(stx, req.response(200, to_tag=call.dlg.local_tag,
                                                  headers=[("Contact", self.contact())], body=body))
            if call.rtp:
                (call.start_media if mine == "sendrecv" else call.rtp.pause)()
            return
        if m == "BYE":
            if call.fault.get("no_bye_response"):
                return
            self.ep.stack.reply(stx, req.response(200))
            call.log("bye_received")
            call.end("remote_hangup", 200)
            return
        if m in ("INFO", "NOTIFY", "OPTIONS", "MESSAGE"):
            return self.ep.stack.reply(stx, req.response(200))
        self.ep.stack.reply(stx, req.response(405, headers=[("Allow", ALLOW)]))

    def _update_timeout(self, call):
        if getattr(call, "waiting", None) == "update" and not call.ended:
            # the caller never confirmed its resources: alert anyway (RFC 3312 optional strength)
            call.waiting = None
            self._ring(call)

    def cancelled(self, call):
        if call.answered or call.ended:
            return
        resp = call.invite.req.response(487, to_tag=call.dlg.local_tag)
        self.ep.stack.reply(call.invite, resp)
        call.log("cancelled")
        call.end("cancelled", 487)


class Endpoint:
    """Transaction user of a Stack, with its lines."""

    def __init__(self, loop, ip, port, log, name="ua", rtp_base=40000):
        self.loop, self.ip, self.port, self.log, self.name = loop, ip, port, log, name
        self.stack = s.Stack(loop, ip, port, self)
        self.lines = {}
        self.dialogs = {}            # (Call-ID, local tag) -> call
        self.by_branch = {}          # branch of the INVITE received -> call
        self.rtp_next = rtp_base
        self.rtp_base = rtp_base
        self.faults = None           # imslab.faults.Faults of a network function with lines (the MSC server)
        self.planned = []            # timers of the calls of the plan still to start

    def next_port(self):
        p = self.rtp_next
        self.rtp_next += 2
        if self.rtp_next > self.rtp_base + 1998:
            self.rtp_next = self.rtp_base
        return p

    def event(self, kind, **kw):
        if self.log:
            self.log.write(kind, ep=self.name, **kw)

    def extra_headers(self, line, plan):
        return []

    def route_for(self, line, plan):
        """(Request-URI, first hop, route set) of an originating call: by default towards the number in the domain
        of the line, through its route set (UE: P-CSCF and Service-Route) and its next hop."""
        target = plan["target"]
        if target in EMERGENCY:
            # emergency session (TS 24.229 clause 5.1.6.8.3): towards the P-CSCF only, not the Service-Route
            return "urn:service:sos", line.next_hop, line.route[:1]
        if not target.isdigit():
            # a public service identity (e.g. the conference factory)
            return f"sip:{target}@{plan.get('target_domain') or line.domain}", line.next_hop, line.route
        ruri = f"sip:{target}@{plan.get('target_domain') or line.domain};user=phone"
        return ruri, line.next_hop, line.route

    def add_line(self, line):
        self.lines[line.number] = line
        return line

    def track(self, call):
        self.dialogs[(call.dlg.call_id, call.dlg.local_tag)] = call
        if call.role == "callee":
            self.by_branch[call.invite.req.branch] = call

    def forget(self, call):
        self.loop.call_later(40, self.dialogs.pop, (call.dlg.call_id, call.dlg.local_tag), None)
        if call.role == "callee":
            self.loop.call_later(40, self.by_branch.pop, call.invite.req.branch, None)

    def line_for(self, req):
        num = s.number_of(req.ruri) or s.uri_user(req.ruri)
        if num in self.lines:
            return self.lines[num]
        # UE: Request-URI = registered contact (sip:<IMSI>@ip:port)
        for line in self.lines.values():
            if line.contact_user == s.uri_user(req.ruri):
                return line
        to = s.number_of(s.uri_of(req.get("To")))
        return self.lines.get(to)

    def on_request(self, req, stx):
        if req.method == "CANCEL":
            call = self.by_branch.get(req.branch)
            self.stack.reply(stx, req.response(200 if call else 481))
            if call:
                call.line.cancelled(call)
            return
        if req.to_tag:
            call = self.dialogs.get((req.call_id, req.to_tag))
            if call:
                return call.line.in_dialog(call, req, stx)
            if req.method != "ACK":
                self.stack.reply(stx, req.response(481))
            return
        if req.method == "ACK":
            return
        if req.method == "INVITE":
            if self.faults and self.faults.apply_request(self, req, stx, types=("reply", "drop")):
                return
            line = self.line_for(req)
            if not line:
                return self.stack.reply(stx, req.response(404))
            return line.incoming(req, stx)
        if req.method in ("OPTIONS", "MESSAGE", "NOTIFY"):
            return self.stack.reply(stx, req.response(200))
        self.stack.reply(stx, req.response(405, headers=[("Allow", ALLOW)]))

    def on_stray_response(self, resp):
        call = self.dialogs.get((resp.call_id, resp.from_tag))
        if call and resp.method == "INVITE" and resp.code < 300 and getattr(call, "ack", None) and \
                not call.fault.get("no_ack") and not getattr(call, "lost", False):
            self.stack.request(call.ack.copy(), call.dlg.dest(), None)

    # ------------------------------------------------------------ plan
    def load_plan(self, entries):
        """Schedules the entries of the plan that concern the lines of this endpoint (those still to come: an agent
        restarted during a run does not replay the calls already past)."""
        n = 0
        now = time.time()
        for p in entries:
            line = self.lines.get(p.get("line"))
            if not line or p["t"] < now - 2:
                continue
            if p["role"] == "caller":
                self.planned.append(self.loop.call_at(p["t"], line.originate, p))
            else:
                line.expect.append(p)
            n += 1
        return n

    def drop_plan(self):
        """The entries of the plan still to come, dropped when the run is over or interrupted: the calls not started
        yet and the incoming calls not arrived (else an interrupted run would go on calling into the next one)."""
        now = time.time()
        n = sum(1 for t in self.planned if not t.cancelled and t.when > now)
        for t in self.planned:
            t.cancel()
        self.planned = []
        for line in self.lines.values():
            n += len(line.expect)
            line.expect.clear()
        return n


def number_domain(number, plan_domains):
    """IMS domain of a number from a {prefix: domain} map (the numbering plan)."""
    for pre, dom in plan_domains.items():
        if number.startswith(pre):
            return dom
    return None
