"""Faults of the network functions (imslab.faults) and their targets in the plan of the generator."""
import argparse
import random
import time

import generate
import topology as t
from imslab import catalog, faults
from imslab import sip as s


def msg(first, frm, to, pai=None, extra=""):
    head = (f"{first}\r\nVia: SIP/2.0/UDP 10.10.6.20:6060;branch=z9hG4bKx\r\nFrom: <{frm}>;tag=1\r\nTo: {to}\r\n"
            "Call-ID: c1@10.10.6.20\r\nCSeq: 1 INVITE\r\n")
    if pai:
        head += f"P-Asserted-Identity: <{pai}>\r\n"
    return s.Msg.parse(head + extra + "Content-Length: 0\r\n\r\n")


A, B = "393100000001", "447700900006"
DOM = "ims.mnc001.mcc001.3gppnetwork.org"


def test_parties_of_an_initial_invite():
    # towards a public identity: the Request-URI
    m = msg(f"INVITE sip:{B}@{DOM};user=phone SIP/2.0", f"sip:{A}@{DOM}", f"<sip:{B}@{DOM};user=phone>")
    assert faults.parties(m) == ({A}, {B}, {B})
    # towards the registered contact of a roamer (IMSI and address of the UE): the To
    m = msg("INVITE sip:999700000000006@10.11.0.53:5060 SIP/2.0", f"sip:{A}@{DOM}", f"<sip:{B}@{DOM}>",
            pai=f"tel:+{A}")
    assert faults.parties(m) == ({A}, {B}, {B})
    # forwarded to C: the callee served is C, the To still names B
    C = "393200000005"
    m = msg(f"INVITE sip:{C}@{DOM};user=phone SIP/2.0", f"sip:{A}@{DOM}", f"<sip:{B}@{DOM}>")
    assert faults.parties(m) == ({A}, {B, C}, {C})


def test_parties_of_in_dialog_requests_in_both_directions():
    # a BYE of the callee: the callee in From, the Request-URI a contact
    m = msg("BYE sip:mtas@10.10.6.30:5060 SIP/2.0", f"sip:{B}@{DOM}", f"<sip:{A}@{DOM}>;tag=2")
    assert faults.parties(m) == ({A, B}, {A, B}, {A, B})


def test_a_filter_matches_the_bye_of_the_callee():
    f = faults.Faults("a_mtas", log=None)
    f.checked = time.time() + 3600                        # no faults.json to read
    now = time.time()
    f.faults = [{"id": "f1", "type": "filter", "method": "BYE", "caller": A, "callee": B, "start": now - 1,
                 "end": now + 60}]
    bye = msg("BYE sip:mtas@10.10.6.30:5060 SIP/2.0", f"sip:{B}@{DOM}", f"<sip:{A}@{DOM}>;tag=2")
    assert f.active(bye, ("filter",))["id"] == "f1"
    other = msg("BYE sip:mtas@10.10.6.30:5060 SIP/2.0", f"sip:{B}@{DOM}", f"<sip:393100000002@{DOM}>;tag=2")
    assert f.active(other, ("filter",)) is None


def plan(anomalies, seed=1, calls=400):
    args = argparse.Namespace(calls=calls, rate=30.0, anomalies=1.0, profile="uncalibrated", uniform=True,
                              uniform_anomalies=False, only=None, only_anomalies=",".join(anomalies), li_targets=1)
    calls, flts, _mmtel, _windows = generate.plan_calls(args, random.Random(seed), 0.0)
    return {c["id"]: c for c in calls}, flts


def test_faults_of_the_mtas_target_a_pass_it_serves():
    # the session case of a fault of the MTAS is a side of the call that the operator of the MTAS serves with its
    # iFCs: the caller (orig) or the callee (term), 5G subscribers only
    names = [a for a, x in catalog.ANOMALIES.items() if x.get("role") == "mtas" and x["where"] == "nf"]
    calls, flts = plan(names)
    seen = set()
    for f in flts:
        c = calls[f["id"][2:]]
        ck, tk = catalog.VARIANTS[c["variant"]]["kind"]
        op = f["device"].split("_")[0]
        if f.get("sescase") == "orig":
            assert ck == "ims" and op == c["orig_op"], (f, c)
        elif f.get("sescase") == "term":
            assert tk == "ims" and op == c["term_op"] and c["variant"] not in catalog.ORIG_ONLY, (f, c)
        else:
            assert f["type"] == "loop"
        seen.add(f.get("sescase"))
    assert {"orig", "term"} <= seen


def test_faults_of_the_ibcf_skip_calls_barred_before_the_border():
    names = [a for a, x in catalog.ANOMALIES.items() if x.get("role") == "ibcf" and x["where"] == "nf"]
    calls, flts = plan(names)
    for f in flts:
        c = calls[f["id"][2:]]
        assert c["variant"] not in catalog.ORIG_ONLY
        if c["variant"] in catalog.TERM_REJECTED:
            assert c["scope"] == "inter"
    for name in ("mtas-lost-ack", "mtas-lost-bye"):
        assert not any(catalog.compatible(name, v) for v in catalog.EXPECT)


def test_uniform_anomalies_keep_the_calls_of_the_profile():
    args = argparse.Namespace(profile="calibrated-sip-classifier", uniform=False, uniform_anomalies=True)
    prof = generate.load_profile(args.profile)
    w = generate.weights(args)
    assert set(w["anomalies"].values()) == {1}
    assert w["variants"] == {v: prof["variants"].get(v, 0) for v in catalog.VARIANTS}
    assert w["anomalous"] == {d: w[d] for d in catalog.DIMENSIONS}


def test_latency_on_the_core_and_on_the_inter_operator_network():
    lat = generate.latencies("2,20")
    assert lat["a_scscf"] == {"eth0": "delay 2ms 0.2ms"}
    assert lat["a_ibcf"] == {"eth0": "delay 2ms 0.2ms", "eth1": "delay 20ms 2ms"}     # IMS segment, then ipx
    assert lat["a_router"] == {"eth3": "delay 20ms 2ms"} and lat["pstn"] == {"eth0": "delay 20ms 2ms"}
    assert "a_amf" not in lat and "a_ue" not in lat                                  # the 5G core and the RAN: none
    assert generate.latencies("3")["a_ibcf"]["eth1"] == "delay 3ms 0.3ms"           # IPX as CORE when missing


def test_share_of_the_calls_with_a_lawful_interception_target(monkeypatch):
    # a calibrated profile gives the share of the calls with a target among their 5G parties (none in the
    # SIP-Classifier corpus); without one, the targets take part in the calls as any other line
    args = argparse.Namespace(calls=60, rate=30.0, anomalies=0.0, profile="uncalibrated", uniform=True,
                              uniform_anomalies=False, only=None, only_anomalies=None, li_targets=1)
    li = [next(iter(t.subscribers(op)))[2] for op in t.OPERATORS]
    for share in (0.0, 1.0):
        monkeypatch.setattr(catalog, "INTERCEPTED", share)
        calls, _f, _m, _w = generate.plan_calls(args, random.Random(3), 0.0, li)
        for c in calls:
            parties = {c["caller"], c["callee"], c.get("forward_to")}
            assert c["intercepted"] == bool(set(li) & parties)
            five_g = bool({"ims", "conf"} & {c["caller_kind"], c["callee_kind"]})
            assert c["intercepted"] == (share == 1.0 and five_g), c
