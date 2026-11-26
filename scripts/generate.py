#!/usr/bin/env python3
"""generate.py: a run of the traffic generator - calls between the subscribers of the operators, the PSTN and the
circuit-switched networks, with injected anomalies - and its dataset.

    ./scripts/generate.py [--calls N] [--rate R] [--anomalies P] [--seed S] [--run NAME] [--plan-only]
                          [--profile uncalibrated|NAME] [--uniform | --uniform-anomalies] [--only VARIANT,...]
                          [--only-anomalies ANOMALY,...] [--latency CORE[,IPX]] [--stop-lab]

The plan (plan.json) is built from the catalogue (py/imslab/catalog.py): every call
is a variant (basic call, busy, no answer, forwarding, hold, PSTN, CS...) with a scope (one operator, two operators,
a roaming party) and a group (a member of the BCC group or not), between lines chosen accordingly, with its timing; a
fraction P of the calls gets an anomaly of the catalogue (a fault of a network function, of a user equipment or of
the transport). The weights of the variants, scopes, groups and anomalies are those of a profile: "uncalibrated" (the
catalogue, chosen without any reference corpus) or one calibrated on the aggregate statistics of a corpus
(profiles/<name>.json, scripts/calibrate.py). The generator writes the plans of the user agents
(plan/<device>.json), the MMTel services (control/mmtel.json), the faults of the network functions
(control/faults.json) and the lawful interception targets (control/li_targets.json); then it starts the captures
(scripts/capture.sh), publishes the run (control/run), applies the transport anomalies (netem) in their windows,
waits for the last call, stops the captures and exports the dataset (scripts/export.py). The run in progress is in
lab/shared/runs/<run> (the devices read its plans and write their captures and events there); at the end it moves
to runs/<run>, out of the lab.
"""
import argparse
import atexit
import concurrent.futures
import json
import os
import random
import signal
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "py"))
import topology as t  # noqa: E402
from imslab import catalog  # noqa: E402

SHARED = os.path.join(ROOT, "lab", "shared")
RUNS = os.path.join(ROOT, "runs")              # the runs that are over
FAULT_TAIL = 5                                 # seconds of the window of a fault after the end of its call
# seconds the lines of a call with an anomaly stay reserved after its planned end: the window of its fault and the
# delay an anomaly can cause (an application server that does not answer delays the call by the timeout of the S-CSCF)
ANOMALY_TAIL = 15
CONTROL = os.path.join(SHARED, "control")


class Lines:
    """The lines of the lab (5G, CS and PSTN subscribers) and when they are busy."""

    def __init__(self, li=()):
        self.lines = {}            # number -> {"kind", "op", "device", "bcc", "roaming", "li"}
        for op in t.OPERATORS:
            for i, _imsi, msisdn, _ip in t.subscribers(op):
                self.lines[msisdn] = {"kind": "ims", "op": op, "device": f"{op}_ue",
                                      "bcc": i <= t.OPERATORS[op]["bcc_users"],
                                      "digest": i in t.OPERATORS[op].get("digest_users", ())}
            for num in t.cs_subscribers(op):
                self.lines[num] = {"kind": "cs", "op": op, "device": f"{op}_msc"}
        for num in t.pstn_numbers():
            self.lines[num] = {"kind": "pstn", "op": None, "device": "pstn"}
        for num in t.EMERGENCY:
            self.lines[num] = {"kind": "psap", "op": None, "device": "pstn"}
        # the other service provider and the service numbers of the interconnected operators
        for num in t.provider_numbers():
            self.lines[num] = {"kind": "provider", "op": None, "device": "provider"}
        for op in t.OPERATORS:
            for num in t.service_numbers(op):
                self.lines[num] = {"kind": "svc", "op": op, "device": f"{op}_svcp"}
        # subscribers roaming in another network: IMS lines of their home operator, UEs in the visited network
        for r in t.roamers():
            self.lines[r["msisdn"]] = {"kind": "ims", "op": r["home"], "device": f"{r['visited']}_roam",
                                       "roaming": r["visited"], "hr": r["hr"]}
        # the lawful interception targets of the run
        for num in li:
            if num in self.lines:
                self.lines[num]["li"] = True
        self.busy = {n: [] for n in self.lines}

    def free(self, number, start, end):
        return all(end <= a or start >= b for a, b in self.busy[number])

    def take(self, number, start, end):
        self.busy[number].append((start, end))

    def pick(self, rnd, kind, op, start, end, exclude=(), roaming=None, bcc=None, digest=None, hr=None, li=None):
        """A free line of the kind (and of the operator); roaming, bcc, digest, li: True or False to require a roaming
        line, a member of the BCC group, a subscriber with a SIP digest password, a lawful interception target, or
        the opposite."""
        cands = [n for n, line in self.lines.items() if line["kind"] == kind and (op is None or line["op"] == op)
                 and (roaming is None or bool(line.get("roaming")) == roaming)
                 and (bcc is None or bool(line.get("bcc")) == bcc)
                 and (digest is None or bool(line.get("digest")) == digest)
                 and (hr is None or bool(line.get("hr")) == hr)
                 and (li is None or bool(line.get("li")) == li)
                 and n not in exclude and self.free(n, start, end)]
        return rnd.choice(cands) if cands else None


