#!/usr/bin/env python3
"""generate.py: a run of the traffic generator - calls between the subscribers of the operators, the PSTN and the
circuit-switched networks, with injected anomalies - and its dataset.

    ./scripts/generate.py [--calls N] [--rate R] [--anomalies P] [--seed S] [--run NAME] [--plan-only]
                          [--only VARIANT,...] [--only-anomalies ANOMALY,...]

The plan (lab/shared/runs/<run>/plan.json) is built from the catalogue (lab/shared/py/imslab/catalog.py): every call
is a variant (basic call, busy, no answer, forwarding, hold, PSTN, CS...) between lines chosen among the operators
(also across operators), with its timing; a fraction P of the calls gets an anomaly of the catalogue (a fault of a
network function, of a user equipment or of the transport). The generator writes the plans of the user agents
(plan/<device>.json), the MMTel services (control/mmtel.json), the faults of the network functions
(control/faults.json) and the lawful interception targets (control/li_targets.json); then it starts the captures
(scripts/capture.sh), publishes the run (control/run), applies the transport anomalies (netem) in their windows,
waits for the last call, stops the captures and exports the dataset (scripts/export.py).
"""
import argparse
import json
import os
import random
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "lab", "shared", "py"))
import topology as t  # noqa: E402
from imslab import catalog  # noqa: E402

SHARED = os.path.join(ROOT, "lab", "shared")
CONTROL = os.path.join(SHARED, "control")


class Lines:
    """The lines of the lab (5G, CS and PSTN subscribers) and when they are busy."""

    def __init__(self):
        self.lines = {}            # number -> {"kind", "op", "device"}
        for op in t.OPERATORS:
            for _i, _imsi, msisdn, _ip in t.subscribers(op):
                self.lines[msisdn] = {"kind": "ims", "op": op, "device": f"{op}_ue"}
            for num in t.cs_subscribers(op):
                self.lines[num] = {"kind": "cs", "op": op, "device": f"{op}_msc"}
        for num in t.pstn_numbers():
            self.lines[num] = {"kind": "pstn", "op": None, "device": "pstn"}
        for num in t.EMERGENCY:
            self.lines[num] = {"kind": "psap", "op": None, "device": "pstn"}
        # subscribers roaming in another network: IMS lines of their home operator, UEs in the visited network
        for r in t.roamers():
            self.lines[r["msisdn"]] = {"kind": "ims", "op": r["home"], "device": f"{r['visited']}_roam",
                                       "roaming": r["visited"]}
        self.busy = {n: [] for n in self.lines}

    def free(self, number, start, end):
        return all(end <= a or start >= b for a, b in self.busy[number])

    def take(self, number, start, end):
        self.busy[number].append((start, end))

    def pick(self, rnd, kind, op, start, end, exclude=()):
        cands = [n for n, line in self.lines.items() if line["kind"] == kind and (op is None or line["op"] == op)
                 and n not in exclude and self.free(n, start, end)]
        return rnd.choice(cands) if cands else None


def rng_value(rnd, v):
    return round(rnd.uniform(*v), 2) if isinstance(v, (tuple, list)) else v


