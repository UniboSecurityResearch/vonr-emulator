#!/usr/bin/env python3
"""Conference focus of the BCCAS of an operator (port 5070 of the device, next to the AS of bccas.py): the ad hoc
conferences (RFC 4579, TS 24.605), hosting the public service identity sip:conference@<IMS domain> (the conference
factory, PSI direct routing from the I-CSCF). Not part of the default mix of the generator (variant "conference").

  - an INVITE to the conference factory creates a conference: 200 OK with the SDP of the focus and the Contact of
    the conference (;isfocus);
  - SUBSCRIBE (Event: conference) in the dialog of a participant: 200 OK and a NOTIFY with the conference state
    (conference-info), again when a participant joins or leaves;
  - REFER (Refer-To: <number>;method=INVITE): 202 Accepted, NOTIFY of the progress (message/sipfrag, RFC 3515)
    and an INVITE of the focus to the participant: towards the I-CSCF of this network for its subscribers, the IBCF
    for the other operators, the MGCF for the PSTN; when it answers, it is in the conference;
  - BYE of the creator: the other participants are released.
The calls of the focus are written in the call map (Call-IDs of the legs and ICID), like those of the B2BUAs.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # py/: imslab
from imslab import app, numbering, sdp as sdpmod, sip as s, ua  # noqa: E402

ENV = os.environ
DOMAIN = ENV["IMS_DOMAIN"]
ICSCF = (ENV["ICSCF_IP"], 4060)
IBCF = (ENV["IBCF_IP"], 5060)
GTW = (ENV["GTW_IP"], 5060)


class Conference:
    _n = 0

    def __init__(self, focus, req):
        Conference._n += 1
        self.id = f"conf-{Conference._n}"
        self.focus, self.icid = focus, req.icid
        self.legs = []                 # [{"dlg", "role", "number", "state", "sess", "rtp", "sub"}]
        self.version = 0
        self.uri = f"sip:{self.id}@{focus.ip}:{focus.port}"


class Bccas:
    def __init__(self, loop, ip, port, log=None, faults=None):
        self.loop, self.ip, self.port, self.log = loop, ip, port, log
        self.stack = s.Stack(loop, ip, port, self)
        self.faults = faults
        self.dialogs = {}              # (Call-ID, local tag) -> (conference, leg)
        self.rtp_port = 31000
        if faults:
            faults.attach(self)

    def event(self, kind, **kw):
        if self.log:
            self.log.write(kind, **kw)

    def next_port(self):
        self.rtp_port = 31000 + (self.rtp_port - 30998) % 2000
        return self.rtp_port

    def contact(self, conf):
        return f"<{conf.uri}>;isfocus"

    # ------------------------------------------------------------ requests
    def on_request(self, req, stx):
        if req.method == "ACK":
            return
        if req.to_tag:
            entry = self.dialogs.get((req.call_id, req.to_tag))
            if not entry:
                return self.stack.reply(stx, req.response(481))
            return self.in_dialog(entry[0], entry[1], req, stx)
        if req.method == "INVITE":
            if self.faults and self.faults.apply_request(self, req, stx):
                return
            return self.create(req, stx)
        if req.method == "CANCEL":
            return self.stack.reply(stx, req.response(200))
        self.stack.reply(stx, req.response(405))

    def create(self, req, stx):
        conf = Conference(self, req)
        self.stack.reply(stx, req.response(100))
        dlg = s.Dialog.from_request(self.stack, req, self.contact(conf))
        leg = self._leg(conf, dlg, "creator", s.number_of(s.uri_of(req.get("P-Asserted-Identity"))))
        self.dialogs[(dlg.call_id, dlg.local_tag)] = (conf, leg)
        m = sdpmod.media(req.sdp)
        codec = sdpmod.choose(req.sdp, leg["sess"].codecs) or "AMR-WB"
        body = leg["sess"].build(codecs=[codec], preconditions=False)
        self.stack.reply(stx, req.response(200, to_tag=dlg.local_tag, headers=[
            ("Contact", self.contact(conf)), ("Allow", ua.ALLOW), ("Supported", "timer")], body=body))
        if m:
            leg["rtp"] = ua.Rtp(self.loop, self.ip, leg["sess"].port)
            leg["rtp"].start((m[0], m[1]), sdpmod.CODECS[codec][0])
        leg["state"] = "joined"
        self.event("callmap", call=conf.id, icid=conf.icid, leg_a=req.call_id, leg_b=None, target=req.ruri,
                   served=conf.uri, sescase="focus")

    def _leg(self, conf, dlg, role, number):
        leg = {"dlg": dlg, "role": role, "number": number, "state": "init", "rtp": None, "sub": False,
               "sess": sdpmod.Session(self.ip, self.next_port())}
        conf.legs.append(leg)
        return leg

    def in_dialog(self, conf, leg, req, stx):
        m = req.method
        if m == "SUBSCRIBE":
            self.stack.reply(stx, req.response(200, headers=[("Expires", req.get("Expires") or "600"),
                                                              ("Contact", self.contact(conf))]))
            leg["sub"] = True
            self.notify_state(conf)
            return
        if m == "REFER":
            target = s.number_of(s.uri_of(req.get("Refer-To")))
            if not target:
                return self.stack.reply(stx, req.response(400))
            self.stack.reply(stx, req.response(202, headers=[("Contact", self.contact(conf))]))
            self._refer_notify(conf, leg, "SIP/2.0 100 Trying", active=True)
            self.invite(conf, leg, target)
            return
        if m == "BYE":
            self.stack.reply(stx, req.response(200))
            self._close_leg(leg)
            if leg["role"] == "creator":
                for other in conf.legs:
                    if other is not leg and other["state"] == "joined":
                        other["dlg"].request("BYE")
                        self._close_leg(other)
                self.event("call_end", call=conf.id, icid=conf.icid, reason="creator left")
            else:
                self.notify_state(conf)
            return
        if m in ("INVITE", "UPDATE"):
            body = leg["sess"].build(preconditions=False) if req.sdp else ""
            return self.stack.reply(stx, req.response(200, headers=[("Contact", self.contact(conf))], body=body))
        if m in ("NOTIFY", "INFO", "OPTIONS", "PRACK"):
            return self.stack.reply(stx, req.response(200))
        self.stack.reply(stx, req.response(405))

    # ------------------------------------------------------------ the focus invites a participant
    def invite(self, conf, referrer, number):
        kind, op = numbering.classify(number)
        if kind == "pstn":
            ruri, hop = f"sip:{number}@pstn.invalid;user=phone", GTW
        elif op and op != ENV["OP"]:
            ruri, hop = f"sip:{number}@{numbering.operator_var(op, 'IMS_DOMAIN')};user=phone", IBCF
        else:
            ruri, hop = f"sip:{number}@{DOMAIN};user=phone", ICSCF
        dlg = s.Dialog.new(self.stack, self.contact(conf), f"<sip:conference@{DOMAIN}>", f"<{ruri}>")
        dlg.remote_target = ruri
        dlg.next_hop = hop
        leg = self._leg(conf, dlg, "invited", number)
        self.dialogs[(dlg.call_id, dlg.local_tag)] = (conf, leg)
        hdrs = [("P-Asserted-Identity", f"<sip:conference@{DOMAIN}>"), ("Allow", ua.ALLOW),
                ("Referred-By", f"<sip:{referrer['number']}@{DOMAIN}>")]
        if conf.icid:
            hdrs.append(("P-Charging-Vector", f"icid-value={conf.icid};orig-ioi={DOMAIN}"))
        body = leg["sess"].build(preconditions=False)
        self.event("callmap", call=conf.id, icid=conf.icid, leg_a=referrer["dlg"].call_id, leg_b=dlg.call_id,
                   target=ruri, served=conf.uri, sescase="focus")
        dlg.request("INVITE", lambda tx, r: self._invite_response(conf, referrer, leg, r), headers=hdrs, body=body)

    def _invite_response(self, conf, referrer, leg, resp):
        if resp is None:
            leg["state"] = "failed"
            return self._refer_notify(conf, referrer, "SIP/2.0 408 Request Timeout", active=False)
        if resp.code < 200:
            if resp.to_tag:
                leg["dlg"].confirm(resp)
            if "100rel" in resp.options("Require") and resp.get("RSeq"):
                leg["dlg"].request("PRACK", headers=[("RAck", f"{resp.get('RSeq')} {resp.cseq} INVITE")])
            return
        if resp.code < 300:
            if leg["state"] == "joined":
                leg["dlg"].request("ACK", cseq=resp.cseq)
                return
            leg["dlg"].confirm(resp)
            leg["dlg"].request("ACK", cseq=resp.cseq)
            leg["state"] = "joined"
            self.dialogs[(leg["dlg"].call_id, leg["dlg"].local_tag)] = (conf, leg)
            m = sdpmod.media(resp.sdp)
            if m:
                leg["rtp"] = ua.Rtp(self.loop, self.ip, leg["sess"].port)
                leg["rtp"].start((m[0], m[1]), sdpmod.CODECS.get(sdpmod.choose(resp.sdp, leg["sess"].codecs)
                                                                 or "AMR-WB")[0])
            self._refer_notify(conf, referrer, "SIP/2.0 200 OK", active=False)
            self.notify_state(conf)
            return
        leg["state"] = "failed"
        self._refer_notify(conf, referrer, f"SIP/2.0 {resp.code} {resp.reason}", active=False)

    # ------------------------------------------------------------ notifications
    def _refer_notify(self, conf, leg, frag, active):
        if leg["state"] != "joined":
            return
        state = "active;expires=60" if active else "terminated;reason=noresource"
        leg["dlg"].request("NOTIFY", headers=[("Event", "refer"), ("Subscription-State", state)],
                           body=frag + "\r\n", ctype="message/sipfrag;version=2.0")

    def notify_state(self, conf):
        conf.version += 1
        users = "".join(f'<user entity="sip:{lg["number"]}@{DOMAIN}" state="full"><endpoint><status>'
                        f'{"connected" if lg["state"] == "joined" else "disconnected"}</status></endpoint></user>'
                        for lg in conf.legs if lg["number"])
        body = (f'<?xml version="1.0" encoding="UTF-8"?>\r\n<conference-info xmlns="urn:ietf:params:xml:ns:'
                f'conference-info" entity="{conf.uri}" state="full" version="{conf.version}"><users>{users}'
                f'</users></conference-info>\r\n')
        for lg in conf.legs:
            if lg["sub"] and lg["state"] == "joined":
                lg["dlg"].request("NOTIFY", headers=[("Event", "conference"), ("Subscription-State",
                                                                                "active;expires=600")],
                                  body=body, ctype="application/conference-info+xml")

    def _close_leg(self, leg):
        leg["state"] = "left"
        if leg["rtp"]:
            leg["rtp"].close()
            leg["rtp"] = None


if __name__ == "__main__":
    app.run(Bccas, "BCCAS_IP", port=5070)
