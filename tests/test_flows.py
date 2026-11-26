"""Signalling flows of the dataset: message identifiers, sessions put together, pcap reading, aggregate features."""
import socket
import struct

from imslab import features, flows, pcap
from imslab import sip as s

NF = {"10.10.6.21": ("a", "pcscf", "PCSCF"), "10.10.6.20": ("a", "scscf", "SCSCF"), "10.10.6.30": ("a", "mtas", "MTAS"),
      "10.11.0.2": None}


def msg(first, call_id, cseq, icid=None):
    lines = [first, "Via: SIP/2.0/UDP 1.1.1.1;branch=z9hG4bK1", f"Call-ID: {call_id}", f"CSeq: {cseq}",
             "From: <sip:a@x>;tag=1", "To: <sip:b@x>"]
    if icid:
        lines.append(f"P-Charging-Vector: icid-value={icid}")
    return ("\r\n".join(lines) + "\r\nContent-Length: 0\r\n\r\n").encode()


def test_message_ids():
    assert flows.message_id(s.Msg.parse(msg("INVITE sip:x SIP/2.0", "c", "1 INVITE"))) == "I"
    assert flows.message_id(s.Msg.parse(msg("SIP/2.0 100 Trying", "c", "1 INVITE"))) == "T"
    assert flows.message_id(s.Msg.parse(msg("SIP/2.0 183 Session Progress", "c", "1 INVITE"))) == "S"
    assert flows.message_id(s.Msg.parse(msg("SIP/2.0 181 Call Is Being Forwarded", "c", "1 INVITE"))) == "W"
    assert flows.message_id(s.Msg.parse(msg("SIP/2.0 200 OK", "c", "2 PRACK"))) == "P-200"
    assert flows.message_id(s.Msg.parse(msg("SIP/2.0 487 Request Terminated", "c", "1 INVITE"))) == "I-487"
    assert flows.message_id(s.Msg.parse(msg("OPTIONS sip:x SIP/2.0", "c", "1 OPTIONS"))) is None


def test_sessions_by_icid_and_call_map_without_ue_legs():
    m = [(1.0, "10.11.0.2", "10.10.6.21", "udp", msg("INVITE sip:x SIP/2.0", "leg1", "1 INVITE")),
         (1.1, "10.10.6.21", "10.10.6.20", "tcp", msg("INVITE sip:x SIP/2.0", "leg1", "1 INVITE", "ic1")),
         (1.2, "10.10.6.20", "10.10.6.30", "udp", msg("INVITE sip:x SIP/2.0", "leg1", "1 INVITE", "ic1")),
         (1.3, "10.10.6.30", "10.10.6.20", "udp", msg("INVITE sip:x SIP/2.0", "leg2", "1 INVITE")),
         (1.4, "10.10.6.20", "10.10.6.30", "udp", msg("SIP/2.0 100 Trying", "leg2", "1 INVITE")),
         (2.0, "10.10.6.21", "10.10.6.20", "udp", msg("OPTIONS sip:x SIP/2.0", "keep", "1 OPTIONS"))]
    nf = {k: v for k, v in NF.items() if v}
    out = flows.build(m, nf, links=[("leg1", "leg2")])
    assert len(out) == 1
    assert flows.flow_string(out[0]["steps"]) == "PCSCF,SCSCF,I:SCSCF,MTAS,I:MTAS,SCSCF,I:SCSCF,MTAS,T"
    assert out[0]["call_ids"] == {"leg1", "leg2"} and out[0]["icids"] == {"ic1"}


def test_retransmissions_dropped_on_request():
    invite = msg("INVITE sip:x SIP/2.0", "c1", "1 INVITE", "ic1")
    m = [(1.0, "10.10.6.21", "10.10.6.20", "udp", invite),
         (1.1, "10.10.6.20", "10.10.6.30", "udp", invite),
         (1.6, "10.10.6.20", "10.10.6.30", "udp", invite),                    # no answer in T1: sent again
         (1.7, "10.10.6.30", "10.10.6.20", "udp", msg("SIP/2.0 200 OK", "c1", "1 INVITE")),
         (2.2, "10.10.6.30", "10.10.6.20", "udp", msg("SIP/2.0 200 OK", "c1", "1 INVITE")),      # no ACK yet
         (2.3, "10.10.6.30", "10.10.6.20", "udp", msg("NOTIFY sip:x SIP/2.0", "c1", "2 NOTIFY")),
         (2.4, "10.10.6.30", "10.10.6.20", "udp", msg("NOTIFY sip:x SIP/2.0", "c1", "3 NOTIFY"))]  # another one
    nf = {k: v for k, v in NF.items() if v}
    kept = flows.flow_string(flows.build(m, nf)[0]["steps"])
    assert kept == ("PCSCF,SCSCF,I:SCSCF,MTAS,I:SCSCF,MTAS,I:MTAS,SCSCF,I-200:MTAS,SCSCF,I-200:MTAS,SCSCF,N:"
                    "MTAS,SCSCF,N")
    dropped = flows.flow_string(flows.build(m, nf, retransmissions=False)[0]["steps"])
    assert dropped == "PCSCF,SCSCF,I:SCSCF,MTAS,I:MTAS,SCSCF,I-200:MTAS,SCSCF,N:MTAS,SCSCF,N"