def pick_parties(rnd, lines, v, scope, group, span, challenged=None, intercepted=None):
    """Caller, callee and forwarding target (or None) of a call of the variant with the scope and the group (see
    catalog.realize), free in the span; None when the lines are busy. challenged: a 5G caller in its home network with
    (True) or without (False) a SIP digest password, i.e. whose INVITE the S-CSCF authenticates. intercepted: a 5G
    party that is a lawful interception target (True), none (False), or as the lines come (None)."""
    ck, tk = v["kind"]
    ops = list(t.OPERATORS)
    sides = [side for side, k in (("caller", ck), ("callee", tk)) if k in ("ims", "conf")]
    roam_side = rnd.choice(sides) if scope in ("roaming", "roaming-hr") else None
    bcc_side = rnd.choice([x for x in sides if x != roam_side]) if group == "bcc" else None
    li_side = rnd.choice([x for x in sides if x != roam_side] or sides) if intercepted and sides else None
    li = None if intercepted is None else False
    op_a = rnd.choice(ops)
    op_b = rnd.choice([o for o in ops if o != op_a]) if scope == "inter" else op_a

    def one(side, kind, op, exclude=()):
        if kind in ("pstn", "psap", "provider", "svc"):
            return lines.pick(rnd, kind, None, *span, exclude)
        if kind == "cs":
            return lines.pick(rnd, "cs", op, *span, exclude)
        target = True if side == li_side else li
        if side == roam_side:
            return lines.pick(rnd, "ims", None, *span, exclude, roaming=True, hr=scope == "roaming-hr", li=target)
        return lines.pick(rnd, "ims", op, *span, exclude, roaming=False,
                          bcc=True if side == bcc_side else (False if group == "none" else None),
                          digest=challenged if side == "caller" else None, li=target)

    caller = one("caller", ck, op_a)
    # conference: the "callee" is the participant that the focus invites (a 5G subscriber)
    callee = one("callee", tk, op_b, exclude=(caller,)) if caller else None
    if not callee:
        return None
    fwd = None
    if any(x == "fwd" for x in v.get("svc", {}).values()):
        fwd = lines.pick(rnd, "ims", op_b if scope == "local" else rnd.choice(ops), span[0], span[1] + 4,
                         exclude=(caller, callee), roaming=False, bcc=False if group == "none" else None, li=li)
        if not fwd:
            return None
    return caller, callee, fwd


def rng_value(rnd, v):
    return round(rnd.uniform(*v), 2) if isinstance(v, (tuple, list)) else v


