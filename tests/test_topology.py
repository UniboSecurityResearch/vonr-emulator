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
        pool = ipaddress.ip_network(f"{t.OPERATORS[r['visited']]['ue_net']}.0.0/24")
        assert ipaddress.ip_address(r["ip"]) in pool
        assert r["msisdn"].startswith(t.OPERATORS[r["home"]]["msisdn"])


def test_generated_files_up_to_date():
    for path, text in genlab.generated():
        assert open(path).read() == text, f"{path} out of date: run scripts/genlab.py"


def test_catalogue():
    roles = {r.name for r in t.ROLES}
    for name, a in catalog.ANOMALIES.items():
        assert a["where"] in ("nf", "ue", "net", "process", "link", "config"), name
        if a["where"] in ("nf", "net", "process", "link"):
            assert a["role"] in roles, name
        if a["where"] == "link":
            assert a.get("fragments") or a["src"] in roles, name
        # every anomaly can hit some call
        assert any(catalog.compatible(name, v) for v in catalog.VARIANTS), name
    kinds = {"ims", "cs", "pstn", "psap", "conf"}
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
    assert catalog.realize("emergency", "local", "bcc", p) == ("local", "none", p)
    assert catalog.realize("from-pstn", "local", "none", "no-100rel") == ("local", "none", "no-precondition")
    for v in catalog.VARIANTS:
        for sc in catalog.SCOPES:
            for g in catalog.GROUPS:
                for su in catalog.SETUPS:
                    got = catalog.realize(v, sc, g, su)
                    assert [x in d for x, d in zip(got, catalog.DIMENSIONS.values())] == [True] * 3
                    assert catalog.realize(v, *got) == got