def _pcap(records, linktype=276):
    head = struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, linktype)
    body = b""
    for t, frame in records:
        body += struct.pack("<IIII", int(t), int((t % 1) * 1e6), len(frame), len(frame)) + frame
    return head + body


def _ip(src, dst, proto, payload, ident=1, offset=0, more=False):
    flags = (0x2000 if more else 0) | (offset // 8)
    hdr = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + len(payload), ident, flags, 64, proto, 0,
                      socket.inet_aton(src), socket.inet_aton(dst))
    return hdr + payload


def _sll2(ip):
    return struct.pack("!HHIHBB8s", 0x0800, 0, 2, 1, 4, 6, bytes(8)) + ip


def test_pcap_udp_fragments_and_tcp(tmp_path):
    sip1 = msg("INVITE sip:x SIP/2.0", "u1", "1 INVITE") + b""
    udp = struct.pack("!HHHH", 5060, 5060, 8 + len(sip1), 0) + sip1
    half = (len(udp) // 2) // 8 * 8
    frags = [_sll2(_ip("10.0.0.1", "10.0.0.2", 17, udp[:half], ident=7, more=True)),
             _sll2(_ip("10.0.0.1", "10.0.0.2", 17, udp[half:], ident=7, offset=half))]
    two = msg("SIP/2.0 100 Trying", "t1", "1 INVITE") + msg("SIP/2.0 180 Ringing", "t1", "1 INVITE")
    seg = lambda seq, data: struct.pack("!HHIIBBHHH", 6060, 5060, seq, 0, 0x50, 0x18, 1000, 0, 0) + data
    tcp = [_sll2(_ip("10.0.0.3", "10.0.0.4", 6, seg(100, two[:30]))),
           _sll2(_ip("10.0.0.3", "10.0.0.4", 6, seg(100, two[:30]))),          # retransmission
           _sll2(_ip("10.0.0.3", "10.0.0.4", 6, seg(130, two[30:])))]
    p = tmp_path / "x.pcap"
    p.write_bytes(_pcap([(1.0, frags[0]), (1.1, frags[1]), (2.0, tcp[0]), (2.1, tcp[1]), (2.2, tcp[2])]))
    got = pcap.sip_messages([str(p)])
    assert [(src, proto) for _t, src, _d, proto, _b in got] == [("10.0.0.1", "udp"), ("10.0.0.3", "tcp"),
                                                                ("10.0.0.3", "tcp")]
    assert got[0][4] == sip1
    assert s.Msg.parse(got[2][4]).code == 180


def test_features():
    f = features.flow_features("PCSCF,SCSCF,I:SCSCF,PCSCF,T:SCSCF,BCCAS,I:BCCAS,SCSCF,I-500:SCSCF,PCSCF,I-486")
    assert f["nf:BCCAS"] == 1 and f["nf:GTW"] == 0
    assert f["inv:500"] == 1 and f["inv:486"] == 1 and f["inv:200"] == 0
    mean, n = features.mean_features(["PCSCF,SCSCF,I", "SCSCF,GTW,I:GTW,SCSCF,I-200"])
    assert n == 2 and mean["nf:GTW"] == 0.5 and mean["inv:200"] == 0.5


def test_exposure_to_the_window_of_a_network_anomaly():
    import export
    st = [(10.0, "SCSCF", "MTAS", "I", "a", "a", "c1"), (10.1, "MTAS", "SCSCF", "T", "a", "a", "c1"),
          (30.0, "SCSCF", "PCSCF", "B", "a", "a", "c1")]
    link = {"start": 9.0, "end": 12.0, "match": [{"src": ["a", "MTAS"], "dst": ["a", "SCSCF"]}]}
    assert export.exposed(link, st, {})
    assert not export.exposed(dict(link, start=11.0, end=20.0), st, {})
    assert not export.exposed(dict(link, match=[{"src": ["b", "MTAS"], "dst": ["b", "SCSCF"]}]), st, {})
    dns = {"start": 9.0, "end": 40.0, "between": ["a", "b"]}
    assert export.exposed(dns, st, {"orig_op": "b", "term_op": "a"}) and not export.exposed(dns, st, {"orig_op": "a",
                                                                                                         "term_op": "a"})


def test_media_watchdog_bencode():
    import importlib.util
    import os
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "py", "nf", "media_watchdog.py")
    os.environ.setdefault("RTPENGINE_IP", "127.0.0.1")
    os.environ.setdefault("PCSCF_IP", "127.0.0.1")
    os.environ.setdefault("UE_IPV4_IMS", "10.11.0.0/24")
    spec = importlib.util.spec_from_file_location("media_watchdog", path)
    mw = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mw)
    msg = {"command": "query", "call-id": "abc@1", "n": 3, "l": ["x", 1]}
    assert mw.bdecode(mw.bencode(msg))[0] == msg
    w = mw.Watchdog.__new__(mw.Watchdog)
    def tag(addr, last):
        return {"medias": [{"streams": [{"endpoint": {"address": addr}, "last packet": last,
                                         "stats": {"packets": 50}}]}]}
    # the UE stopped 7 s ago, the other side is still sending: the UE is gone
    assert w.idle_ue_stream({"tags": {"ue": tag("10.11.0.3", 100), "core": tag("10.10.6.16", 106)}}, 107)
    # both sides silent (e.g. a call already over) or the UE silent for less than the timeout: nothing
    assert not w.idle_ue_stream({"tags": {"ue": tag("10.11.0.3", 100), "core": tag("10.10.6.16", 100)}}, 107)
    assert not w.idle_ue_stream({"tags": {"ue": tag("10.11.0.3", 104), "core": tag("10.10.6.16", 106)}}, 107)
    assert not w.idle_ue_stream({"tags": {"ue": tag("10.10.6.30", 100), "core": tag("10.10.6.16", 106)}}, 107)


