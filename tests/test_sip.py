"""SIP messages, transactions and dialogs (imslab.sip) on a loopback socket."""
from imslab import sip as s

INVITE = ("INVITE sip:393100000002@ims.mnc001.mcc001.3gppnetwork.org;user=phone SIP/2.0\r\n"
          "Via: SIP/2.0/UDP 10.11.0.2:5060;branch=z9hG4bKabc;rport\r\n"
          "v: SIP/2.0/UDP 10.10.6.21:5060;branch=z9hG4bKdef\r\n"
          "Route: <sip:10.10.6.21:5060;lr>, <sip:orig@scscf.ims.mnc001.mcc001.3gppnetwork.org:6060;lr>\r\n"
          "f: <sip:393100000001@ims.mnc001.mcc001.3gppnetwork.org>;tag=1234\r\n"
          "t: <sip:393100000002@ims.mnc001.mcc001.3gppnetwork.org;user=phone>\r\n"
          "i: abc@10.11.0.2\r\nCSeq: 7 INVITE\r\n"
          "P-Charging-Vector: icid-value=0123456789;icid-generated-at=10.10.6.21\r\n"
          "Supported: 100rel, precondition\r\nc: application/sdp\r\nl: 4\r\n\r\nv=0\r\nEXTRA")


def test_parse_compact_forms_and_lists():
    m = s.Msg.parse(INVITE)
    assert m.method == "INVITE" and m.cseq == 7 and m.call_id == "abc@10.11.0.2"
    assert m.from_tag == "1234" and m.to_tag is None
    assert len(m.values("Via")) == 2 and m.branch == "z9hG4bKabc"
    assert m.values("Route")[1] == "<sip:orig@scscf.ims.mnc001.mcc001.3gppnetwork.org:6060;lr>"
    assert m.icid == "0123456789"
    assert m.options("Supported") == {"100rel", "precondition"}
    assert m.body == "v=0\r"            # Content-Length: 4


def test_response_and_numbers():
    m = s.Msg.parse(INVITE)
    r = m.response(180, to_tag="aa")
    assert r.first == "SIP/2.0 180 Ringing" and r.to_tag == "aa" and r.method == "INVITE"
    assert r.values("Via") == m.values("Via")
    assert s.number_of(m.ruri) == "393100000002"
    assert s.number_of("tel:+447700900005") == "447700900005"
    assert s.number_of("sip:conference@ims.example") == ""
    assert m.top_via_addr() == ("10.11.0.2", 5060)


def test_transactions_retransmissions_and_cancel():
    loop = s.Loop()

    class Uas:
        def __init__(self):
            self.invites, self.cancels = [], []

        def on_request(self, req, stx):
            if req.method == "INVITE":
                self.invites.append(stx)
                server.reply(stx, req.response(180, to_tag="t1"))
            elif req.method == "CANCEL":
                self.cancels.append(req)
                server.reply(stx, req.response(200))
                inv = server.invite_server_tx(req.branch)
                server.reply(inv, inv.req.response(487, to_tag="t1"))

    class Uac:
        def on_request(self, req, stx):
            pass

    uas = Uas()
    server = s.Stack(loop, "127.0.0.1", 0, uas)
    port = server.sock.getsockname()[1]
    client = s.Stack(loop, "127.0.0.1", 0, Uac())
    got = []
    inv = s.Msg.parse(INVITE)
    inv.set_values("Via", [])
    tx = client.request(inv, ("127.0.0.1", port), lambda t, r: got.append(r.code if r else None))
    for _ in range(20):
        loop.run_once(0.05)
    assert got == [180] and len(uas.invites) == 1
    c = s.Msg(f"CANCEL {inv.ruri} SIP/2.0")
    c.add("Via", inv.values("Via")[0])
    for h in ("From", "To", "Call-ID"):
        c.add(h, inv.get(h))
    c.add("CSeq", f"{inv.cseq} CANCEL")
    client.request(c, ("127.0.0.1", port), lambda t, r: got.append(("cancel", r.code)))
    for _ in range(20):
        loop.run_once(0.05)
    # the 487 reaches the INVITE transaction (not the CANCEL one, same branch) and is acknowledged
    assert 487 in got and ("cancel", 200) in got
    assert tx.final == 487 and tx.ack is not None
    for st in (server, client):
        st.sock.close()


def test_loop_survives_a_failing_callback():
    loop = s.Loop()
    seen = []
    loop.call_later(0, lambda: 1 / 0)
    loop.call_later(0, lambda: seen.append(1))
    loop.run_once(0.01)
    assert seen == [1]


def test_callee_plan_matching(monkeypatch):
    import time
    from imslab import ua
    line = ua.Line.__new__(ua.Line)
    line.taken = {}
    now = 1000.0
    monkeypatch.setattr(time, "time", lambda: now)
    # by the plan call in the session name of the SDP: the same entry for a second INVITE of the same call
    line.expect = [{"id": "c1", "t": now - 10, "from": "111"}, {"id": "c2", "t": now + 9, "from": "111"}]
    assert line._take("c2")["id"] == "c2" and line._take("c2")["id"] == "c2" and line._take("c9") is None
    # without it: the most recent call already started of the same caller, never a call still to come
    line.expect = [{"id": "c1", "t": now - 10, "from": "111"}, {"id": "c2", "t": now + 9, "from": "111"}]
    assert line._match("111")["id"] == "c1" and line._match("111") is None


def test_sdp_session_name():
    from imslab import sdp
    sess = sdp.Session("10.11.0.2", 40000)
    sess.name = "c00042"
    assert "\r\ns=c00042\r\n" in sess.build() or "\ns=c00042\n" in sess.build()


def test_plan_dropped_at_the_end_of_the_run():
    # an interrupted run must not go on calling into the next one: what is left of its plan is dropped
    import time
    from imslab import ua
    loop = s.Loop()
    ep = ua.Endpoint(loop, "127.0.0.1", 0, None)
    a, b = ep.add_line(ua.Line(ep, "100", "sip:100@x", "x")), ep.add_line(ua.Line(ep, "200", "sip:200@x", "x"))
    now = time.time()
    n = ep.load_plan([{"id": "c1", "t": now + 60, "role": "caller", "line": "100", "target": "200"},
                      {"id": "c1", "t": now + 60, "role": "callee", "line": "200"},
                      {"id": "c0", "t": now - 60, "role": "caller", "line": "100", "target": "200"}])
    assert n == 2 and len(b.expect) == 1 and len(ep.planned) == 1
    assert ep.drop_plan() == 2
    assert ep.planned == [] and b.expect == [] and a.expect == []
    assert all(t.cancelled for _w, _s, t in loop.heap)
