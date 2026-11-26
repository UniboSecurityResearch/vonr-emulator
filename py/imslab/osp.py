"""Open Settlement Protocol (ETSI TS 101 321) of the lab: the messages between the settlement points of the providers
(the SLEVOOSPs of the operators, the provider emulator) and the clearinghouse (py/nf/osp.py), over HTTP.

Before a call leaves for another provider, the settlement point sends an AuthorisationRequest (calling and called
numbers, Call-ID); the clearinghouse answers with an AuthorisationResponse: a status, and for an authorised call the
signalling address of the destination and a token, which travels with the INVITE (P-OSP-Auth-Token) and which the
receiving settlement point validates. At the end of the call each settlement point sends a UsageIndication (its role,
the duration) and the clearinghouse answers with a UsageConfirmation. The XML is a subset of the one of TS 101 321; the
token is signed with a key shared by the clearinghouse and the settlement points (HMAC-SHA256, instead of the S/MIME
signature of the specification).
"""
import base64
import hashlib
import hmac
import json
import os
import queue
import socket
import threading
import time
import urllib.error
import urllib.request
import uuid
import xml.etree.ElementTree as ET

PORT = 1080
TOKEN_HEADER = "P-OSP-Auth-Token"
TOKEN_VALIDITY = 60          # seconds in which an authorised call must start


def _ts(t=None):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t or time.time()))


def _message(body):
    root = ET.Element("Message", messageId=uuid.uuid4().hex[:16], random=str(uuid.uuid4().int % 10 ** 9))
    root.append(body)
    return ET.tostring(root, encoding="unicode")


def _sub(parent, tag, text=None, **attrs):
    e = ET.SubElement(parent, tag, **attrs)
    if text is not None:
        e.text = str(text)
    return e


def authorisation_request(call_id, source, destination, network):
    """AuthorisationRequest for a call from number source to number destination, of the provider network."""
    req = ET.Element("AuthorisationRequest", componentId=uuid.uuid4().hex[:8])
    _sub(req, "Timestamp", _ts())
    _sub(req, "CallId", base64.b64encode(call_id.encode()).decode(), encoding="base64")
    _sub(req, "SourceInfo", source, type="e164")
    _sub(req, "SourceAlternate", network, type="network")
    _sub(req, "DestinationInfo", destination, type="e164")
    _sub(req, "Service")
    _sub(req, "MaximumDestinations", 1)
    return _message(req)


def authorisation_response(code, description, transaction=None, destination=None, address=None, token=None,
                           call_id=None):
    resp = ET.Element("AuthorisationResponse", componentId=uuid.uuid4().hex[:8])
    _sub(resp, "Timestamp", _ts())
    st = _sub(resp, "Status")
    _sub(st, "Code", code)
    _sub(st, "Description", description)
    if code == 200:
        _sub(resp, "TransactionId", transaction)
        d = _sub(resp, "Destination")
        _sub(d, "DestinationInfo", destination, type="e164")
        _sub(d, "DestinationSignalAddress", address)
        _sub(d, "Token", token, encoding="base64")
        _sub(d, "ValidAfter", _ts())
        _sub(d, "ValidUntil", _ts(time.time() + TOKEN_VALIDITY))
        _sub(d, "CallId", base64.b64encode((call_id or "").encode()).decode(), encoding="base64")
    return _message(resp)


def usage_indication(role, transaction, call_id, source, destination, duration, cause):
    """UsageIndication of a settlement point (role "source" or "destination") at the end of a call."""
    ind = ET.Element("UsageIndication", componentId=uuid.uuid4().hex[:8])
    _sub(ind, "Timestamp", _ts())
    _sub(ind, "Role", role)
    _sub(ind, "TransactionId", transaction or "")
    _sub(ind, "CallId", base64.b64encode(call_id.encode()).decode(), encoding="base64")
    _sub(ind, "SourceInfo", source, type="e164")
    _sub(ind, "DestinationInfo", destination, type="e164")
    u = _sub(ind, "UsageDetail")
    _sub(u, "Service")
    _sub(u, "Amount", int(round(duration)))
    _sub(u, "Increment", 1)
    _sub(u, "Unit", "s")
    _sub(u, "TerminationCause", cause)
    return _message(ind)


def usage_confirmation(code=200, description="success"):
    conf = ET.Element("UsageConfirmation", componentId=uuid.uuid4().hex[:8])
    _sub(conf, "Timestamp", _ts())
    st = _sub(conf, "Status")
    _sub(st, "Code", code)
    _sub(st, "Description", description)
    return _message(conf)


def parse(text):
    """(kind, {field: value}) of a message: kind is the tag of its element (AuthorisationRequest...)."""
    root = ET.fromstring(text)
    body = root[0]
    out = {}
    for e in body.iter():
        if e is body:
            continue
        val = (e.text or "").strip()
        if e.get("encoding") == "base64" and e.tag == "CallId" and val:
            val = base64.b64decode(val).decode(errors="replace")
        out.setdefault(e.tag, val)
    return body.tag, out


# ------------------------------------------------------------------ tokens
def sign(key, claims):
    """Token of an authorisation: the claims (JSON) and their HMAC, base64."""
    data = json.dumps(claims, sort_keys=True, separators=(",", ":")).encode()
    mac = hmac.new(key.encode(), data, hashlib.sha256).hexdigest()
    return base64.b64encode(data + b"." + mac.encode()).decode()


def verify(key, token, destination=None, now=None):
    """The claims of a valid token (signature, validity, called number), or None."""
    try:
        raw = base64.b64decode(token or "", validate=True)
        data, mac = raw.rsplit(b".", 1)
    except (ValueError, TypeError):
        return None
    if not hmac.compare_digest(hmac.new(key.encode(), data, hashlib.sha256).hexdigest().encode(), mac):
        return None
    claims = json.loads(data)
    now = now or time.time()
    if not claims.get("nbf", 0) - 5 <= now <= claims.get("exp", 0):
        return None
    if destination and claims.get("dst") != destination:
        return None
    return claims


# ------------------------------------------------------------------ client
def post(url, body, timeout):
    """(status of the HTTP exchange, kind, fields) of a request to the clearinghouse; status None without an answer."""
    req = urllib.request.Request(url, data=body.encode(), headers={"Content-Type": "text/plain"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            kind, fields = parse(r.read().decode())
            return r.status, kind, fields
    except (urllib.error.URLError, OSError, ET.ParseError, IndexError):
        return None, None, {}


class Client:
    """Requests to the clearinghouse without blocking the event loop of a network function (imslab.sip.Loop): each in
    a thread, its result back to the loop through a socket pair."""

    def __init__(self, loop, url=None, timeout=3.0):
        self.loop, self.timeout = loop, timeout
        self.url = url or f"http://{os.environ.get('OSP_IP', '127.0.0.1')}:{PORT}/osp"
        self.results = queue.Queue()
        self.rx, self.tx = socket.socketpair()
        self.rx.setblocking(False)
        loop.add_reader(self.rx, self._ready)

    def request(self, body, callback, attempts=1):
        """callback(kind, fields) in the loop; kind None when the clearinghouse did not answer, after attempts."""
        def work():
            kind, fields = None, {}
            for _ in range(attempts):
                status, kind, fields = post(self.url, body, self.timeout)
                if status is not None:
                    break
            self.results.put((callback, kind, fields))
            self.tx.send(b"x")
        threading.Thread(target=work, daemon=True).start()

    def _ready(self):
        try:
            self.rx.recv(64)
        except BlockingIOError:
            pass
        while not self.results.empty():
            callback, kind, fields = self.results.get()
            callback(kind, fields)