def plan_calls(args, rnd, t0):
    lines = Lines()
    ops = list(t.OPERATORS)
    vnames = [v for v in catalog.VARIANTS if (v in args.only.split(",") if args.only else catalog.VARIANTS[v]["w"])]
    # the variants named with --only count even with weight 0 (e.g. conference)
    vweights = [catalog.VARIANTS[v]["w"] or 1 for v in vnames]
    anames = [a for a in catalog.ANOMALIES if not args.only_anomalies or a in args.only_anomalies.split(",")]
    calls, faults, mmtel, net = [], [], {}, []
    when = t0
    n = 0
    attempts = 0
    while n < args.calls and attempts < args.calls * 50:
        attempts += 1
        vname = rnd.choices(vnames, vweights)[0]
        v = catalog.VARIANTS[vname]
        ring = rng_value(rnd, (1.0, 3.0))
        talk = rng_value(rnd, v.get("talk", (2.0, 6.0)))
        dur = 2.0 + ring + talk + 2.0
        if "cancel_after" in v.get("caller", {}) or v.get("callee", {}).get("answer") == "noanswer":
            dur = 14.0
        start, end = when, when + dur
        ck, tk = v["kind"]
        op_a = rnd.choice(ops)
        op_b = rnd.choice([o for o in ops if o != op_a]) if rnd.random() < v.get("xop", 0) else op_a
        caller = lines.pick(rnd, ck, None if ck == "pstn" else op_a, start - 0.5, end + 2)
        # conference: the "callee" is the participant that the focus invites (a 5G subscriber)
        callee = lines.pick(rnd, "ims" if tk == "conf" else tk, None if tk in ("pstn", "psap") else op_b,
                            start - 0.5, end + 2, exclude=(caller,))
        fwd = None
        if any(x == "fwd" for x in v.get("svc", {}).values()):
            fwd = lines.pick(rnd, "ims", rnd.choice(ops), start - 0.5, end + 6, exclude=(caller, callee))
            if not fwd:
                callee = None
        if not caller or not callee:
            when += 0.5
            continue
        for num in (caller, callee) + ((fwd,) if fwd else ()):
            lines.take(num, start - 0.5, end + (6 if num == fwd else 2))
        n += 1
        cid = f"c{n:05d}"
        cl, tl = lines.lines[caller], lines.lines[callee]
        call = {"id": cid, "t": round(start, 3), "end": round(end, 3), "variant": vname, "caller": caller,
                "callee": callee, "caller_kind": ck, "callee_kind": tk, "orig_op": cl["op"] or "pstn",
                "term_op": tl["op"] or tk, "anomaly": "", "anomaly_nf": "", "forward_to": fwd,
                "roaming": " ".join(f"{who}@{line['roaming']}" for who, line in (("caller", cl), ("callee", tl))
                                    if line.get("roaming"))}
        hangup = v.get("hangup", "caller")
        ce = {"id": cid, "t": call["t"], "role": "caller", "line": caller, "target": callee, "variant": vname,
              "talk": talk, "hangup": hangup, "device": cl["device"]}
        if tk == "conf":
            ce["target"], ce["invite"] = "conference", callee
        for k, val in v.get("caller", {}).items():
            ce[k] = list(val) if k == "hold" else rng_value(rnd, val)
        te = {"id": cid, "t": call["t"], "role": "callee", "line": callee, "from": caller if not ce.get(
            "anonymous") and tk != "conf" else "", "answer": "accept", "ring": ring, "talk": talk, "hangup": hangup,
              "device": tl["device"]}
        te.update(v.get("callee", {}))
        entries = [ce, te]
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
        if rnd.random() < args.anomalies:
            aname = pick_anomaly(rnd, anames, vname, call, ck, tk)
            if aname:
                a = catalog.ANOMALIES[aname]
                call["anomaly"] = aname
                if a["where"] == "nf":
                    op = pick_op(rnd, a["role"], call, ck, tk)
                    dev = f"{op}_{a['role']}"
                    call["anomaly_nf"] = dev
                    f = dict(a["fault"], id=f"f-{cid}", device=dev, start=start - 0.5, end=end + 5,
                             caller=caller if not ce.get("anonymous") else "", callee=callee)
                    if a["role"] == "mtas":
                        f["sescase"] = rnd.choice(["orig", "term"]) if vname not in catalog.ORIG_ONLY else "orig"
                        if f["sescase"] == "term" and op != call["term_op"]:
                            f["sescase"] = "orig"
                    faults.append(f)
                elif a["where"] == "ue":
                    target = ce if a["side"] == "caller" else te
                    target["ua_fault"] = a["ua_fault"]
                    call["anomaly_nf"] = target["device"]
                else:
                    op = pick_op(rnd, a["role"], call, ck, tk)
                    dev = f"{op}_{a['role']}"
                    call["anomaly_nf"] = dev
                    net.append({"call": cid, "device": dev, "netem": a["netem"], "start": start + 0.2,
                                "end": start + min(dur, 6.0)})
        call["entries"] = entries
        calls.append(call)
        when += rnd.expovariate(args.rate / 60.0)
    return calls, faults, mmtel, net


def pick_anomaly(rnd, anames, vname, call, ck, tk):
    ok = []
    for a in anames:
        spec = catalog.ANOMALIES[a]
        if spec.get("variants") and vname not in spec["variants"]:
            continue
        if spec.get("xop_only") and call["orig_op"] == call["term_op"]:
            continue
        role = spec.get("role")
        if role in ("mtas", "asli", "pcscf", "scscf", "icscf") and ck != "ims" and tk != "ims":
            continue
        if role == "gtw" and "pstn" not in (ck, tk):
            continue
        if role == "msc" and "cs" not in (ck, tk):
            continue
        if spec["where"] == "ue" and ((spec["side"] == "caller" and ck != "ims") or
                                      (spec["side"] == "callee" and tk != "ims")):
            continue
        if spec["where"] == "ue" and vname in catalog.ORIG_ONLY | {"busy", "decline", "unavailable", "cfb",
                                                                    "acr-rejected", "baic", "cancel-ringing"}:
            continue
        ok.append(a)
    if not ok:
        return None
    return rnd.choices(ok, [catalog.ANOMALIES[a]["w"] for a in ok])[0]


def pick_op(rnd, role, call, ck, tk):
    """Operator whose network function the anomaly hits: one crossed by the call."""
    cands = []
    if ck in ("ims", "cs") and call["orig_op"] != "pstn":
        cands.append(call["orig_op"])
    if tk in ("ims", "cs") and call["term_op"] != "pstn" and call["variant"] not in catalog.ORIG_ONLY:
        cands.append(call["term_op"])
    if role == "gtw":
        cands = [o for o, k in ((call["orig_op"], ck), (call["term_op"], tk)) if k in ("ims", "cs")
                 and o != "pstn"]
    if role == "msc":
        cands = [o for o, k in ((call["orig_op"], ck), (call["term_op"], tk)) if k == "cs"]
    return rnd.choice(cands or list(t.OPERATORS))


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, path)


