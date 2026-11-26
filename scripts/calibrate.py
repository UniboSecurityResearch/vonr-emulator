#!/usr/bin/env python3
"""calibrate.py: a profile of the generator calibrated on a reference corpus of signalling flows (e.g. the dataset of
the SIP-Classifier paper), from aggregate statistics only; and the comparison of a run with the corpus of a profile.

    ./scripts/calibrate.py --dataset PATH [--name calibrated-sip-classifier] [--runs RUN,...] [--anomaly-runs RUN,...]
                           [--reg 0.05] [--anomalous-share 0.25]
    ./scripts/calibrate.py --compare RUN [--profile calibrated-sip-classifier]

PATH is a CSV of flows and labels (0 valid, 1 anomalous, 2 unknown): the columns "Signaling Flow" and "Class" of
the published dataset, or "Replaced Signalling Description" and "label" of the SIP-Classifier code; kept outside the
repository. The script computes the share of the flows with each feature (imslab.features: network functions, first
network function, messages, response codes to INVITE) among the valid and among the anomalous flows of the corpus.
From the flows exported by the runs of the lab (runs/*/dataset/dialogs.csv, or
the runs given) it measures the same features for the cells of the calls (variant, scope, group,
setup) and for the anomalies, and finds the weights whose mixture is closest to the corpus:

  - valid flows: the weights of the variants, scopes, groups and setups (each non-negative, summing to one) that
    minimise the squared distance of the features, plus reg times the distance from the weights of the uncalibrated
    profile (the catalogue), fitted in turn; a cell with too few flows is estimated from its variant and the main
    effects of its scope, group and setup;
  - anomalous flows: the weights of the anomalies and the scopes, groups and setups of the calls with an anomaly,
    fitted in turn in the same way: the features of an anomaly are measured on its flows weighted by the fitted mix
    of the variants (pulled towards their plain mean when the weights rest on a few flows), plus the main effects of
    the scope, group and setup of the call. The anomalies are fitted as shares of the anomalous flows, as a run
    produces them, and turned into weights of the calls with the anomalous flows that each gives per call (more than
    one when the legs are split, fewer when it often has no visible effect);
  - the shares of the calls whose INVITE the S-CSCF authenticates (407) and of the calls with a lawful interception
    target: taken from the corpus as they are; the calls with a target are left out of the signatures (the
    SIP-Classifier corpus has none: the ASLI always answers 500);
  - the retransmissions (the messages sent again over UDP): dropped from the flows of the profile when the corpus
    has (almost) none, kept otherwise; the runs of the signatures must then be exported the same way
    (scripts/export.py --retransmissions drop);
  - the share of the calls with an anomaly: the one that gives the share of anomalous flows asked (--anomalous-share),
    given how many anomalous flows an anomaly gives per call and how often it has no visible effect. The balance of
    the classes of the corpus is not calibrated: a corpus curated for validation (as the SIP-Classifier one) has as
    many anomalous flows as its curators collected, not the prevalence of the anomalies in a network; the profile
    records it for information only.

The profile, profiles/<name>.json, holds the weights, the share of anomalous calls, the features of the corpus and of
the fitted mixture, and the share of the corpus flows that cross network functions the lab does not have; it never
holds flows of the corpus.

Before a calibration, measure every cell and anomaly: ./scripts/generate.py --uniform --anomalies 0 and
./scripts/generate.py --uniform --anomalies 1, about a thousand calls each. The flows of an anomaly depend on the
call it hits, and a calibrated mix of the variants is far from the uniform one: the importance weights then rest on a
few flows of each anomaly, and a fit on them chooses the anomalies whose few flows happen to look like the corpus
(the flows of a calibrated run are then much farther from the corpus than the fit says). So measure the anomalies
again on the calls of the profile (./scripts/generate.py --profile NAME --uniform-anomalies --anomalies 1) and
calibrate again with those flows for the anomalies (--anomaly-runs), the same --runs for the valid flows: the mix of
the variants is then the one of the measurement, and the signatures of the anomalies rest on all their flows.
"""
import argparse
import collections
import csv
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS = os.path.join(ROOT, "runs")
sys.path.insert(0, os.path.join(ROOT, "py"))
from imslab import catalog, features  # noqa: E402

