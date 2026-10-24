#!/usr/bin/env python3
"""MRF of an operator: announcements and tones for the application servers (Mr'/Cr, reached directly by the
MTAS). An INVITE gets 183 Session Progress with the SDP of the MRF and the announcement as early media (RTP
towards the offer), until CANCEL (487) or BYE; with ;answer in the Request-URI it answers 200 OK instead.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # py/: imslab
from imslab import app, sdp as sdpmod, sip as s, ua  # noqa: E402


class Mrf:
    def __init__(self, loop, ip, port, log=None, faults=None):
        self.loop, self.ip, self.log = loop, ip, log
        self.stack = s.Stack(loop, ip, port, self)
        self.faults = faults
        self.calls = {}
        self.port = 30000
        if faults:
            faults.attach(self)

    def on_request(self, req, stx):
        key = (req.call_id, req.to_tag)
        if req.method == "INVITE" and not req.to_tag:
            if self.faults and self.faults.apply_request(self, req, stx):
                return
            tag = s.gen_tag()
            self.port = 30000 + (self.port - 29998) % 2000
            sess = sdpmod.Session(self.ip, self.port, codecs=["AMR-WB", "AMR", "PCMU"])
            codec = sdpmod.choose(req.sdp, sess.codecs) or "AMR-WB"
            body = sess.build(codecs=[codec], preconditions=False, direction="sendonly")
            rtp = ua.Rtp(self.loop, self.ip, self.port)
            m = sdpmod.media(req.sdp)
            if m:
                rtp.start((m[0], m[1]), sdpmod.CODECS[codec][0])
            self.calls[(req.call_id, tag)] = (stx, rtp)
            self.calls[("branch", req.branch)] = (stx, rtp, tag)
            code = 200 if ";answer" in req.ruri else 183
            self.stack.reply(stx, req.response(code, to_tag=tag, headers=[("Contact", f"<sip:mrf@{self.ip}:5060>")],
                                               body=body))
            if self.log:
                self.log.write("announcement", call_id=req.call_id, icid=req.icid, ruri=req.ruri)
            return
        if req.method == "CANCEL":
            entry = self.calls.pop(("branch", req.branch), None)
            self.stack.reply(stx, req.response(200 if entry else 481))
            if entry:
                inv, rtp, tag = entry
                rtp.close()
                self.stack.reply(inv, inv.req.response(487, to_tag=tag))
            return
        if req.method == "ACK":
            return
        if key in self.calls:
            if req.method == "BYE":
                _, rtp = self.calls.pop(key)
                rtp.close()
            return self.stack.reply(stx, req.response(200))
        self.stack.reply(stx, req.response(481 if req.to_tag else 405))


if __name__ == "__main__":
    app.run(Mrf, "MRF_IP")