def sh(cmd):
    return subprocess.run(cmd, shell=True, cwd=ROOT, capture_output=True, text=True)


def netem(device, args):
    """netem on every interface of a device (args None: removed)."""
    if args:
        script = f"for d in $(ls /sys/class/net | grep ^eth); do tc qdisc replace dev $d root netem {args}; done"
    else:
        script = "for d in $(ls /sys/class/net | grep ^eth); do tc qdisc del dev $d root 2>/dev/null; done"
    return sh(f"source scripts/lib.sh && ksh {device} '{script}'")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--calls", type=int, default=100)
    ap.add_argument("--rate", type=float, default=20.0, help="calls per minute (Poisson arrivals)")
    ap.add_argument("--anomalies", type=float, default=0.3, help="fraction of calls with an anomaly")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--run", default=None)
    ap.add_argument("--li-targets", type=int, default=1, help="lawful interception targets per operator")
    ap.add_argument("--only", help="only these variants (comma-separated names of the catalogue)")
    ap.add_argument("--only-anomalies", help="only these anomalies (comma-separated names of the catalogue)")
    ap.add_argument("--plan-only", action="store_true", help="write the plan and stop")
    ap.add_argument("--no-export", action="store_true")
    args = ap.parse_args()
    seed = args.seed if args.seed is not None else random.randrange(1 << 30)
    rnd = random.Random(seed)
    run = args.run or time.strftime("run-%Y%m%d-%H%M%S")
    run_dir = os.path.join(SHARED, "runs", run)
    for d in ("plan", "events", "pcap"):
        os.makedirs(os.path.join(run_dir, d), exist_ok=True)
    t0 = time.time() + 10
    calls, faults, mmtel, net = plan_calls(args, rnd, t0)
    li = []
    for op in t.OPERATORS:
        subs = [m for _i, _imsi, m, _ip in t.subscribers(op)]
        li += rnd.sample(subs, min(args.li_targets, len(subs)))
    per_dev = {}
    for c in calls:
        for e in c.pop("entries"):
            per_dev.setdefault(e.pop("device"), []).append(e)
    for dev, entries in per_dev.items():
        write_json(os.path.join(run_dir, "plan", f"{dev}.json"), entries)
    meta = {"run": run, "seed": seed, "created": time.time(), "t0": t0, "args": vars(args), "calls": calls,
            "faults": faults, "netem": net, "mmtel": mmtel, "li_targets": li,
            "operators": {op: {"name": o["name"], "plmn": f"{o['mcc']}/{o['mnc']}", "domain": t.ims_domain(op)}
                          for op, o in t.OPERATORS.items()}}
    write_json(os.path.join(run_dir, "plan.json"), meta)
    end = max(c["end"] for c in calls) if calls else t0
    an = sum(1 for c in calls if c["anomaly"])
    print(f"run {run}: {len(calls)} calls ({an} with an anomaly), {len(faults)} faults, {len(net)} netem windows, "
          f"{round((end - t0) / 60, 1)} min, seed {seed}")
    if args.plan_only:
        return
    os.makedirs(CONTROL, exist_ok=True)
    write_json(os.path.join(CONTROL, "mmtel.json"), mmtel)
    write_json(os.path.join(CONTROL, "faults.json"), faults)
    write_json(os.path.join(CONTROL, "li_targets.json"), li)
    r = sh(f"./scripts/capture.sh start {run}")
    print(r.stdout.strip() or r.stderr.strip())
    with open(os.path.join(CONTROL, "run"), "w") as f:
        f.write(run)
    # transport anomalies in their windows
    actions = sorted([(w["start"], w["device"], w["netem"]) for w in net] + [(w["end"], w["device"], None)
                                                                             for w in net], key=lambda x: x[0])
    active = {}
    try:
        for when, dev, arg in actions:
            delay = when - time.time()
            if delay > 0:
                time.sleep(delay)
            if arg:
                active[dev] = active.get(dev, 0) + 1
                netem(dev, arg)
            else:
                active[dev] -= 1
                if active[dev] == 0:
                    netem(dev, None)
        remaining = end + 20 - time.time()
        while remaining > 0:
            print(f"  waiting for the end of the run ({int(remaining)} s)", end="\r", flush=True)
            time.sleep(min(10, remaining))
            remaining = end + 20 - time.time()
        print()
    finally:
        for dev in active:
            netem(dev, None)
        write_json(os.path.join(CONTROL, "faults.json"), [])
        r = sh(f"./scripts/capture.sh stop {run}")
        print(r.stdout.strip() or r.stderr.strip())
    if not args.no_export:
        subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "export.py"), run], cwd=ROOT)


if __name__ == "__main__":
    main()