MIN_SAMPLES = 3        # flows of a cell or of an anomaly for its own signature
SHRINK = 5             # effective flows at which the signature of an anomaly weighs as much as its plain mean
REPEATED_MAX = 0.01    # share of the corpus flows with a message repeated at most, to drop the retransmissions
MIN_EFFECT = 8         # flows of a subset for a main effect (a scope, group or setup on a variant or an anomaly)
DIMS = ("scopes", "groups", "setups")
FIELD = {"scopes": "scope", "groups": "group", "setups": "setup"}
# variants of the earlier catalogues that are now a setup of the basic call
LEGACY = {"basic-no-precond": ("basic", "no-precondition"), "basic-no-100rel": ("basic", "no-100rel")}


def project_simplex(v):
    """Euclidean projection of v onto {w >= 0, sum w = 1}."""
    u = sorted(v, reverse=True)
    css, theta = 0.0, 0.0
    for i, x in enumerate(u, 1):
        css += x
        t = (css - 1) / i
        if x - t > 0:
            theta = t
    return [max(x - theta, 0.0) for x in v]


def fit(cols, target, prior, reg, iters=3000, init=None):
    """Weights on the simplex minimising |F w - target|^2 + reg |w - prior|^2 (F: one column per candidate),
    by accelerated projected gradient."""
    k = len(cols)
    gram = [[sum(a * b for a, b in zip(cols[i], cols[j])) for j in range(k)] for i in range(k)]
    lin = [sum(a * b for a, b in zip(cols[i], target)) for i in range(k)]
    # step 1/L, L = 2 (largest eigenvalue of F^T F + reg) <= 2 (trace + reg)
    step = 1.0 / max(2 * (sum(gram[i][i] for i in range(k)) + reg), 1e-12)
    w = project_simplex(list(init or prior))
    y, tk = list(w), 1.0
    for _ in range(iters):
        grad = [2 * (sum(gram[i][j] * y[j] for j in range(k)) - lin[i]) + 2 * reg * (y[i] - prior[i])
                for i in range(k)]
        nw = project_simplex([y[i] - step * grad[i] for i in range(k)])
        nt = (1 + (1 + 4 * tk * tk) ** 0.5) / 2
        y = [nw[i] + (tk - 1) / nt * (nw[i] - w[i]) for i in range(k)]
        w, tk = nw, nt
    return w


def fit_factors(weights, priors, target, mixture, reg, rounds=10):
    """Alternating fit of the factors of weights ({factor: {name: weight}}) for a mixture linear in each factor:
    mixture(weights, fixed=(factor, name)) is the column of that name (the factor at that name only)."""
    w = {f: dict(x) for f, x in weights.items()}
    for _ in range(rounds):
        for f in w:
            names = list(w[f])
            cols = [mixture(w, fixed=(f, x)) for x in names]
            got = fit(cols, target, [priors[f][x] for x in names], reg, init=[w[f][x] for x in names])
            w[f] = dict(zip(names, got))
    return w


def normalized(d):
    tot = sum(d.values())
    return {x: (v / tot if tot else 1 / len(d)) for x, v in d.items()}


def vec(feat, ks):
    return [feat[k] for k in ks]


def mean_vec(flows, ks):
    return vec(features.mean_features(flows)[0], ks)


def add(a, b, scale=1.0):
    return [x + scale * y for x, y in zip(a, b)]


FLOW_COLUMNS = ("Replaced Signalling Description", "Signaling Flow")
LABEL_COLUMNS = ("label", "Class")


def column(row, names):
    return next((row[n] for n in names if n in row), None)


def corpus_features(path):
    valid, anomalous = [], []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            label, flow = column(r, LABEL_COLUMNS), column(r, FLOW_COLUMNS)
            (valid if label == "0" else anomalous if label == "1" else []).append(flow)
    other = sum(1 for fl in valid + anomalous if any(n in fl.replace(":", ",").split(",") for n in features.OTHER_NFS))
    return valid, anomalous, other


def exported_with(name):
    """The retransmissions of the flows of an exported run (dataset/export.json; keep for the runs before it)."""
    try:
        with open(os.path.join(RUNS, name, "dataset", "export.json")) as f:
            return json.load(f).get("retransmissions", "keep")
    except (OSError, ValueError):
        return "keep"


