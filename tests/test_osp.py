"""Open Settlement Protocol of the lab (imslab.osp): messages and tokens of the clearinghouse."""
import time

from imslab import osp


def test_authorisation_messages():
    kind, f = osp.parse(osp.authorisation_request("abc@10.10.6.37", "39051000001", "39069000002", "ims.example"))
    assert kind == "AuthorisationRequest"
    assert (f["CallId"], f["SourceInfo"], f["DestinationInfo"]) == ("abc@10.10.6.37", "39051000001", "39069000002")
    kind, f = osp.parse(osp.authorisation_response(200, "success", "t1", "39069000002", "[10.250.0.252]:5060", "tok",
                                                   "abc"))
    assert kind == "AuthorisationResponse" and f["Code"] == "200"
    assert (f["DestinationSignalAddress"], f["Token"], f["TransactionId"]) == ("[10.250.0.252]:5060", "tok", "t1")
    kind, f = osp.parse(osp.authorisation_response(403, "not authorised"))
    assert f["Code"] == "403" and "Token" not in f
    kind, f = osp.parse(osp.usage_indication("source", "t1", "abc", "1", "2", 12.4, "bye"))
    assert kind == "UsageIndication" and (f["Role"], f["Amount"]) == ("source", "12")


def test_tokens():
    now = int(time.time())
    tok = osp.sign("key", {"tid": "t1", "src": "1", "dst": "2", "nbf": now, "exp": now + 60})
    assert osp.verify("key", tok, "2")["tid"] == "t1"
    assert osp.verify("other key", tok, "2") is None            # signature
    assert osp.verify("key", tok, "3") is None                  # another called number
    assert osp.verify("key", tok, "2", now=now + 120) is None   # expired
    assert osp.verify("key", tok[:-4] + "AAAA", "2") is None    # altered
    assert osp.verify("key", "", "2") is None and osp.verify("key", None) is None