def plan_calls(args, rnd, t0, li=()):
    """The calls of the run, with li the lawful interception targets."""
    lines = Lines(li)
    wts = weights(args)
    if not li:
        wts["intercepted"] = wts["intercepted_anomalous"] = None
    vw, aw = wts["variants"], wts["anomalies"]
    vnames = [v for v in catalog.VARIANTS if (v in args.only.split(",") if args.only else vw[v] > 0)]
    # the variants named with --only count even with weight 0 (e.g. conference)
    vweights = [vw[v] or 1 for v in vnames]
    # scopes, groups and setups of the calls without and with an anomaly
    dims = {d: {x: w for x, w in wts[d].items() if w > 0} for d in catalog.DIMENSIONS}
    adims = {d: {x: w for x, w in wts["anomalous"][d].items() if w > 0} for d in catalog.DIMENSIONS}
    # the anomalies of the profile that some variant of the profile allows (an anomaly that no call of the mix can
    # hit would leave its calls clean, below the share of the anomalies asked)
    anames = [a for a in catalog.ANOMALIES if (a in args.only_anomalies.split(",") if args.only_anomalies
                                               else aw[a] > 0) and any(catalog.compatible(a, v) for v in vnames)]
    args.anomaly_weights = {a: aw[a] or 1 for a in anames}
    # the weights actually used, in the plan (the calibration weighs the flows of a run by them)
    args.weights_used = dict(dims, variants=dict(zip(vnames, vweights)), anomalies=args.anomaly_weights,
                             anomalous=adims, challenged=wts["challenged"],
                             challenged_anomalous=wts["challenged_anomalous"], intercepted=wts["intercepted"],
                             intercepted_anomalous=wts["intercepted_anomalous"])
    calls, faults, mmtel, windows = [], [], {}, []
    when = t0
    n = 0
    attempts = 0
    draw, tries = None, 0
    while n < args.calls and attempts < args.calls * 50:
        attempts += 1
        # the draw of a call waits for free lines (a few tries), so busy lines do not bias the mix
        if draw is None or tries >= 20:
            draw = draw_call(rnd, args, vnames, vweights, dims, adims, anames)
            # an originating INVITE authenticated by the S-CSCF (a 5G caller with a SIP digest password)
            draw += (rnd.random() < wts["challenged_anomalous" if draw[1] else "challenged"],)
            # a party that is a lawful interception target (None: as the lines come)
            p_li = wts["intercepted_anomalous" if draw[1] else "intercepted"]
            draw += (None if p_li is None else rnd.random() < p_li,)
            tries = 0
        vname, aname, scope, group, setup, chal, icp = draw
        tries += 1
        v = catalog.VARIANTS[vname]
        ring = rng_value(rnd, (1.0, 3.0))
        talk = rng_value(rnd, v.get("talk", (2.0, 6.0)))
        dur = 2.0 + ring + talk + 2.0
        if "cancel_after" in v.get("caller", {}) or v.get("callee", {}).get("answer") == "noanswer":
            dur = 14.0
        start, end = when, when + dur
        ck, tk = v["kind"]
        # the lines of a call with an anomaly stay reserved longer: its fault matches the calls between the same
        # numbers, and the anomaly can delay it
        tail = ANOMALY_TAIL if aname else 2
        # (a roaming caller registers through the visited network: its home S-CSCF does not authenticate it)
        challenged = chal and v["kind"][0] == "ims" and v["kind"][1] != "psap"
        parties = pick_parties(rnd, lines, v, scope, group, (start - 0.5, end + tail), challenged, icp)
        if not parties:
            when += 0.5
            continue
        draw = None
        caller, callee, fwd = parties
        for num in (caller, callee) + ((fwd,) if fwd else ()):
            lines.take(num, start - 0.5, end + (tail + 4 if num == fwd else tail))
        n += 1
        cid = f"c{n:05d}"
        cl, tl = lines.lines[caller], lines.lines[callee]
        call = {"id": cid, "t": round(start, 3), "end": round(end, 3), "variant": vname, "caller": caller,
                "callee": callee, "caller_kind": ck, "callee_kind": tk, "orig_op": cl["op"] or ck,
                "term_op": tl["op"] or tk, "scope": scope, "group": group, "setup": setup, "anomaly": "",
                "anomaly_nf": "",
                "challenged": bool(cl.get("digest")),
                "intercepted": any(lines.lines[x].get("li") for x in (caller, callee, fwd) if x),
                "forward_to": fwd,
                "roaming": " ".join(f"{who}@{line['roaming']}" for who, line in (("caller", cl), ("callee", tl))
                                    if line.get("roaming"))}
        # the interconnected operator of a call with another provider or towards a service number: the one whose
        # SLEVOOSP it crosses (a transit towards the provider through any of them)
        if tk == "provider":
            call["via"] = rnd.choice([o for o in t.OPERATORS if t.interconnected(o)])
        elif tk == "svc":
            call["via"] = tl["op"]
        hangup = v.get("hangup", "caller")
        ce = {"id": cid, "t": call["t"], "role": "caller", "line": caller, "target": callee, "variant": vname,
              "talk": talk, "hangup": hangup, "device": cl["device"]}
        if call.get("via"):
            ce["via"] = call["via"]
        if tk == "conf":
            ce["target"], ce["invite"] = "conference", callee
        for k, val in v.get("caller", {}).items():
            ce[k] = list(val) if k == "hold" else rng_value(rnd, val)
        ce.update(catalog.CALLER_SETUP[setup])
        te = {"id": cid, "t": call["t"], "role": "callee", "line": callee, "from": caller if not ce.get(
            "anonymous") and tk != "conf" else "", "answer": "accept", "ring": ring, "talk": talk, "hangup": hangup,
              "device": tl["device"]}
        te.update(v.get("callee", {}))
        entries = [ce, te]
        if v.get("dial") == "incomplete":
            # the number of the callee with its last digit missing: the call never reaches the line
            ce["target"] = callee[:-1]
            entries = [ce]
        if fwd:
            fl = lines.lines[fwd]
            entries.append({"id": cid, "t": call["t"], "role": "callee", "line": fwd, "from": caller,
                            "answer": "accept", "ring": ring, "talk": talk, "hangup": hangup,
                            "device": fl["device"]})
        svc = {k: (fwd if val == "fwd" else val) for k, val in v.get("svc", {}).items()}
        # services active while the line is reserved for this call (the reservations never overlap)
        if svc:
            mmtel.setdefault(callee, []).append(dict(svc, start=start - 0.5, end=end + 2))
        if v.get("caller_svc"):
            mmtel.setdefault(caller, []).append(dict(v["caller_svc"], start=start - 0.5, end=end + 2))
        # anomaly
        if aname:
            a = catalog.ANOMALIES[aname]
            call["anomaly"] = aname
            if a["where"] == "nf":
                op = pick_op(rnd, a["role"], call, ck, tk)
                dev = a["role"] if a["role"] in SHARED_ROLES else f"{op}_{a['role']}"
                call["anomaly_nf"] = dev
                f = dict(a["fault"], id=f"f-{cid}", device=dev, start=start - 0.5, end=end + FAULT_TAIL,
                         caller=caller if not ce.get("anonymous") else "", callee=callee)
                if tk == "conf":
                    # a conference: the application servers see the caller towards the conference factory (no
                    # number), the IBCFs the focus calling a participant (no number of the caller)
                    f["callee" if a["role"] in APP_SERVERS else "caller"] = ""
                # the session case of the pass through the MTAS (a loop matches every pass): one of the sides of the
                # call that the operator of the MTAS serves
                if a["role"] == "mtas" and a["fault"]["type"] != "loop":
                    sides = [x for x, ok in (("orig", ck == "ims" and op == call["orig_op"]),
                                             ("term", tk == "ims" and op == call["term_op"]
                                              and vname not in catalog.ORIG_ONLY)) if ok]
                    f["sescase"] = rnd.choice(sides) if sides else "orig"
                faults.append(f)
            elif a["where"] == "ue":
                target = ce if a["side"] == "caller" else te
                target["ua_fault"] = a["ua_fault"]
                call["anomaly_nf"] = target["device"]
            else:
                w = window(rnd, aname, a, call, ck, tk, start, end, dur)
                call["anomaly_nf"] = " ".join(w["devices"])
                windows.append(w)
        call["entries"] = entries
        calls.append(call)
        when += rnd.expovariate(args.rate / 60.0)
    return calls, faults, mmtel, windows


