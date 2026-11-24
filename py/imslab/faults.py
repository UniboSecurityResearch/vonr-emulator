"""Faults injected into the application servers and gateways of the lab (the anomalies of the dataset).

The generator writes the faults of a run to /shared/control/faults.json, a list of objects:
  {"id": "f12", "device": "a_mtas", "type": "reply", "code": 500, "start": <epoch>, "end": <epoch>,
   "caller": "393100000001", "callee": "393200000002", "prob": 1.0}
and the devices read it again when it changes. A fault applies to the new calls (or to the messages) of the
device within [start, end) whose caller and callee match the given numbers (any, when missing; parties()) and, for
an application server, whose session case (sescase of the P-Served-User: orig, term) is the given one. Types:
  reply     the initial INVITE is answered with code (after delay seconds, 100 Trying first unless no_trying)
  drop      the initial INVITE is not answered at all (the S-CSCF times out: 408, DefaultHandling)
  delay     the initial INVITE is processed after delay seconds (slow application server)
  filter    the messages of the call with the given method (and code, for the responses) and direction (in,
            out) are dropped by the device (e.g. a lost ACK or BYE inside the network function)
  forget    the device forwards the initial INVITE, then loses the state of the call: every later message of
            the call, in and out, on both legs, is dropped (B2BUAs: the leg it opens is found by the ICID)
  release   the call is processed normally and, once answered, the device releases it after "after" seconds with
            a BYE on both legs (B2BUAs, b2bua.B2bua)
  loop      the device sends the session back without the original dialog identifier (the MTAS, mtas.py)
Every applied fault is written to the event log (kind "fault"), with the Call-ID and the ICID of the call:
the dataset exporter labels the dialog with it.
"""
import json
import os
import random
import re
import time

from . import sip as s

PATH = "/shared/control/faults.json"
IPV4 = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")


def parties(msg):
    """(numbers that can be the caller, numbers that can be the callee, the callee served) of a message, to match a
    fault.

    An initial INVITE goes from the caller (P-Asserted-Identity, From) to the callee served by this pass of the
    session: its Request-URI when it is a public identity, the To when it is a registered contact (sip:<IMSI>@<address
    of the UE>, the terminating leg of a roamer) or the address of a network function. The To also names the callee
    the caller dialled when the session was forwarded (the Request-URI is then the target of the diversion): a
    network function that sees the call once (IBCF, GTW, MSC) matches either, an application server with a session
    case only the callee served, or a diverted session would match again on its new originating pass. Every other
    message (in-dialog requests, responses) carries the numbers of the dialog in From and To, in the direction of the
    request that carries them (a BYE of the callee has the callee in From); its Request-URI is a contact."""
    pai = s.number_of(s.uri_of(msg.get("P-Asserted-Identity")))
    frm = s.number_of(s.uri_of(msg.get("From")))
    to = s.number_of(s.uri_of(msg.get("To")))
    if msg.is_request and msg.method == "INVITE" and msg.to_tag is None:
        public = msg.ruri.startswith("tel:") or not IPV4.match(s.uri_host(msg.ruri))
        served = (s.number_of(msg.ruri) if public else "") or to
        return {pai, frm} - {""}, {served, to} - {""}, {served} - {""}
    both = {pai, frm, to} - {""}
    return both, both, both


