"""IMS-AKA of the UE: Milenage (3GPP TS 35.206) with the OPc of the USIM, and the AKAv1-MD5 digest of
RFC 3310 (the password of the digest is RES, as octets).

    rand, autn = split_nonce(nonce)
    res, ck, ik, ok = milenage(k, opc, rand, autn)    # ok: the MAC of AUTN is the network's
    header = authorization(..., res=res)
"""
import base64
import hashlib
import os

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


def _aes(key, block):
    enc = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return enc.update(block) + enc.finalize()


def _xor(a, b):
    return bytes(x ^ y for x, y in zip(a, b))


def _rot(x, r):
    r //= 8
    return x[r:] + x[:r]


def _c(i):
    return bytes(15) + bytes([i])


def f2345(k, opc, rand):
    """(RES, CK, IK, AK) of Milenage."""
    temp = _aes(k, _xor(rand, opc))
    out2 = _xor(_aes(k, _xor(_rot(_xor(temp, opc), 0), _c(1))), opc)
    out3 = _xor(_aes(k, _xor(_rot(_xor(temp, opc), 32), _c(2))), opc)
    out4 = _xor(_aes(k, _xor(_rot(_xor(temp, opc), 64), _c(4))), opc)
    return out2[8:16], out3, out4, out2[0:6]


def f1(k, opc, rand, sqn, amf):
    """MAC-A of Milenage."""
    temp = _aes(k, _xor(rand, opc))
    in1 = sqn + amf + sqn + amf
    out1 = _xor(_aes(k, _xor(_xor(temp, _rot(_xor(in1, opc), 64)), _c(0))), opc)
    return out1[0:8]


def split_nonce(nonce):
    raw = base64.b64decode(nonce + "=" * (-len(nonce) % 4))
    return raw[:16], raw[16:32]


def milenage(k_hex, opc_hex, rand, autn):
    """(RES, CK, IK, network authenticated) for the challenge RAND/AUTN."""
    k, opc = bytes.fromhex(k_hex), bytes.fromhex(opc_hex)
    res, ck, ik, ak = f2345(k, opc, rand)
    sqn = _xor(autn[0:6], ak)
    amf, mac = autn[6:8], autn[8:16]
    return res, ck, ik, f1(k, opc, rand, sqn, amf) == mac


def _md5(*parts):
    h = hashlib.md5()
    for i, p in enumerate(parts):
        if i:
            h.update(b":")
        h.update(p if isinstance(p, bytes) else p.encode())
    return h.hexdigest()


def challenge(header):
    """Parameters of a WWW-Authenticate: Digest header."""
    out = {}
    body = header.split(" ", 1)[1] if " " in header else header
    for part in _split(body):
        k, _, v = part.partition("=")
        out[k.strip().lower()] = v.strip().strip('"')
    return out


def _split(s):
    out, cur, q = [], "", False
    for ch in s:
        if ch == '"':
            q = not q
        if ch == "," and not q:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur)
    return out


def authorization(username, realm, nonce, uri, method, res, qop="auth", nc=1, algorithm="AKAv1-MD5", cnonce=None):
    """Authorization header of the challenged request, RES as the password (RFC 3310 clause 3.3); with a SIP digest
    password instead of RES and algorithm MD5, the digest of RFC 2617."""
    cnonce = cnonce or os.urandom(8).hex()
    ha1 = _md5(username.encode() + b":" + realm.encode() + b":" + res)
    ha2 = _md5(method, uri)
    ncs = f"{nc:08x}"
    if qop:
        resp = _md5(ha1, nonce, ncs, cnonce, qop, ha2)
        extra = f', qop={qop}, nc={ncs}, cnonce="{cnonce}"'
    else:
        resp = _md5(ha1, nonce, ha2)
        extra = ""
    return (f'Digest username="{username}", realm="{realm}", nonce="{nonce}", uri="{uri}", '
            f'response="{resp}", algorithm={algorithm}{extra}')



def empty_authorization(username, realm, uri):
    """Authorization of the initial REGISTER (TS 24.229 clause 5.1.1.2.1): private identity, empty nonce."""
    return f'Digest username="{username}", realm="{realm}", nonce="", uri="{uri}", response=""'