def load_runs(names, retrans="keep"):
    """The rows of the dialogs of the runs planned with scopes and groups, each with the variant weights of its run
    (_pv), and the anomalies planned in them; without the calls with a lawful interception target (the generator
    draws them with the share of the corpus, see calibrate). The runs must be exported with the retransmissions of
    the profile (retrans)."""
    rows, planned, used, other = [], collections.Counter(), [], []
    for name in names:
        plan_p = os.path.join(RUNS, name, "plan.json")
        dial_p = os.path.join(RUNS, name, "dataset", "dialogs.csv")
        if not (os.path.exists(plan_p) and os.path.exists(dial_p)):
            continue
        plan = json.load(open(plan_p))
        if "weights" not in plan:
            continue
        if exported_with(name) != retrans:
            other.append(name)
            continue
        vw = collections.Counter()
        for v, x in plan["weights"]["variants"].items():
            vw[LEGACY.get(v, (v,))[0]] += x
        pv = normalized(dict(vw))
        used.append(name)
        targets = set(plan.get("li_targets", ()))
        li = {c["id"] for c in plan["calls"] if targets & {c["caller"], c["callee"], c.get("forward_to")}}
        planned.update(c["anomaly"] for c in plan["calls"] if c.get("anomaly") and c["id"] not in li)
        for r in csv.DictReader(open(dial_p)):
            if r["call"] in li:
                continue
            r["_run"] = name
            if not r.get("setup"):
                r["variant"], r["setup"] = LEGACY.get(r["variant"], (r["variant"], "precondition"))
            if r["variant"] in catalog.VARIANTS:
                r["_pv"] = pv
                rows.append(r)
    if other:
        sys.exit(f"runs exported with the retransmissions {'kept' if retrans == 'drop' else 'dropped'}, the corpus "
                 f"needs them {retrans}: " + "; ".join(f"./vonr export {n} --retransmissions {retrans}" for n in other))
    return rows, planned, used


class CellSignatures:
    """Features of the valid flows of a cell (variant, scope, group, setup): its own flows, or (fewer than
    MIN_SAMPLES) those of the variant plus the main effects of the scope, group and setup on the variant."""

    def __init__(self, rows, ks):
        self.ks = ks
        by = collections.defaultdict(list)
        for r in rows:
            v = r["variant"]
            by[(v, r["scope"], r["group"], r["setup"])].append(r["flow"])
            by[(v,)].append(r["flow"])
            for d in DIMS:
                by[(v, d, r[FIELD[d]])].append(r["flow"])
        self.count = {k: len(f) for k, f in by.items()}
        # keys: (variant,), (variant, dimension, value) for the main effects, (variant, scope, group, setup)
        self.mean = {k: mean_vec(f, ks) for k, f in by.items()
                     if len(f) >= (MIN_EFFECT if len(k) == 3 else MIN_SAMPLES)}
        self.cache, self.estimated = {}, set()

    def has(self, v):
        return (v,) in self.mean

    def get(self, v, scope, group, setup):
        key = (v, scope, group, setup)
        if key not in self.cache:
            if key in self.mean:
                self.cache[key] = self.mean[key]
            else:
                self.estimated.add(key)
                base = self.mean[(v,)]
                out = list(base)
                for d, x in zip(DIMS, (scope, group, setup)):
                    if (v, d, x) in self.mean:
                        out = add(out, add(self.mean[(v, d, x)], base, -1))
                self.cache[key] = [min(1.0, max(0.0, x)) for x in out]
        return self.cache[key]


def valid_mixture(sig):
    def mixture(w, fixed=None):
        f_, name = fixed or (None, None)
        sel = {f: ({name: 1.0} if f == f_ else w[f]) for f in w}
        out = [0.0] * len(sig.ks)
        for v, pv in sel["variants"].items():
            for s, ps in sel["scopes"].items():
                for g, pg in sel["groups"].items():
                    for u, pu in sel["setups"].items():
                        m = pv * ps * pg * pu
                        if m:
                            out = add(out, sig.get(v, *catalog.realize(v, s, g, u)), m)
        return out
    return mixture