def draw_call(rnd, args, vnames, vweights, dims, adims, anames):
    """(variant, anomaly or None, scope, group, setup) of a call. A call with an anomaly draws the anomaly first, with
    the weights of the profile, then a variant, scope, group and setup it can hit (catalog.compatible): the mix of
    the anomalies of a run is the one of its profile."""
    aname = None
    if anames and rnd.random() < args.anomalies:
        aname = rnd.choices(anames, [args.anomaly_weights[a] for a in anames])[0]
    weight = dict(zip(vnames, vweights))
    cands = [v for v in vnames if not aname or catalog.compatible(aname, v)]
    if not cands:
        aname, cands = None, vnames
    src = adims if aname else dims
    for _ in range(50):
        vname = rnd.choices(cands, [weight[v] for v in cands])[0]
        cell = catalog.realize(vname, *(rnd.choices(list(src[d]), list(src[d].values()))[0]
                                        for d in ("scopes", "groups", "setups")))
        if not aname or catalog.compatible(aname, vname, cell[0], cell[2]):
            return (vname, aname) + cell
    # the scopes and setups of the profile do not allow the anomaly on these variants (e.g. a fault of the IBCF
    # needs a call between operators or of a roamer): any scope, group and setup that allows it
    combos = [(sc, g, su) for sc in catalog.SCOPES for g in catalog.GROUPS for su in catalog.SETUPS]
    for _ in range(20):
        vname = rnd.choices(cands, [weight[v] for v in cands])[0]
        rnd.shuffle(combos)
        for combo in combos:
            cell = catalog.realize(vname, *combo)
            if catalog.compatible(aname, vname, cell[0], cell[2]):
                return (vname, aname) + cell
    return (vname, None) + cell


def weights(args):
    """Weights of the variants, anomalies, scopes, groups and setups (those of the calls with an anomaly under
    "anomalous"): the catalogue (uncalibrated profile), a calibrated profile (profiles/<name>.json,
    scripts/calibrate.py) or the same weight for all (--uniform, to measure them); --uniform-anomalies keeps the
    variants, scopes, groups and setups of the profile and gives every anomaly the same weight, with the scopes,
    groups and setups of the valid calls for the calls with an anomaly (to measure the anomalies on the calls of a
    calibrated profile)."""
    w = {"variants": {v: x["w"] for v, x in catalog.VARIANTS.items()},
         "anomalies": {a: x["w"] for a, x in catalog.ANOMALIES.items()}}
    w.update({d: dict(values) for d, values in catalog.DIMENSIONS.items()})
    challenged, intercepted = catalog.CHALLENGED, catalog.INTERCEPTED
    if args.uniform:
        w = {k: {x: 1 for x in values} for k, values in w.items()}
    elif args.profile and args.profile != "uncalibrated":
        prof = load_profile(args.profile)
        for k, values in w.items():
            w[k] = {x: prof.get(k, values).get(x, 0) for x in values}
        anomalous = prof.get("anomalous", {})
        w["anomalous"] = {d: {x: anomalous.get(d, w[d]).get(x, 0) for x in w[d]} for d in catalog.DIMENSIONS}
        if args.uniform_anomalies:
            w["anomalies"] = {x: 1 for x in w["anomalies"]}
            w["anomalous"] = {d: dict(w[d]) for d in catalog.DIMENSIONS}
        challenged = prof.get("challenged", challenged)
        intercepted = prof.get("intercepted", intercepted)
    w.setdefault("anomalous", {d: dict(w[d]) for d in catalog.DIMENSIONS})
    # share of the calls of a 5G caller authenticated by the S-CSCF (catalog.CHALLENGED, or the one of the corpus)
    w["challenged"] = challenged
    w["challenged_anomalous"] = challenged
    # share of the calls with a lawful interception target (catalog.INTERCEPTED, or the one of the corpus)
    w["intercepted"] = w["intercepted_anomalous"] = intercepted
    if args.profile and args.profile != "uncalibrated" and not args.uniform and not args.uniform_anomalies:
        anomalous = load_profile(args.profile).get("anomalous", {})
        w["challenged_anomalous"] = anomalous.get("challenged", challenged)
        w["intercepted_anomalous"] = anomalous.get("intercepted", intercepted)
    return w


