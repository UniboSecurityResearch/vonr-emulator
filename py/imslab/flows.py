"""Signalling flows of the dataset from the SIP messages captured in the IMS core.

A flow is the sequence of the messages of one session between the network functions, in time order, each as
    <sending NF>,<receiving NF>,<message ID>[-<response code>]
joined by ":" - the format of the SIP-Classifier paper (Iacobelli et al., IEEE TNSM 2026), with the network
function identifiers of its Table I and the message identifiers of its Table II: the requests by method, the
provisional responses 100, 180, 181, 182, 183 by their own identifier (T, R, W, Q, S), the other responses by the
identifier of the method of their CSeq followed by the code (I-200, P-200, I-487...).

The messages towards or from the UEs, the PSTN emulator and any address that is not a network function of the
lab are not part of the flows (the probes of the paper are in the IMS cores). The Call-IDs of one session are
put together (union-find) when they share an IMS charging identifier (P-Charging-Vector icid-value) or when a
B2BUA of the lab wrote them in its call map (the legs of an application server or of a gateway).
"""
from . import sip as s

REQUEST_IDS = {"ACK": "A", "BYE": "B", "CANCEL": "C", "SUBSCRIBE": "E", "REFER": "F", "INFO": "H",
               "INVITE": "I", "NOTIFY": "N", "PRACK": "P", "UPDATE": "U"}
PROVISIONAL_IDS = {100: "T", 180: "R", 181: "W", 182: "Q", 183: "S"}


def message_id(msg):
    """Identifier of a message in a flow (None for the methods that are not in the format)."""
    if msg.is_request:
        return REQUEST_IDS.get(msg.method)
    if msg.code in PROVISIONAL_IDS:
        return PROVISIONAL_IDS[msg.code]
    m = REQUEST_IDS.get(msg.cseq_method)
    return f"{m}-{msg.code}" if m else None


class UnionFind:
    def __init__(self):
        self.parent = {}

    def find(self, x):
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def build(messages, nf_of, links=(), retransmissions=True):
    """Flows of the captured messages.

    messages: [(time, src ip, dst ip, transport, bytes)] in time order (imslab.pcap.sip_messages)
    nf_of:    ip -> (operator, role, NF identifier or None) (topology.nf_map())
    links:    pairs of Call-IDs of the same session (call maps of the B2BUAs)
    retransmissions: False to keep only the first copy of a message sent again by the same sender to the same
              receiver (same transaction: Call-ID, CSeq, branch of the top Via, method or response code), as a
              probe that removes the retransmissions of SIP over UDP (over TCP they are not SIP messages)
    Returns [{"key", "call_ids", "steps": [(time, src NF, dst NF, message id, src op, dst op, Call-ID)], "icids",
    "all_call_ids"}], one per session that contains an INVITE between network functions (all_call_ids: also the
    Call-IDs of its legs towards the UEs, the PSTN and the CS lines)."""
    uf = UnionFind()
    parsed = []
    for t, src, dst, _proto, data in messages:
        try:
            msg = s.Msg.parse(data)
        except Exception:
            continue
        if not msg.first or not msg.call_id:
            continue
        a, b = nf_of.get(src), nf_of.get(dst)
        if not a or not b or not a[2] or not b[2]:
            # still useful to link the Call-IDs (e.g. the ICID seen on a leg towards a UE)
            if msg.icid:
                uf.union(msg.call_id, "icid:" + msg.icid)
            continue
        uf.find(msg.call_id)
        if msg.icid:
            uf.union(msg.call_id, "icid:" + msg.icid)
        parsed.append((t, a, b, msg))
    for x, y in links:
        if x and y:
            uf.union(x, y)
    groups = {}
    sent = set()
    for t, a, b, msg in parsed:
        mid = message_id(msg)
        if mid is None:
            continue
        if not retransmissions:
            key = (a, b, msg.call_id, msg.get("CSeq"), msg.branch, msg.method if msg.is_request else msg.code)
            if key in sent:
                continue
            sent.add(key)
        g = groups.setdefault(uf.find(msg.call_id), {"call_ids": set(), "steps": [], "icids": set(),
                                                     "has_invite": False})
        g["call_ids"].add(msg.call_id)
        if msg.icid:
            g["icids"].add(msg.icid)
        if msg.is_request and msg.method == "INVITE":
            g["has_invite"] = True
        g["steps"].append((t, a[2], b[2], mid, a[0], b[0], msg.call_id))
    members = {}
    for x in list(uf.parent):
        if not x.startswith("icid:"):
            members.setdefault(uf.find(x), set()).add(x)
    out = []
    for key, g in groups.items():
        if not g["has_invite"]:
            continue
        g["steps"].sort(key=lambda x: x[0])
        g["key"] = key
        g["all_call_ids"] = members.get(key, set()) | g["call_ids"]
        out.append(g)
    out.sort(key=lambda g: g["steps"][0][0])
    return out


def flow_string(steps):
    return ":".join(f"{st[1]},{st[2]},{st[3]}" for st in steps)