class Faults:
    def __init__(self, device, log):
        self.device, self.log = device, log
        self.faults = []
        self.mtime = None
        self.checked = 0
        self.forgotten = []          # calls whose state is lost: {"icid", "call_ids", "open", "t"}
        self.releases = {}           # Call-ID of the incoming INVITE -> fault "release"
        self.loops = {}              # Call-ID of the incoming INVITE -> fault "loop"

    def attach(self, app):
        app.stack.filters.append(lambda msg, direction, addr: self._filter(app, msg, direction))

    def _load(self):
        now = time.time()
        if now - self.checked < 0.3:
            return
        self.checked = now
        try:
            m = os.stat(PATH).st_mtime
        except OSError:
            self.faults, self.mtime = [], None
            return
        if m == self.mtime:
            return
        try:
            data = json.load(open(PATH))
        except (OSError, ValueError):
            return
        self.mtime = m
        self.faults = [f for f in data if f.get("device") == self.device]

    def active(self, msg, types):
        self._load()
        now = time.time()
        callers, callees, served = parties(msg)
        for f in self.faults:
            if f.get("type") not in types:
                continue
            if not f.get("start", 0) <= now < f.get("end", 1e12):
                continue
            if f.get("caller") and f["caller"] not in callers:
                continue
            if f.get("callee") and f["callee"] not in (served if f.get("sescase") else callees):
                continue
            if f.get("sescase") and msg.is_request and msg.method == "INVITE" and \
                    s.param(msg.get("P-Served-User"), "sescase") != f["sescase"]:
                continue
            if random.random() >= f.get("prob", 1.0):
                continue
            return f
        return None

    def note(self, f, msg, **kw):
        self.log.write("fault", fault=f.get("id"), type=f.get("type"), call_id=msg.call_id, icid=msg.icid,
                       method=msg.method, code=msg.code or None, **kw)

    def apply_request(self, app, req, stx, types=("reply", "drop", "delay", "forget", "release", "loop")):
        """Faults on a new initial INVITE: True if the fault took the request (no normal processing)."""
        f = self.active(req, types)
        if not f:
            return False
        self.note(f, req)
        t = f["type"]
        if t == "forget":
            # the INVITE goes on (and the 100 Trying back); the first INVITE of the leg the device opens leaves too
            now = time.time()
            self.forgotten = [x for x in self.forgotten if now - x["t"] < 120]
            self.forgotten.append({"icid": req.icid, "call_ids": {req.call_id}, "open": True, "t": now})
            return False
        if t in ("release", "loop"):
            (self.releases if t == "release" else self.loops)[req.call_id] = f
            return False
        if t == "drop":
            return True
        if t == "reply":
            if not f.get("no_trying"):
                app.stack.reply(stx, req.response(100))
            resp = req.response(int(f.get("code", 500)), f.get("reason"), to_tag=s.gen_tag())
            if f.get("retry_after"):
                resp.add("Retry-After", str(f["retry_after"]))
            app.loop.call_later(float(f.get("delay", 0)), app.stack.reply, stx, resp)
            return True
        if t == "delay":
            app.loop.call_later(float(f.get("delay", 2)), self._resume, app, req, stx)
            return True
        return False

    def _resume(self, app, req, stx):
        app.stack.reply(stx, req.response(100))
        from .b2bua import Call
        call = Call(app, req, stx)
        app.calls[(req.call_id, call.a.dlg.local_tag)] = (call, call.a)
        app.by_branch[req.branch] = call
        app.route(call)

    def _forgotten(self, msg, direction):
        """False for a message of a call whose state is lost (dropped)."""
        for x in self.forgotten:
            if msg.call_id in x["call_ids"]:
                # the 100 Trying of the incoming INVITE leaves before the state is lost
                return direction == "out" and x["open"] and not msg.is_request and msg.code == 100
            if direction == "out" and x["open"] and msg.is_request and msg.method == "INVITE" and msg.icid \
                    and msg.icid == x["icid"]:
                # the INVITE of the outgoing leg (same ICID), built before the state is lost
                x["call_ids"].add(msg.call_id)
                x["open"] = False
                return True
        return True

    def _filter(self, app, msg, direction):
        if self.forgotten and not self._forgotten(msg, direction):
            return False
        if not self.faults and (time.time() - self.checked) < 0.3:
            return True
        f = self.active(msg, ("filter",))
        if not f or f.get("direction", "out") != direction:
            return True
        if f.get("method") and f["method"] != msg.method:
            return True
        if f.get("code") and int(f["code"]) != msg.code:
            return True
        if not f.get("requests", True) and msg.is_request:
            return True
        self.note(f, msg, direction=direction)
        return False