def retransmissions(args):
    """The retransmissions in the flows of the dataset (scripts/export.py): those of a calibrated profile (drop when
    its corpus has none), otherwise keep."""
    if args.profile and args.profile != "uncalibrated" and not args.uniform:
        return load_profile(args.profile).get("retransmissions", "keep")
    return "keep"


def load_profile(name):
    path = name if os.path.exists(name) else os.path.join(ROOT, "profiles", f"{name}.json")
    with open(path) as f:
        return json.load(f)


def pick_op(rnd, role, call, ck, tk):
    """Operator whose network function the anomaly hits: one crossed by the call. The application servers are
    invoked by the iFCs of the 5G subscribers only: the side of a CS subscriber is served by the MSC server, and the
    participants of a conference are called by the focus; the IBCF of a conference is crossed by the focus calling a
    participant of another operator."""
    if call.get("via") and role in ("gtw", "scscf", "slevoosp", "lbimp"):
        return call["via"]
    app = role in APP_SERVERS
    served = ("ims",) if app else ("ims", "cs", "conf")
    cands = []
    if ck in served and call["orig_op"] != "pstn":
        cands.append(call["orig_op"])
    if tk in served and not (app and tk == "conf") and call["term_op"] != "pstn" \
            and call["variant"] not in catalog.ORIG_ONLY:
        cands.append(call["term_op"])
    if role == "gtw":
        cands = [o for o, k in ((call["orig_op"], ck), (call["term_op"], tk)) if k in ("ims", "cs")
                 and o != "pstn"]
    if role == "msc":
        cands = [o for o, k in ((call["orig_op"], ck), (call["term_op"], tk)) if k == "cs"]
    return rnd.choice(cands or list(t.OPERATORS))


NF_ADDR = {}                                   # (operator, role) -> addresses of the network function
for _ip, (_op, _role, _nf) in t.nf_map().items():
    NF_ADDR.setdefault((_op, _role), []).append(_ip)
OPENSIPS = ("pcscf", "icscf", "scscf")
APP_SERVERS = ("mtas", "asli")                 # invoked by the iFCs of the 5G subscribers
SHARED_ROLES = {r.name for r in t.SHARED}      # devices on ipx, outside the operators (e.g. the clearinghouse)


def processes(role):
    """pkill arguments that select the processes of the network function of a role."""
    return "-x opensips" if role in OPENSIPS else f"-f '^python3 -u /opt/lab/py/nf/{role}.py'"


def nf(op, role):
    """[operator, NF identifier of the dataset] of a network function."""
    return [op, t.NF_IDS.get(role, role.upper())]


