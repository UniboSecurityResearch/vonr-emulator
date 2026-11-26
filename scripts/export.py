#!/usr/bin/env python3
"""export.py: the dataset of a run from its captures and its events.

    ./scripts/export.py <run> [--out DIR] [--retransmissions keep|drop]

Reads the captures of a run, <run>/pcap/*.pcap (scripts/capture.sh), the events of the devices
(<run>/events/*.jsonl) and the plan of the run (plan.json, written by the generator), and writes to <run>/dataset/
(or DIR); <run> is runs/<run>, or lab/shared/runs/<run> while the run is in progress:
  dataset.csv   Replaced Signalling Description,label - the columns of the SIP-Classifier code (label: 0 valid,
                1 anomalous, 2 unknown)
  dialogs.csv   one row per flow: the flow and its metadata (plan call, variant, operators of the caller and of
                the callee, roaming, scope, group and setup of the call, injected anomaly and the network function
                it hit, Call-IDs, ICIDs, times)
Labels: a flow is anomalous (1) when an anomaly of the plan concerns its call (a fault applied by a network
function or a user equipment, or the window of an anomaly of the network - netem, a suspended or restarted network
function, a link, the DNS - in which the flow crosses what it affects) and the anomaly is visible: the caller did not get the final response of its variant, or the flow is not one of
the flows of the clean calls of the same variant between the same operators. A flow is valid (0) when no anomaly
concerns it and the call ended as its variant expects; unknown (2) when a clean call did not end as expected
(something the generator did not inject happened to it), and, with --strict, when an anomaly had no visible effect
(otherwise such a flow is valid: its signalling is the one of a clean call).
Retransmissions: the messages sent again by a network function over UDP (no answer in time) are in the flows, as
captured; with drop (--retransmissions, or the "retransmissions" of the plan: that of a profile calibrated on a
corpus without them) a flow keeps only the first copy of each message. export.json in the dataset folder records the
choice.
"""
import argparse
import collections
import csv
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "py"))
RUNS = (os.path.join(ROOT, "runs"), os.path.join(ROOT, "lab", "shared", "runs"))
from imslab import catalog, flows, pcap  # noqa: E402
import topology  # noqa: E402


def events(run_dir):
    out = []
    for path in sorted(glob.glob(os.path.join(run_dir, "events", "*.jsonl"))):
        for line in open(path):
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    out.sort(key=lambda e: e.get("t", 0))
    return out


def legacy_window(w):
    """A netem window of the plans of the earlier versions of the generator."""
    op, role = w["device"].split("_", 1)
    nfid = topology.NF_IDS.get(role, role.upper())
    return {"call": w["call"], "devices": [w["device"]], "start": w["start"], "end": w["end"],
            "match": [{"src": [op, nfid]}, {"dst": [op, nfid]}]}


def exported_with(dataset_dir):
    """The retransmissions of the flows of an exported dataset (export.json; keep for the datasets before it)."""
    try:
        with open(os.path.join(dataset_dir, "export.json")) as f:
            return json.load(f).get("retransmissions", "keep")
    except (OSError, ValueError):
        return "keep"


def exposed(w, steps, call):
    """Whether a flow is hit by the window of an anomaly of the network: a message of the flow, in the window, from
    and/or to what the anomaly affects; for the DNS, a call between the two operators during the window."""
    if w.get("between"):
        return sorted([call.get("orig_op", ""), call.get("term_op", "")]) == sorted(w["between"]) and \
            steps[0][0] < w["end"] and steps[-1][0] > w["start"]
    for st in steps:
        if w["start"] <= st[0] <= w["end"]:
            for m in w.get("match", []):
                if (not m.get("src") or [st[4], st[1]] == m["src"]) and (not m.get("dst") or [st[5], st[2]] == m["dst"]):
                    return True
    return False


