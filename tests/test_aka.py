"""IMS-AKA of the UE (imslab.aka): Milenage test set 1 of 3GPP TS 35.207 and the AKAv1-MD5 digest."""
import base64
import hashlib

from imslab import aka

K = "465b5ce8b199b49faa5f0a2ee238a6bc"
OPC = "cd63cb71954a9f4e48a5994e37a02baf"
RAND = bytes.fromhex("23553cbe9637a89d218ae64dae47bf35")
SQN, AMF = bytes.fromhex("ff9bb4d0b607"), bytes.fromhex("b9b9")


def test_milenage_test_set_1():
    res, ck, ik, ak = aka.f2345(bytes.fromhex(K), bytes.fromhex(OPC), RAND)
    assert res.hex() == "a54211d5e3ba50bf"
    assert ck.hex() == "b40ba9a3c58b2a05bbf0d987b21bf8cb"
    assert ik.hex() == "f769bcd751044604127672711c6d3441"
    assert ak.hex() == "aa689c648370"
    assert aka.f1(bytes.fromhex(K), bytes.fromhex(OPC), RAND, SQN, AMF).hex() == "4a9ffac354dfafb3"


def test_challenge_and_digest():
    _res, _ck, _ik, ak = aka.f2345(bytes.fromhex(K), bytes.fromhex(OPC), RAND)
    autn = bytes(a ^ b for a, b in zip(SQN, ak)) + AMF + aka.f1(bytes.fromhex(K), bytes.fromhex(OPC), RAND, SQN, AMF)
    nonce = base64.b64encode(RAND + autn).decode()
    ch = aka.challenge(f'Digest realm="ims.example", nonce="{nonce}", algorithm=AKAv1-MD5, qop="auth"')
    rand, autn2 = aka.split_nonce(ch["nonce"])
    res, _ck, _ik, ok = aka.milenage(K, OPC, rand, autn2)
    assert ok and res.hex() == "a54211d5e3ba50bf"
    assert not aka.milenage(K, OPC, rand, autn2[:8] + bytes(8))[3]       # wrong MAC: not the network
    hdr = aka.authorization("imsi@ims.example", "ims.example", ch["nonce"], "sip:ims.example", "REGISTER", res)
    fields = aka.challenge(hdr)
    ha1 = hashlib.md5(b"imsi@ims.example:ims.example:" + res).hexdigest()
    ha2 = hashlib.md5(b"REGISTER:sip:ims.example").hexdigest()
    want = hashlib.md5(f"{ha1}:{ch['nonce']}:{fields['nc']}:{fields['cnonce']}:auth:{ha2}".encode()).hexdigest()
    assert fields["response"] == want and fields["algorithm"] == "AKAv1-MD5"


def test_sip_digest_rfc2617():
    # the example of RFC 2617 clause 3.5 (the SIP digest of the INVITEs the S-CSCF authenticates)
    from imslab import aka
    h = aka.authorization("Mufasa", "testrealm@host.com", "dcd98b7102dd2f0e8b11d0f600bfb0c093", "/dir/index.html",
                          "GET", b"Circle Of Life", qop="auth", algorithm="MD5", cnonce="0a4f113b")
    assert 'response="6629fae49393a05397450978507c4ef1"' in h and "algorithm=MD5" in h