def test_features_first_network_function():
    f = features.flow_features("GTW,ICSCF,I:ICSCF,GTW,T:ICSCF,SCSCF,I")
    assert f["first:GTW"] == 1 and f["first:PCSCF"] == 0 and f["nf:SCSCF"] == 1


def test_calibration_fit():
    import calibrate
    w = calibrate.project_simplex([0.5, 0.8, -0.2])
    assert abs(sum(w) - 1) < 1e-9 and min(w) >= 0
    # two candidates with disjoint features: the mixture reproduces the target
    got = calibrate.fit([[1, 0], [0, 1]], [0.3, 0.7], [0.5, 0.5], 0.0, iters=3000)
    assert abs(got[0] - 0.3) < 1e-3 and abs(got[1] - 0.7) < 1e-3


def test_calibration_weights_anomalies_by_flows():
    import calibrate
    # an anomaly that splits the call in two legs gives twice the anomalous flows of one call
    per_call = {"split": 2.0, "plain": 1.0}
    q = calibrate.flows_weights({"split": 0.5, "plain": 0.5}, per_call)
    assert abs(q["split"] - 2 / 3) < 1e-9
    p = calibrate.calls_weights(q, per_call)
    assert abs(p["split"] - 0.5) < 1e-9 and abs(p["plain"] - 0.5) < 1e-9


def test_calibration_shrinks_signatures_resting_on_few_flows():
    import calibrate
    ks = ["msg:B"]
    # three flows of one anomaly, one of them (with a BYE) of the only variant of the fitted mix: its importance
    # weight alone would make the signature that flow
    flow_bye, flow_no = "PCSCF,SCSCF,I:SCSCF,PCSCF,B", "PCSCF,SCSCF,I"
    rows = [{"anomaly": "a", "variant": v, "flow": f, "scope": "local", "group": "none", "setup": "precondition",
             "_pv": {"basic": 1 / 3, "busy": 1 / 3, "decline": 1 / 3}}
            for v, f in (("basic", flow_bye), ("busy", flow_no), ("decline", flow_no))]
    wv = {"basic": 1.0}
    raw = calibrate.AnomalySignatures(rows, wv, ks, shrink=0).base["a"][0]
    shrunk = calibrate.AnomalySignatures(rows, wv, ks, shrink=5).base["a"][0]
    plain = 1 / 3
    assert raw > 0.9 and plain < shrunk < raw


def test_current_run_tells_apart_runs_with_the_same_name(tmp_path, monkeypatch):
    import os
    from imslab import runlog
    monkeypatch.setattr(runlog, "CONTROL", str(tmp_path))
    assert runlog.current_run() == ("", None)
    (tmp_path / "run").write_text("r1")
    first = runlog.current_run()
    (tmp_path / "run").write_text("r1")
    os.utime(tmp_path / "run", ns=(first[1] + 10**9, first[1] + 10**9))
    again = runlog.current_run()
    assert first[0] == again[0] == "r1" and first != again