def window(rnd, aname, a, call, ck, tk, start, end, dur):
    """The window of an anomaly of the network (netem, process, link, config) of a call: the devices it acts on,
    when, the commands to apply and to revert, and the messages it can hit in that window ("match": steps of the
    flows from src and/or to dst; "between": the calls between two operators), for the labels of the other calls."""
    w = {"call": call["id"], "anomaly": aname, "kind": a["where"]}
    where = a["where"]
    if where == "config":
        # the DNS of the operator of the caller loses the records of the domain of the operator of the callee
        op, peer = call["orig_op"], call["term_op"]
        zone = f"/etc/bind/sip_zone.{t.ims_domain(peer)}"
        # named reloads a zone only if its file is newer than the one it loaded: one second newer each time
        domain = t.ims_domain(peer)
        w.update(devices=[f"{op}_dns"], start=start - 0.5, end=end + 2, between=[op, peer], key=f"{op}_dns {zone}",
                 apply=[[f"{op}_dns", f"m=$(stat -c %Y {zone}); cp {zone} {zone}.lab && sed -i -e '/^entry/d' "
                                      f"-e '/^_sip/d' -e '/NAPTR/d' {zone} && touch -d @$((m+1)) {zone} && "
                                      f"rndc reload {domain}"]],
                 revert=[[f"{op}_dns", f"m=$(stat -c %Y {zone}); mv {zone}.lab {zone} && touch -d @$((m+1)) {zone} && "
                                       f"rndc reload {domain}"]])
        return w
    role = a["role"]
    op = pick_op(rnd, role, call, ck, tk)
    dev = f"{op}_{role}"
    at = start + round(rnd.uniform(0.0, 1.5), 2)
    if where == "net":
        w.update(devices=[dev], start=start + 0.2, end=start + min(dur, 6.0), match=[{"src": nf(op, role)},
                                                                                     {"dst": nf(op, role)}],
                 netem=a["netem"], key=f"netem {dev}")
    elif where == "process" and a.get("freeze"):
        w.update(devices=[dev], start=at, end=at + a["freeze"], match=[{"src": nf(op, role)}, {"dst": nf(op, role)}],
                 apply=[[dev, f"pkill -STOP {processes(role)}"]], revert=[[dev, f"pkill -CONT {processes(role)}"]],
                 key=f"freeze {dev}")
    elif where == "process":
        # killed: the supervisor of the device (lab_supervise) starts it again in about 2 s, without its state
        w.update(devices=[dev], start=at, end=at + 3.0, match=[{"src": nf(op, role)}, {"dst": nf(op, role)}],
                 apply=[[dev, f"pkill -9 {processes(role)}"]], revert=[])
    else:
        # link: the receiving devices drop (tc ingress) what they get from the other end, or the IP fragments
        prio = 10 + int(call["id"][1:]) % 40000          # the filters of this window (tc priority)
        if a.get("fragments"):
            ends = [(dev, None, op, role)]
        else:
            src_role = a["src"]
            if src_role == role:
                # the two IBCFs of the call on ipx
                ops = [o for o in (call["orig_op"], call["term_op"]) if o in t.OPERATORS]
                visited = [r.split("@")[1] for r in call["roaming"].split()]
                pair = list(dict.fromkeys(visited + ops))[:2]
                if len(pair) < 2:
                    pair = [op, rnd.choice([o for o in t.OPERATORS if o != op])]
                ends = [(f"{pair[0]}_{role}", (pair[1], src_role), pair[0], role)]
            else:
                ends = [(dev, (op, src_role), op, role)]
            if a.get("both"):
                ends += [(f"{s_op}_{s_role}", (r_op, r_role), s_op, s_role) for _d, (s_op, s_role), r_op, r_role
                         in list(ends)]
        apply, revert, match = [], [], []
        for d, src, r_op, r_role in ends:
            if src:
                rules = " ".join(f"tc filter add dev $d parent ffff: protocol ip prio {prio} u32 match ip src {ip}/32 "
                                 f"action drop;" for ip in NF_ADDR[src])
                match.append({"src": nf(*src), "dst": nf(r_op, r_role)})
            else:
                # the IP fragments but the last one (More Fragments flag): the datagram is never reassembled
                rules = f"tc filter add dev $d parent ffff: protocol ip prio {prio} u32 match u16 0x2000 0x2000 at 6 " \
                        f"action drop;"
                match.append({"dst": nf(r_op, r_role)})
            apply.append([d, "for d in $(ls /sys/class/net | grep ^eth); do tc qdisc add dev $d handle ffff: ingress "
                             f"2>/dev/null; {rules} done"])
            revert.append([d, "for d in $(ls /sys/class/net | grep ^eth); do "
                              f"tc filter del dev $d parent ffff: prio {prio} 2>/dev/null; done"])
        w.update(devices=list(dict.fromkeys(d for d, *_ in ends)), start=at, end=at + catalog.WINDOW, match=match,
                 apply=apply, revert=revert)
    return w


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, path)


def sh(cmd):
    return subprocess.run(cmd, shell=True, cwd=ROOT, capture_output=True, text=True)


def dexec(device, script):
    """A bash script in a device of the lab (docker exec on its container, scripts/lib.sh)."""
    return subprocess.run(["bash", "-c", 'source scripts/lib.sh && kexec "$0" bash -c "$1"', device, script],
                          cwd=ROOT, capture_output=True, text=True)


BASELINE = {}                                  # device -> {interface: netem delay} of --latency


def latencies(spec):
    """{device: {interface: netem delay}} of --latency CORE[,IPX] (milliseconds, one way, 10% jitter): CORE on the
    interfaces of the IMS network functions, IPX on those on the inter-operator network (routers, IBCFs, the shared
    devices)."""
    core, _, ipx = spec.partition(",")
    delay = {"core": float(core), "ipx": float(ipx or core)}
    out = {}

    def add(device, i, kind):
        if delay[kind] > 0:
            out.setdefault(device, {})[f"eth{i}"] = f"delay {delay[kind]:g}ms {delay[kind] / 10:g}ms"

    for op in t.OPERATORS:
        for r in t.roles(op):
            for i, (seg, _host, _var) in enumerate(r.ifaces):
                if seg == "ipx":
                    add(t.device(op, r.name), i, "ipx")
                elif seg == "ims" and r.name != "router":
                    add(t.device(op, r.name), i, "core")
    for r in t.SHARED:
        add(r.name, 0, "ipx")
    return out