def row(part, g, c, cid, anomaly, anomaly_nf, applied, final):
    """The row of dialogs.csv of a flow (part: its steps) of the session g of the plan call c."""
    return {
        "flow": flows.flow_string(part),
        "call": cid,
        "variant": c.get("variant", ""),
        "orig_op": c.get("orig_op", ""),
        "term_op": c.get("term_op", ""),
        "roaming": c.get("roaming", ""),
        "scope": c.get("scope", ""),
        "group": c.get("group", ""),
        "setup": c.get("setup", ""),
        "challenged": c.get("challenged", ""),
        "intercepted": c.get("intercepted", ""),
        "anomaly": anomaly or "",
        "anomaly_nf": anomaly_nf if anomaly else "",
        "faults_applied": len(applied),
        "final": final.get(cid, ""),
        "expected": catalog.EXPECT.get(c.get("variant"), 200) if c else "",
        "operators": "+".join(sorted({x for st in part for x in (st[4], st[5]) if x})),
        "start": round(part[0][0], 6),
        "duration": round(part[-1][0] - part[0][0], 6),
        "length": len(part),
        # the time of every message of the flow from the first one, in milliseconds (the captures, at the sender)
        "times": " ".join(f"{(st[0] - part[0][0]) * 1000:.1f}" for st in part),
        "call_ids": " ".join(sorted({st[6] for st in part})),
        "icids": " ".join(sorted(g["icids"])),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("run")
    ap.add_argument("--out")
    ap.add_argument("--strict", action="store_true", help="an anomaly without a visible effect is unknown (2)")
    ap.add_argument("--no-history", action="store_true",
                    help="reference flows of the clean calls of this run only, not of the other runs")
    ap.add_argument("--retransmissions", choices=("keep", "drop"),
                    help="the messages sent again over UDP in the flows (default: the plan, otherwise keep)")
    args = ap.parse_args()
    run_dir = args.run if os.path.isdir(args.run) else next(
        (os.path.join(d, args.run) for d in RUNS if os.path.isdir(os.path.join(d, args.run))), "")
    if not os.path.isdir(run_dir):
        sys.exit(f"no run {args.run} in runs/")
    out_dir = args.out or os.path.join(run_dir, "dataset")
    os.makedirs(out_dir, exist_ok=True)

    plan, windows, meta = {}, [], {}
    plan_path = os.path.join(run_dir, "plan.json")
    if os.path.exists(plan_path):
        meta = json.load(open(plan_path))
        plan = {c["id"]: c for c in meta.get("calls", [])}
        windows = meta.get("windows", []) + [legacy_window(w) for w in meta.get("netem", [])]
    retrans = args.retransmissions or meta.get("retransmissions", "keep")

    msgs = pcap.sip_messages(sorted(glob.glob(os.path.join(run_dir, "pcap", "*.pcap"))))
    evs = events(run_dir)
    links = [(e.get("leg_a"), e.get("leg_b")) for e in evs if e.get("kind") == "callmap"]
    result = flows.build(msgs, topology.nf_map(), links, retransmissions=retrans == "keep")
    call_of = {}                      # Call-ID -> plan call id
    final = {}                        # plan call id -> final response of the caller
    for e in evs:
        if e.get("kind") == "call" and e.get("id") and e.get("call_id"):
            call_of.setdefault(e["call_id"], e["id"])
            if e.get("role") == "caller" and e.get("what") == "final":
                final.setdefault(e["id"], e.get("code"))
    faults = collections.defaultdict(list)
    for e in evs:
        if e.get("kind") == "fault":
            faults[e.get("call_id")].append(e)
            if e.get("icid"):
                faults["icid:" + e["icid"]].append(e)
    nf_ops = {}                       # device of a network function -> (operator, NF id)
    for _ip, (op, role, nfid) in topology.nf_map().items():
        if op and nfid:
            nf_ops[f"{op}_{role}"] = (op, nfid)

    rows = []
    for g in result:
        ids = {call_of[c] for c in g["all_call_ids"] if c in call_of}
        cid = sorted(ids)[0] if ids else ""
        c = plan.get(cid, {})
        applied = [f for k in list(g["call_ids"]) + ["icid:" + i for i in g["icids"]] for f in faults.get(k, [])]
        steps = g["steps"]
        anomaly, anomaly_nf = c.get("anomaly", ""), c.get("anomaly_nf", "")
        if anomaly and c.get("anomaly_nf") in nf_ops and catalog.ANOMALIES.get(anomaly, {}).get("where") == "nf" \
                and not applied:
            # the fault of the network function did not hit the call (e.g. another branch of the session)
            anomaly = ""
        if not anomaly:
            # an anomaly of the network of another call, whose window this flow crosses
            for w in windows:
                if w.get("call") != cid and exposed(w, steps, c):
                    anomaly = "exposed:" + (w.get("anomaly") or plan.get(w["call"], {}).get("anomaly", "netem"))
                    anomaly_nf = " ".join(w.get("devices", []))
                    break
        rows.append(row(steps, g, c, cid, anomaly, anomaly_nf, applied, final))

    # labels: the flows of the clean calls of the same variant between the same operators are the reference, those
    # of this run and of the other runs already exported with the same retransmissions (--no-history: only this run)
    clean = collections.defaultdict(set)
    for r in rows:
        if not r["anomaly"] and r["final"] == r["expected"]:
            clean[(r["variant"], r["orig_op"], r["term_op"])].add(r["flow"])
    if not args.no_history:
        for path in [p for d in RUNS for p in glob.glob(os.path.join(d, "*", "dataset", "dialogs.csv"))]:
            if os.path.realpath(os.path.dirname(os.path.dirname(path))) == os.path.realpath(run_dir) or \
                    exported_with(os.path.dirname(path)) != retrans:
                continue
            for r in csv.DictReader(open(path)):
                if r.get("class") == "0" and not r.get("anomaly"):
                    clean[(r["variant"], r["orig_op"], r["term_op"])].add(r["flow"])
    for r in rows:
        outcome_ok = r["final"] == r["expected"]
        key = (r["variant"], r["orig_op"], r["term_op"])
        if r["anomaly"]:
            visible = not outcome_ok or (r["flow"] not in clean[key])
            r["class"] = 1 if visible else (2 if args.strict else 0)
        else:
            r["class"] = 0 if outcome_ok else 2

    with open(os.path.join(out_dir, "dataset.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Replaced Signalling Description", "label"])
        for r in rows:
            w.writerow([r["flow"], r["class"]])
    cols = ["call", "class", "variant", "orig_op", "term_op", "roaming", "scope", "group", "setup", "challenged",
            "intercepted", "anomaly", "anomaly_nf", "faults_applied",
            "final", "expected", "operators", "start", "duration", "length", "times", "call_ids", "icids", "flow"]
    with open(os.path.join(out_dir, "dialogs.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    with open(os.path.join(out_dir, "export.json"), "w") as f:
        json.dump({"retransmissions": retrans}, f)
    n = collections.Counter(r["class"] for r in rows)
    print(f"{len(msgs)} SIP messages, {len(rows)} flows: {n[0]} valid, {n[1]} anomalous, {n[2]} unknown "
          f"(retransmissions: {retrans}) -> {os.path.relpath(out_dir, ROOT)}/dataset.csv, dialogs.csv")


if __name__ == "__main__":
    main()
