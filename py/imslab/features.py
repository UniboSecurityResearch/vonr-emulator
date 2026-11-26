"""Aggregate features of signalling flows (the format of the SIP-Classifier dataset), used by the calibration of the
generator (scripts/calibrate.py) and by the comparison of a run with a reference corpus.

The features of a flow are binary: the network functions it crosses, the one that sends its first message (where the
session enters the observed core: a P-CSCF for a call of a subscriber, the GTW or the IBCF for a call from another
network...), the message identifiers it contains (181, 182, 183, INFO, UPDATE, PRACK, CANCEL, BYE...), the
response codes to INVITE it contains and its length (one of LENGTHS, in messages). The features of a set of flows are
their means (the share of flows with each feature).
"""
import collections

NFS = ("ASLI", "ATCF", "BCCAS", "ECSCF", "GTW", "IBCF", "ICSCF", "LBIMP", "MSC", "MTAS", "OPBMRF", "PCSCF", "SCSCF",
       "SLEVOOSP")
# network functions of the operational corpus that the lab does not have
OTHER_NFS = ("TSC", "Undefined")
MESSAGES = ("W", "Q", "S", "R", "H", "U", "P", "C", "B", "F", "N", "E")
INVITE_CODES = ("200", "403", "404", "407", "408", "480", "486", "487", "500", "503", "603", "433", "484")
LENGTHS = ((1, 4), (5, 15), (16, 50), (51, 10 ** 9))      # classes of the number of messages of a flow


def length_key(lo, hi):
    return f"len:{lo}-{hi}" if hi < 10 ** 9 else f"len:{lo}+"


def steps(flow):
    out = []
    for step in flow.split(":"):
        parts = step.split(",")
        if len(parts) == 3:
            out.append(tuple(parts))
    return out


def flow_features(flow):
    """{feature: 0/1} of one flow."""
    st = steps(flow)
    nfs = {x for a, b, _m in st for x in (a, b)}
    msgs = {m.split("-")[0] for _a, _b, m in st}
    codes = {m.split("-")[1] for _a, _b, m in st if m.startswith("I-")}
    f = {f"nf:{n}": int(n in nfs) for n in NFS}
    f.update({f"first:{n}": int(bool(st) and st[0][0] == n) for n in NFS})
    f.update({f"msg:{m}": int(m in msgs) for m in MESSAGES})
    f.update({f"inv:{c}": int(c in codes) for c in INVITE_CODES})
    f.update({length_key(lo, hi): int(lo <= len(st) <= hi) for lo, hi in LENGTHS})
    return f


def keys():
    return ([f"nf:{n}" for n in NFS] + [f"first:{n}" for n in NFS] + [f"msg:{m}" for m in MESSAGES]
            + [f"inv:{c}" for c in INVITE_CODES] + [length_key(lo, hi) for lo, hi in LENGTHS])


def mean_features(flows):
    """Share of the flows with each feature, and the number of flows."""
    flows = list(flows)
    acc = collections.Counter()
    for fl in flows:
        acc.update(flow_features(fl))
    n = len(flows) or 1
    return {k: acc[k] / n for k in keys()}, len(flows)