class AnomalySignatures:
    """Features of the anomalous flows of each anomaly, weighted by the fitted mix of the variants with respect to the
    variants of their runs (importance weights, with a floor so that every anomaly keeps its flows), and the main
    effects of the scope, group and setup of the call on them. In a calibrated run the calls of an anomaly are those
    of the variants, scopes, groups and setups it can hit (catalog.compatible, as the generator draws them).

    With a mix of variants far from the one of the measurements, the importance weights of an anomaly rest on a few
    flows (its effective flows, (sum w)^2 / sum w^2): its signature is then pulled towards the plain mean of its
    flows, with the weight shrink / (effective flows + shrink), so that the fit does not follow the noise of one or two
    flows.

    The mixture is the one of the anomalous flows: its weights (the factor "anomalies") are shares of the anomalous
    flows, not of the calls; calls_weights() turns them into the weights of the calls, given the anomalous flows that
    an anomaly gives per call (more than one when the legs are split, fewer when it has no visible effect)."""

    def __init__(self, rows, wv, ks, shrink=SHRINK):
        self.ks, self.wv, self.cache = ks, wv, {}
        by = collections.defaultdict(list)
        for r in rows:
            by[r["anomaly"]].append(r)
        weight = {id(r): wv.get(r["variant"], 0) / r["_pv"][r["variant"]] for r in rows if r["_pv"].get(r["variant"])}
        floor = 0.02 * sum(weight.values()) / max(1, len(weight))
        self.base, self.delta, self.count, self.effective_flows = {}, {}, {}, {}
        for a, rs in by.items():
            self.count[a] = len(rs)
            if len(rs) < MIN_SAMPLES:
                continue
            acc, tot, sq = [0.0] * len(ks), 0.0, 0.0
            for r in rs:
                x = weight.get(id(r), 0) + floor
                acc = add(acc, vec(features.flow_features(r["flow"]), ks), x)
                tot += x
                sq += x * x
            plain = mean_vec([r["flow"] for r in rs], ks)
            ess = tot * tot / sq if sq else 0.0
            lam = ess / (ess + shrink) if ess + shrink else 1.0
            self.effective_flows[a] = ess
            self.base[a] = [lam * x / tot + (1 - lam) * y for x, y in zip(acc, plain)]
            for d in DIMS:
                for val in catalog.DIMENSIONS[d]:
                    sub = [r["flow"] for r in rs if r[FIELD[d]] == val]
                    self.delta[(a, d, val)] = (add(mean_vec(sub, ks), plain, -1) if len(sub) >= MIN_EFFECT
                                               else [0.0] * len(ks))

    def effective(self, a, sel):
        """Distribution of the scope, group and setup of the calls of anomaly a, for the dimensions drawn (sel)."""
        key = (a,) + tuple(tuple(sorted(sel[d].items())) for d in DIMS)
        if key not in self.cache:
            acc, tot = {d: collections.Counter() for d in DIMS}, 0.0
            for v, pv in self.wv.items():
                if not pv or not catalog.compatible(a, v):
                    continue
                for s, ps in sel["scopes"].items():
                    for g, pg in sel["groups"].items():
                        for u, pu in sel["setups"].items():
                            cell = catalog.realize(v, s, g, u)
                            m = pv * ps * pg * pu
                            if m and catalog.compatible(a, v, cell[0], cell[2]):
                                for d, x in zip(DIMS, cell):
                                    acc[d][x] += m
                                tot += m
            self.cache[key] = {d: {x: p / tot for x, p in acc[d].items()} for d in DIMS} if tot else None
        return self.cache[key]

    def mixture(self, w, fixed=None):
        f_, name = fixed or (None, None)
        sel = {f: ({name: 1.0} if f == f_ else w[f]) for f in w}
        out = [0.0] * len(self.ks)
        for a, pa in sel["anomalies"].items():
            eff = self.effective(a, sel) if pa else None
            if not eff:
                continue
            col = list(self.base[a])
            for d in DIMS:
                for val, p in eff[d].items():
                    col = add(col, self.delta[(a, d, val)], p)
            out = add(out, [min(1.0, max(0.0, x)) for x in col], pa)
        return out


