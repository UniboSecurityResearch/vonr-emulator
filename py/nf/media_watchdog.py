#!/usr/bin/env python3
"""media_watchdog: the RTP inactivity timer of the P-CSCF of an operator (device <op>_rtpengine, next to RTPEngine).

Every second it lists the calls of RTPEngine (ng control protocol: list, query) and, for a call whose media from a UE
of this network (an address of the UE pool) carried packets and then none for MEDIA_TIMEOUT seconds while the media of
the other side still flows (the UE is gone, the call is not), asks the P-CSCF to end the dialog (Management Interface over UDP, dlg_end_dlg): the P-CSCF sends a BYE to both sides, as it does when
the access network loses a UE (e.g. out of radio coverage). Each release is an event of the run (media_timeout).
"""
import ipaddress
import json
import os
import random
import socket
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # py/: imslab
from imslab import runlog  # noqa: E402

ENV = os.environ
NG = (ENV["RTPENGINE_IP"], 2223)
MI = (ENV["PCSCF_IP"], 8080)
POOL = ipaddress.ip_network(ENV["UE_IPV4_IMS"], strict=False)
TIMEOUT = float(ENV.get("MEDIA_TIMEOUT", "6"))
ACTIVE = 3.0                         # seconds within which the other side has sent media


def bencode(x):
    if isinstance(x, int):
        return b"i%de" % x
    if isinstance(x, str):
        x = x.encode()
    if isinstance(x, bytes):
        return b"%d:%s" % (len(x), x)
    if isinstance(x, list):
        return b"l" + b"".join(bencode(v) for v in x) + b"e"
    return b"d" + b"".join(bencode(k) + bencode(v) for k, v in sorted(x.items())) + b"e"


def bdecode(data, i=0):
    """(value, next index) of the bencoded value at data[i]; strings decoded as text."""
    c = data[i:i + 1]
    if c == b"i":
        j = data.index(b"e", i)
        return int(data[i + 1:j]), j + 1
    if c in (b"l", b"d"):
        i += 1
        items = []
        while data[i:i + 1] != b"e":
            v, i = bdecode(data, i)
            items.append(v)
        return (items if c == b"l" else dict(zip(items[::2], items[1::2]))), i + 1
    j = data.index(b":", i)
    n = int(data[i:j])
    return data[j + 1:j + 1 + n].decode(errors="replace"), j + 1 + n


class Watchdog:
    def __init__(self):
        self.ng = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.ng.settimeout(1.0)
        self.mi = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.mi.settimeout(2.0)
        self.log = runlog.Log()
        self.released = {}           # Call-ID -> time of the release

    def command(self, cmd):
        cookie = f"{random.getrandbits(32):08x}"
        self.ng.sendto(cookie.encode() + b" " + bencode(cmd), NG)
        while True:
            data = self.ng.recv(65535)
            c, _, rest = data.partition(b" ")
            if c.decode(errors="replace") == cookie:
                return bdecode(rest)[0]

    def call_mi(self, method, params):
        req = {"jsonrpc": "2.0", "method": method, "params": params, "id": random.getrandbits(16)}
        self.mi.sendto(json.dumps(req).encode(), MI)
        return json.loads(self.mi.recv(65535).decode(errors="replace"))

    def idle_ue_stream(self, info, now):
        """True if a stream from the UE pool carried media and has been silent for TIMEOUT seconds, while a stream
        of the other side received media in the last ACTIVE seconds."""
        idle_ue, active = set(), set()
        for name, tag in (info.get("tags") or {}).items():
            for media in tag.get("medias") or []:
                for st in (media.get("streams") or [])[:1]:       # RTP (the second stream is RTCP)
                    addr = (st.get("endpoint") or {}).get("address", "")
                    packets = (st.get("stats") or {}).get("packets", 0)
                    last = int(st.get("last packet") or 0)
                    try:
                        from_ue = ipaddress.ip_address(addr) in POOL
                    except ValueError:
                        from_ue = False
                    if from_ue and packets > 0 and now - last >= TIMEOUT:
                        idle_ue.add(name)
                    if packets > 0 and now - last <= ACTIVE:
                        active.add(name)
        return bool(idle_ue) and bool(active - idle_ue)

    def end_dialog(self, call_id):
        r = self.call_mi("dlg_end_dlg", {"dialog_id": call_id})
        if "error" in r:
            # by the dialog identifier of dlg_list
            dialogs = self.call_mi("dlg_list", {}).get("result", {}).get("Dialogs", [])
            for d in dialogs:
                if d.get("callid") == call_id:
                    r = self.call_mi("dlg_end_dlg", {"dialog_id": str(d.get("ID"))})
                    break
        return r

    def check(self):
        now = time.time()
        self.released = {c: t for c, t in self.released.items() if now - t < 300}
        for call_id in self.command({"command": "list", "limit": 1000}).get("calls", []):
            if call_id in self.released:
                continue
            info = self.command({"command": "query", "call-id": call_id})
            if info.get("result") == "ok" and self.idle_ue_stream(info, now):
                self.released[call_id] = now
                r = self.end_dialog(call_id)
                ok = "error" not in r
                self.log.write("media_timeout", call_id=call_id, ended=ok)
                print(f"[media_watchdog] {call_id}: no media from the UE for {TIMEOUT:g} s, dialog "
                      f"{'ended' if ok else 'not ended: ' + json.dumps(r.get('error'))}", flush=True)

    def run(self):
        print(f"[media_watchdog] RTPEngine {NG[0]}, P-CSCF {MI[0]}, UE pool {POOL}, timeout {TIMEOUT:g} s",
              flush=True)
        while True:
            try:
                self.check()
            except (OSError, ValueError, KeyError) as e:
                print(f"[media_watchdog] {e!r}", flush=True)
            time.sleep(1.0)


if __name__ == "__main__":
    Watchdog().run()