def netem(device, args):
    """netem on every interface of a device (args None: removed), with the latency of --latency: an anomaly without
    a delay of its own keeps it, and at the end of the anomaly the interface goes back to it."""
    base = BASELINE.get(device, {})
    script = "for d in $(ls /sys/class/net | grep ^eth); do case $d in "
    for iface, delay in base.items():
        a = (args if "delay" in (args or "") else f"{delay} {args}") if args else delay
        script += f"{iface}) tc qdisc replace dev $d root netem {a};; "
    rest = f"tc qdisc replace dev $d root netem {args}" if args else "tc qdisc del dev $d root 2>/dev/null"
    script += f"*) {rest};; esac; done"
    return dexec(device, script)


def set_latency(on):
    """The latency of --latency on (or off from) every interface it concerns, on the devices in parallel."""
    def one(item):
        device, ifaces = item
        cmds = [f"tc qdisc {'replace' if on else 'del'} dev {i} root" + (f" netem {d}" if on else " 2>/dev/null")
                for i, d in ifaces.items()]
        dexec(device, "; ".join(cmds))
    with concurrent.futures.ThreadPoolExecutor(16) as ex:
        list(ex.map(one, BASELINE.items()))


def interrupted(*_args):
    raise KeyboardInterrupt


def main():
    # Ctrl-C, or SIGINT and SIGTERM also when the run was started in the background (where SIGINT is ignored): the run
    # stops with its cleanup (windows reverted, faults cleared, captures stopped, the run over for the devices)
    signal.signal(signal.SIGINT, interrupted)
    signal.signal(signal.SIGTERM, interrupted)
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--calls", type=int, default=100)
    ap.add_argument("--rate", type=float, default=20.0, help="calls per minute (Poisson arrivals)")
    ap.add_argument("--anomalies", type=float, default=None,
                    help="fraction of calls with an anomaly (default 0.3, or the one of the profile)")
    ap.add_argument("--profile", default="uncalibrated",
                    help="weights of the variants and anomalies: uncalibrated (the catalogue, default) or a calibrated "
                         "profile of profiles/ (scripts/calibrate.py), e.g. calibrated-sip-classifier")
    ap.add_argument("--uniform", action="store_true", help="every variant and anomaly with the same weight")
    ap.add_argument("--uniform-anomalies", action="store_true",
                    help="the variants of --profile, every anomaly with the same weight (calibrate.py --anomaly-runs)")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--run", default=None)
    ap.add_argument("--li-targets", type=int, default=1, help="lawful interception targets per operator")
    ap.add_argument("--latency", metavar="CORE[,IPX]",
                    help="one-way delay in ms (10%% jitter) on the IMS network functions and on the inter-operator "
                         "network (default: none, the latency of a lab on one machine)")
    ap.add_argument("--only", help="only these variants (comma-separated names of the catalogue)")
    ap.add_argument("--only-anomalies", help="only these anomalies (comma-separated names of the catalogue)")
    ap.add_argument("--plan-only", action="store_true", help="write the plan and stop")
    ap.add_argument("--no-export", action="store_true")
    ap.add_argument("--stop-lab", action="store_true",
                    help="stop the lab (kathara lclean of this lab) when the run is over, also after an error")
    args = ap.parse_args()
    if args.anomalies is None:
        prof = load_profile(args.profile) if args.profile != "uncalibrated" and not args.uniform else {}
        args.anomalies = prof.get("anomaly_fraction", 0.3)
    seed = args.seed if args.seed is not None else random.randrange(1 << 30)
    rnd = random.Random(seed)
    run = args.run or time.strftime("run-%Y%m%d-%H%M%S")
    run_dir = os.path.join(SHARED, "runs", run)
    if os.path.exists(os.path.join(RUNS, run)):
        sys.exit(f"run {run} exists already (runs/{run})")
    for d in ("plan", "events", "pcap"):
        os.makedirs(os.path.join(run_dir, d), exist_ok=True)
    if args.latency and not args.plan_only:
        # before the start of the plan: its first calls must not be past when the devices get it
        BASELINE.update(latencies(args.latency))
        set_latency(True)
        atexit.register(lambda: BASELINE and set_latency(False))      # also when the run stops before it starts
        print(f"latency {args.latency} ms on {len(BASELINE)} devices")
    t0 = time.time() + 10
    li = []
    for op in t.OPERATORS:
        subs = [m for _i, _imsi, m, _ip in t.subscribers(op)]
        li += rnd.sample(subs, min(args.li_targets, len(subs)))
    calls, faults, mmtel, windows = plan_calls(args, rnd, t0, li)
    per_dev = {}
    for c in calls:
        for e in c.pop("entries"):
            per_dev.setdefault(e.pop("device"), []).append(e)
    for dev, entries in per_dev.items():
        write_json(os.path.join(run_dir, "plan", f"{dev}.json"), entries)
    meta = {"run": run, "seed": seed, "created": time.time(), "t0": t0,
            "args": {k: x for k, x in vars(args).items() if k not in ("weights_used", "anomaly_weights")},
            "weights": args.weights_used, "calls": calls,
            "faults": faults, "windows": windows, "mmtel": mmtel, "li_targets": li,
            "retransmissions": retransmissions(args),
            "operators": {op: {"name": o["name"], "plmn": f"{o['mcc']}/{o['mnc']}", "domain": t.ims_domain(op)}
                          for op, o in t.OPERATORS.items()}}
    write_json(os.path.join(run_dir, "plan.json"), meta)
    end = max(c["end"] for c in calls) if calls else t0
    an = sum(1 for c in calls if c["anomaly"])
    print(f"run {run}: {len(calls)} calls ({an} with an anomaly), {len(faults)} faults, {len(windows)} windows of network anomalies, "
          f"{round((end - t0) / 60, 1)} min, seed {seed}")
    if args.plan_only:
        return
    try:
        execute(args, run, run_dir, end, faults, mmtel, li, windows)
    except KeyboardInterrupt:
        print(f"\nrun {run} interrupted: what it captured is in lab/shared/runs/{run}, not exported")
        sys.exit(130)
    finally:
        if args.stop_lab:
            print("stopping the lab (kathara lclean)")
            subprocess.run(["kathara", "lclean", "-d", os.path.join(ROOT, "lab")], cwd=ROOT)