def flows_per_call(anom, planned):
    """Anomalous flows that an anomaly gives per planned call, in the measurement runs."""
    flows_of = collections.Counter(r["anomaly"] for r in anom)
    return {a: flows_of[a] / planned[a] for a in flows_of if planned[a]}


def calls_weights(q, per_call):
    """Weights of the calls with each anomaly that give the shares q of the anomalous flows."""
    return normalized({a: x / per_call[a] for a, x in q.items() if per_call.get(a)})


def flows_weights(p, per_call):
    """Shares of the anomalous flows given by the weights p of the calls with each anomaly."""
    return normalized({a: x * per_call.get(a, 0) for a, x in p.items()})


def fit_anomalous(anom, planned, w, t_anom, reg, shrink=SHRINK):
    """The anomalies and the scopes, groups and setups of the calls with an anomaly that best give the features of
    the anomalous flows of the corpus, given the fitted mix of the variants w: (weights of the calls, the factors as
    fitted with the shares of the anomalous flows, the signatures)."""
    asig = AnomalySignatures(anom, w["variants"], features.keys(), shrink)
    per_call = flows_per_call(anom, planned)
    # the anomalies that some variant of the fitted mix allows
    anames = [a for a in catalog.ANOMALIES if a in asig.base and per_call.get(a)
              and any(catalog.compatible(a, v) for v, x in w["variants"].items() if x > 1e-4)]
    prior = flows_weights({a: catalog.ANOMALIES[a]["w"] for a in anames}, per_call)
    apriors = {"anomalies": prior}
    apriors.update({d: w[d] for d in DIMS})
    wq = fit_factors(apriors, apriors, t_anom, asig.mixture, reg)
    wa = dict(wq, anomalies=calls_weights(wq["anomalies"], per_call))
    return wa, wq, asig


def pct(d):
    return {x: round(p * 100, 3) for x, p in d.items()}


