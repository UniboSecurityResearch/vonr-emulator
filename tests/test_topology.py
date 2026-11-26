"""Consistency of the description of the lab (topology.py), of the generated files and of the catalogue."""
import ipaddress

import genlab
import topology as t
from imslab import catalog


def test_addresses_unique_and_in_their_networks():
    seen = {}
    for op in t.OPERATORS:
        for r in t.roles(op):
            for seg, host, _var in r.ifaces:
                ip = t.ip(op, seg, host)
                assert ip not in seen, f"{ip}: {seen.get(ip)} and {op}_{r.name}"
                seen[ip] = f"{op}_{r.name}"
    assert set(t.nf_map()) == set(seen) | {f"{t.IPX_NET}.{h}" for r in t.SHARED for _s, h, _v in r.ifaces}


def test_roamers():
    rs = t.roamers()
    assert len({r["imsi"] for r in rs}) == len(rs) and len({r["msisdn"] for r in rs}) == len(rs)
    for r in rs:
        # the UE pool of the network that serves the ims PDU session: the visited one (local breakout), the home one
        # (home-routed session)
        pool = ipaddress.ip_network(f"{t.OPERATORS[r['home' if r['hr'] else 'visited']]['ue_net']}.0.0/24")
        assert ipaddress.ip_address(r["ip"]) in pool
        assert r["msisdn"].startswith(t.OPERATORS[r["home"]]["msisdn"])


def test_generated_files_up_to_date():
    for path, text in genlab.generated():
        assert open(path).read() == text, f"{path} out of date: run scripts/genlab.py"


def test_catalogue():
    roles = {r.name for r in t.ROLES + t.INTERCONNECT_ROLES + t.SHARED}
    for name, a in catalog.ANOMALIES.items():
        assert a["where"] in ("nf", "ue", "net", "process", "link", "config"), name
        if a["where"] in ("nf", "net", "process", "link"):
            assert a["role"] in roles, name
        if a["where"] == "link":
            assert a.get("fragments") or a["src"] in roles, name
        # every anomaly can hit some call
        assert any(catalog.compatible(name, v) for v in catalog.VARIANTS), name
    kinds = {"ims", "cs", "pstn", "psap", "conf", "provider", "svc"}
    for name, v in catalog.VARIANTS.items():
        assert set(v["kind"]) <= kinds, name
    assert set(catalog.EXPECT) <= set(catalog.VARIANTS)
    assert catalog.EXPECT["to-pstn-busy"] == 486 and catalog.VARIANTS["from-pstn-busy"]["kind"] == ("pstn", "ims")


def test_scope_and_group():
    # what a variant allows: two operators, a roaming 5G party, a member of the BCC group
    p = "precondition"
    assert catalog.realize("basic", "inter", "bcc", "no-100rel") == ("inter", "bcc", "no-100rel")
    assert catalog.realize("to-pstn", "inter", "none", p) == ("local", "none", p)
    assert catalog.realize("pstn-to-cs", "roaming", "bcc", p) == ("local", "none", p)
    assert catalog.realize("to-pstn", "roaming", "bcc", p) == ("roaming", "none", p)
    assert catalog.realize("to-pstn", "roaming-hr", "bcc", p) == ("roaming-hr", "none", p)
    assert catalog.realize("pstn-to-cs", "roaming-hr", "none", p)[0] == "local"
    assert catalog.realize("emergency", "local", "bcc", p) == ("local", "none", p)
    assert catalog.realize("from-pstn", "local", "none", "no-100rel") == ("local", "none", "no-precondition")
    for v in catalog.VARIANTS:
        for sc in catalog.SCOPES:
            for g in catalog.GROUPS:
                for su in catalog.SETUPS:
                    got = catalog.realize(v, sc, g, su)
                    assert [x in d for x, d in zip(got, catalog.DIMENSIONS.values())] == [True] * 3
                    assert catalog.realize(v, *got) == got


def test_interconnection():
    # SLEVOOSP, LBIMP and the service numbers only in the interconnected operators; numbers of every kind distinct
    for op in t.OPERATORS:
        names = {r.name for r in t.roles(op)}
        assert ({"slevoosp", "lbimp", "svcp"} <= names) == t.interconnected(op)
        assert bool(t.service_numbers(op)) == t.interconnected(op)
    numbers = [n for op in t.OPERATORS for n in t.service_numbers(op) + [m for _i, _s, m, _ip in t.subscribers(op)]
               + t.cs_subscribers(op)] + t.pstn_numbers() + t.provider_numbers()
    assert len(numbers) == len(set(numbers))
    # the calls of the interconnection cross the SLEVOOSP and the S-CSCF, the LBIMP towards a service number, the
    # clearinghouse when a SLEVOOSP authorises them; no preconditions, no 100rel from the other provider
    assert catalog.crosses("slevoosp", "pstn-to-provider") and catalog.crosses("scscf", "provider-to-service")
    assert catalog.crosses("lbimp", "pstn-to-service") and not catalog.crosses("lbimp", "pstn-to-provider")
    assert not catalog.crosses("osp", "provider-to-service") and catalog.crosses("osp", "pstn-to-service")
    assert not catalog.crosses("mtas", "pstn-to-provider") and not catalog.crosses("icscf", "pstn-to-service")
    assert catalog.realize("pstn-to-provider", "inter", "bcc", "precondition") == ("local", "none", "no-precondition")
    assert catalog.realize("provider-to-service", "local", "none", "precondition")[2] == "no-100rel"
    assert not catalog.compatible("ibcf-403", "pstn-to-provider") and catalog.compatible("lbimp-503", "pstn-to-service")
    # a call of the other provider dropped by the SLEVOOSP never reaches the core: nothing the probes would see
    assert not catalog.compatible("slevoosp-no-answer", "provider-to-service")
    assert catalog.compatible("slevoosp-no-answer", "pstn-to-service")


def test_numbering(monkeypatch):
    from imslab import numbering
    for k, v in genlab.common_env().items():
        monkeypatch.setenv(k, v)
    op = next(o for o in t.OPERATORS if t.interconnected(o))
    assert numbering.classify(t.service_numbers(op)[0]) == ("svc", op)
    assert numbering.classify(t.provider_numbers()[0]) == ("provider", None)
    assert numbering.classify(t.pstn_numbers()[0]) == ("pstn", None)
    assert numbering.classify(t.provider_numbers()[0] + "9") == (None, None)


def test_digest_users():
    # the subscribers authenticated with SIP digest: UEs of their operator, a password each, in the env of the S-CSCF
    for op, o in t.OPERATORS.items():
        subs = {i: m for i, _s, m, _ip in t.subscribers(op)}
        assert set(o.get("digest_users", ())) <= set(subs)
        env = genlab.operator_env(op)
        users = dict(e.split(":") for e in env["DIGEST_USERS"].split())
        assert set(users) == {subs[i] for i in o.get("digest_users", ())}
        for i in o.get("digest_users", ()):
            assert env[f"UE{i}_DIGEST_PASSWORD"] == users[subs[i]] == t.digest_password(op, subs[i])