def execute(args, run, run_dir, end, faults, mmtel, li, windows):
    """The run of a plan: control files, captures, windows of the network anomalies, end of the run, export, move
    to runs/."""
    os.makedirs(CONTROL, exist_ok=True)
    write_json(os.path.join(CONTROL, "mmtel.json"), mmtel)
    write_json(os.path.join(CONTROL, "faults.json"), faults)
    write_json(os.path.join(CONTROL, "li_targets.json"), li)
    r = sh(f"./scripts/capture.sh start {run}")
    print(r.stdout.strip() or r.stderr.strip())
    with open(os.path.join(CONTROL, "run"), "w") as f:
        f.write(run)
    # network anomalies in their windows: applied at the start, reverted at the end (the windows with the same key -
    # netem or freeze of a device, a DNS zone - counted, so that overlapping ones apply once and end with the last)
    actions = sorted([(w["start"], 0, i) for i, w in enumerate(windows)] +
                     [(w["end"], 1, i) for i, w in enumerate(windows)])
    active, pending = {}, set()
    try:
        for when, closing, i in actions:
            delay = when - time.time()
            if delay > 0:
                time.sleep(delay)
            w = windows[i]
            key = w.get("key")
            if not closing:
                pending.add(i)
                if key:
                    active[key] = active.get(key, 0) + 1
                    if active[key] > 1:
                        continue
                if w["kind"] == "net":
                    netem(w["devices"][0], w["netem"])
                for dev, script in w.get("apply", []):
                    dexec(dev, script)
            else:
                pending.discard(i)
                if key:
                    active[key] -= 1
                    if active[key] > 0:
                        continue
                if w["kind"] == "net":
                    netem(w["devices"][0], None)
                for dev, script in w.get("revert", []):
                    dexec(dev, script)
        remaining = end + 20 - time.time()
        while remaining > 0:
            print(f"  waiting for the end of the run ({int(remaining)} s)", end="\r", flush=True)
            time.sleep(min(10, remaining))
            remaining = end + 20 - time.time()
        print()
    finally:
        for i in pending:
            w = windows[i]
            if w["kind"] == "net":
                netem(w["devices"][0], None)
            for dev, script in w.get("revert", []):
                dexec(dev, script)
        write_json(os.path.join(CONTROL, "faults.json"), [])
        if BASELINE:
            set_latency(False)
            BASELINE.clear()
        # the run is over: the devices stop writing its events
        with open(os.path.join(CONTROL, "run"), "w") as f:
            f.write("")
        r = sh(f"./scripts/capture.sh stop {run}")
        print(r.stdout.strip() or r.stderr.strip())
        # the state of the lab at the end of the run: a network function down or a UE no longer registered explains
        # the unknown flows of the run
        r = sh("./scripts/status.sh")
        if r.returncode:
            print("lab at the end of the run:\n" + "\n".join(line for line in r.stdout.splitlines() if "KO" in line))
    if not args.no_export:
        subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "export.py"), run], cwd=ROOT)
    os.makedirs(RUNS, exist_ok=True)
    os.rename(run_dir, os.path.join(RUNS, run))
    print(f"run {run} in runs/{run}")


if __name__ == "__main__":
    main()