def distance(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


def table(ks, cols, heads):
    print(f"{'feature':12}" + "".join(f"{h:>10}" for h in heads))
    for i, k in enumerate(ks):
        if any(c[i] for c in cols):
            print(f"{k:12}" + "".join(f"{c[i]:10.3f}" for c in cols))


def calibrate(args):
    ks = features.keys()
    valid, anomalous, other = corpus_features(args.dataset)
    t_valid, t_anom = mean_vec(valid, ks), mean_vec(anomalous, ks)
    corpus_share = len(anomalous) / max(1, len(valid) + len(anomalous))
    share = args.anomalous_share
    # the retransmissions: a corpus whose flows (almost) never repeat a message right after itself was captured or
    # prepared without them (SIP over TCP, or a probe that removes them): the profile drops them too
    repeated = sum(any(x == y for x, y in zip(st, st[1:])) for st in (fl.split(":") for fl in valid + anomalous))
    repeated = round(repeated / max(1, len(valid) + len(anomalous)), 4)
    retrans = "drop" if repeated <= REPEATED_MAX else "keep"

    names = args.runs.split(",") if args.runs else sorted(os.listdir(RUNS))
    rows, planned, used = load_runs(names, retrans)
    arows, aused = rows, used
    if args.anomaly_runs:
        arows, planned, aused = load_runs(args.anomaly_runs.split(","), retrans)
    clean = [r for r in rows if r["class"] == "0" and not r["anomaly"]]
    anom = [r for r in arows if r["class"] == "1" and r["anomaly"] in catalog.ANOMALIES]
    sig = CellSignatures(clean, ks)
    vnames = [v for v in catalog.VARIANTS if sig.has(v)]
    if not vnames or not anom:
        sys.exit("no signatures: run ./scripts/generate.py --uniform --anomalies 0 and --anomalies 1 first")

    # valid flows: variants, scopes, groups, setups
    priors = {"variants": normalized({v: catalog.VARIANTS[v]["w"] for v in vnames})}
    priors.update({d: normalized(dict(catalog.DIMENSIONS[d])) for d in DIMS})
    w = fit_factors(priors, priors, t_valid, valid_mixture(sig), args.reg)
    mix_v = valid_mixture(sig)(w)

    # anomalous flows: anomalies, and scopes, groups, setups of the calls with an anomaly (prior: those of the valid)
    wa, wq, asig = fit_anomalous(anom, planned, w, t_anom, args.reg)
    mix_a = asig.mixture(wq)
    # share of the calls with an anomaly: an anomaly gives m anomalous flows per call (more than one when the legs
    # are split) and leaves i valid flows (when it has no visible effect); a clean call gives one valid flow
    flows_of = collections.Counter(r["anomaly"] for r in anom)
    calls_of = collections.Counter(a for a, _run, _call in {(r["anomaly"], r["_run"], r["call"]) for r in anom})
    ua = {a: p for a, p in wa["anomalies"].items() if planned[a]}
    m = sum(p * flows_of[a] / planned[a] for a, p in ua.items())
    i = sum(p * max(0.0, 1 - calls_of[a] / planned[a]) for a, p in ua.items())
    den = m - share * (m + i) + share
    fraction = min(1.0, max(0.0, share / den)) if den > 0 else share

    # the share of the calls from a P-CSCF whose INVITE the S-CSCF authenticates (407 then the INVITE again): taken
    # from the corpus as it is, the generator draws it for the calls of a 5G caller in its home network
    def challenged(flows):
        orig = [fl for fl in flows if fl.startswith("PCSCF,SCSCF,I:")]
        return round(sum("SCSCF,PCSCF,I-407" in fl.split(":")[:4] for fl in orig) / len(orig), 4) if orig else None

    # the share of the flows through the ASLI in which it stays in the session (a lawful interception target among
    # the parties: the ASLI sends the INVITE on instead of answering 500), taken from the corpus as it is like the
    # 407; the signatures are of the calls without a target (load_runs)
    def intercepted(flows):
        asli = [features.steps(fl) for fl in flows if "ASLI" in fl]
        return round(sum(any(a == "ASLI" and m == "I" for a, _b, m in st) for st in asli) / len(asli), 4) \
            if asli else None

    profile = {
        "name": args.name,
        "description": f"weights calibrated on the aggregate features of {os.path.basename(args.dataset)} "
                       f"({len(valid)} valid and {len(anomalous)} anomalous flows)",
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "variants": pct(w["variants"]), "anomalies": pct(wa["anomalies"]),
        **{d: pct(w[d]) for d in DIMS},
        "anomalous": dict({d: pct(wa[d]) for d in DIMS}, challenged=challenged(anomalous),
                          intercepted=intercepted(anomalous)),
        "challenged": challenged(valid), "intercepted": intercepted(valid),
        "anomaly_fraction": round(fraction, 4), "anomalous_share": share, "retransmissions": retrans,
        "corpus": {"valid": len(valid), "anomalous": len(anomalous), "anomalous_share": round(corpus_share, 4),
                   "with_network_functions_not_in_the_lab": other, "with_a_message_repeated": repeated},
        "features": {k: {"corpus_valid": round(t_valid[i], 4), "lab_valid": round(mix_v[i], 4),
                         "corpus_anomalous": round(t_anom[i], 4), "lab_anomalous": round(mix_a[i], 4)}
                     for i, k in enumerate(ks)},
        "error": {"valid": round(distance(mix_v, t_valid), 4), "anomalous": round(distance(mix_a, t_anom), 4)},
        "signatures": {"runs": used, "anomaly_runs": aused, "valid_flows": len(clean), "anomalous_flows": len(anom),
                       "estimated_cells": len(sig.estimated),
                       "variants": {v: sig.count.get((v,), 0) for v in catalog.VARIANTS},
                       "anomalies": {a: asig.count.get(a, 0) for a in catalog.ANOMALIES},
                       "anomalies_effective_flows": {a: round(x, 1) for a, x in asig.effective_flows.items()},
                       "shrink": SHRINK,
                       "missing_variants": [v for v in catalog.VARIANTS if not sig.has(v)],
                       "missing_anomalies": [a for a in catalog.ANOMALIES if a not in asig.base]},
    }
    os.makedirs(os.path.join(ROOT, "profiles"), exist_ok=True)
    path = os.path.join(ROOT, "profiles", f"{args.name}.json")
    with open(path, "w") as f:
        json.dump(profile, f, indent=1)
    print(f"corpus: {len(valid)} valid, {len(anomalous)} anomalous flows ({other} cross network functions not in "
          f"the lab); signatures: {len(clean)} valid flows of {', '.join(used)}, {len(anom)} anomalous flows of "
          f"{', '.join(aused)}")
    table(ks, [t_valid, mix_v, t_anom, mix_a], ["corpus 0", "lab 0", "corpus 1", "lab 1"])
    print(f"distance: valid {profile['error']['valid']}, anomalous {profile['error']['anomalous']}")
    for d in DIMS:
        print(f"{d}: valid {profile[d]}, anomalous {profile['anomalous'][d]}")
    print(f"calls of a 5G caller authenticated by the S-CSCF (407): valid {profile['challenged']}, anomalous "
          f"{profile['anomalous']['challenged']}")
    print(f"calls with a lawful interception target (the ASLI in the session): valid {profile['intercepted']}, "
          f"anomalous {profile['anomalous']['intercepted']}")
    print(f"retransmissions: {retrans} (corpus flows with a message repeated right after itself: {repeated})")
    print(f"calls with an anomaly: {profile['anomaly_fraction']} (anomalous flows: {share}; in the corpus "
          f"{corpus_share:.3f}, not calibrated)")
    missing = profile["signatures"]["missing_variants"] + profile["signatures"]["missing_anomalies"]
    if missing:
        print(f"without signature (fewer than {MIN_SAMPLES} flows): {missing}")
    print(f"-> {os.path.relpath(path, ROOT)}")


def compare(args):
    """The features of the flows of a run next to those of the corpus of a profile."""
    prof = json.load(open(args.profile if os.path.exists(args.profile)
                          else os.path.join(ROOT, "profiles", f"{args.profile}.json")))
    rows = list(csv.DictReader(open(os.path.join(RUNS, args.compare, "dataset", "dialogs.csv"))))
    if exported_with(args.compare) != prof.get("retransmissions", "keep"):
        print(f"note: {args.compare} is exported with the retransmissions {exported_with(args.compare)}, the profile "
              f"{prof.get('retransmissions', 'keep')} (./vonr export {args.compare} --retransmissions "
              f"{prof.get('retransmissions', 'keep')})")
    ks = [k for k in features.keys() if k in prof["features"]]
    run_v = mean_vec([r["flow"] for r in rows if r["class"] == "0"], ks)
    run_a = mean_vec([r["flow"] for r in rows if r["class"] == "1"], ks)
    c_v = [prof["features"][k]["corpus_valid"] for k in ks]
    c_a = [prof["features"][k]["corpus_anomalous"] for k in ks]
    labelled = sum(1 for r in rows if r["class"] in ("0", "1"))
    share = sum(1 for r in rows if r["class"] == "1") / max(1, labelled)
    table(ks, [c_v, run_v, c_a, run_a], ["corpus 0", "run 0", "corpus 1", "run 1"])
    print(f"distance from the corpus of {prof['name']}: valid {distance(run_v, c_v):.4f}, anomalous "
          f"{distance(run_a, c_a):.4f}; anomalous flows {share:.3f} (profile {prof.get('anomalous_share', '-')}, "
          f"corpus {prof['corpus'].get('anomalous_share', 0):.3f})")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dataset", help="CSV of the reference corpus (flows and labels)")
    ap.add_argument("--name", default="calibrated-sip-classifier")
    ap.add_argument("--runs", help="runs whose flows give the signatures (default: every exported run)")
    ap.add_argument("--anomaly-runs", help="runs whose flows give the signatures of the anomalies (default: --runs), "
                                           "e.g. one of generate.py --profile NAME --uniform-anomalies")
    ap.add_argument("--reg", type=float, default=0.05, help="pull towards the weights of the uncalibrated profile")
    ap.add_argument("--anomalous-share", type=float, default=0.25,
                    help="share of anomalous flows of a calibrated run (the class balance of the corpus is not used)")
    ap.add_argument("--compare", metavar="RUN", help="compare the flows of a run with the corpus of --profile")
    ap.add_argument("--profile", default="calibrated-sip-classifier")
    args = ap.parse_args()
    if args.compare:
        compare(args)
    elif args.dataset:
        calibrate(args)
    else:
        ap.error("--dataset or --compare")


if __name__ == "__main__":
    main()
