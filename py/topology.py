"""Topology of the 5G-roaming lab: operators, devices, collision domains and addresses.

The single source of the structure of the lab. scripts/genlab.py writes lab/lab.conf, the device
startups, the device folders and lab/shared/env/*.env from it; the dataset exporter maps the captured
addresses to the network functions with it.

Every operator is a 5G SA network with its own Open5GS core, UERANSIM RAN and IMS core. The operators
meet on the inter-operator network (collision domain "ipx", as the GSMA IPX): their core routers and
their IBCFs, plus the PSTN emulator that the gateways (MGCF/BGCF) of every operator reach.

Collision domains of an operator <op> (third octet of its <net>.0.0/16):
  <op>_radio  .1   gNB and UEs (UERANSIM radio link simulation, not routed)
  <op>_ran    .2   gNB, AMF (N2) and UPF (N3)
  <op>_sbi    .3   5GC network functions and MongoDB, router (N5 from the P-CSCF)
  <op>_n4     .4   SMF and UPF (PFCP), not routed
  <op>_n6     .5   UPF and router: the UE pool reaches the IMS through it
  <op>_ims    .6   IMS core, application servers, IBCF, router
"""

IMAGE = "5g-mcptt/{}:1.0"

# Operators. net: first two octets of the lab networks; ue_net: of the UE pool (ims DNN, a /24);
# ipx: host number of the router on ipx (the IBCF is ipx + 1); msisdn / cs_msisdn: prefix of the
# MSISDNs of the 5G (IMS) and of the circuit-switched subscribers (behind the MSC), followed by two digits;
# ues: UEs of the UERANSIM device; cs_users: subscribers of the CS network of the operator; bcc_users: the first UEs,
# members of a group with the broadcast call control service (BCCAS in their iFCs); ki, opc: USIM
# test keys of the subscribers of the operator (UERANSIM runs all the UEs of a device with the same keys).
OPERATORS = {
    "a": {"name": "Operator A", "mcc": "001", "mnc": "01", "net": "10.10", "ue_net": "10.11", "ipx": 10,
          "msisdn": "3931000000", "cs_msisdn": "3931900000", "ues": 6, "cs_users": 4, "bcc_users": 2,
          "ki": "465B5CE8B199B49FAA5F0A2EE238A6BC", "opc": "E8ED289DEBA952E4283B54E88E6183CA"},
    "b": {"name": "Operator B", "mcc": "001", "mnc": "02", "net": "10.20", "ue_net": "10.21", "ipx": 20,
          "msisdn": "3932000000", "cs_msisdn": "3932900000", "ues": 6, "cs_users": 4, "bcc_users": 2,
          "ki": "0396EB317B6D1C36F19C1C84CD6FFD16", "opc": "D25A3D0E6A1B6E8C7F0D2B4A9C8E7F61"},
    # an operator of another country, whose subscribers roam in the networks of A and B
    "c": {"name": "Operator C", "mcc": "999", "mnc": "70", "net": "10.30", "ue_net": "10.31", "ipx": 30,
          "msisdn": "4477009000", "cs_msisdn": "4477009009", "ues": 4, "cs_users": 2, "bcc_users": 1,
          "ki": "8BAF473F2F8FD09487CCCBD7097C6862", "opc": "8E27B6AF0E692E750F32667A3B14605D"},
}

# IMS roaming with local breakout of the ims DNN (GSMA IR.65): (home, visited, count) subscribers of <home> on the
# RAN of <visited>, which register to their home IMS through the P-CSCF of the visited network and the IBCFs. In this
# version of the lab their 5G access is a subscription of the visited network (the device <visited>_roam): the
# roaming of the 5G core (SEPP, N32) is not modelled yet.
ROAMING = [("c", "a", 2), ("c", "b", 2), ("b", "a", 1)]
ACCESS_BASE = 50          # index of the first access subscription of the roamers in the visited network

SEGMENTS = {"radio": 1, "ran": 2, "sbi": 3, "n4": 4, "n6": 5, "ims": 6}
IPX_NET = "10.250.0"
# fixed-line numbers of the PSTN emulator (national numbering plan of the lab): prefix + two digits
PSTN_PREFIX = "390510000"
PSTN_USERS = 6
# emergency numbers answered by the PSAP of the PSTN emulator (reached through the E-CSCF and the MGCF)
EMERGENCY = ("112",)

# Identifiers of the IMS network functions in the signalling flows of the dataset, as in Table I of the
# SIP-Classifier paper (Iacobelli et al., IEEE TNSM 2026). Roles without one (5GC, RAN, UEs, databases,
# PSTN) never appear in the flows; an address unknown to the lab is "Undefined".
NF_IDS = {
    "pcscf": "PCSCF", "icscf": "ICSCF", "scscf": "SCSCF", "mtas": "MTAS", "asli": "ASLI", "mrf": "OPBMRF",
    "gtw": "GTW", "msc": "MSC", "ibcf": "IBCF", "bccas": "BCCAS", "ecscf": "ECSCF", "atcf": "ATCF",
}


class Role:
    """A device of every operator: image, collision domains with the host number and the name of the
    variable of its address in /etc/lab.env (eth0, eth1... in this order), and options of lab.conf."""

    def __init__(self, name, image, ifaces, desc, sysctl=None, startup=None):
        self.name, self.image, self.ifaces, self.desc = name, image, ifaces, desc
        self.sysctl = sysctl or []
        self.startup = startup or name


# host "ipx" = the host number of the operator on ipx, "ipx+1" the next one
ROLES = [
    Role("router", "idms", [("sbi", 1, "ROUTER_SBI_IP"), ("n6", 1, "ROUTER_N6_IP"), ("ims", 1, "ROUTER_IMS_IP"),
                            ("ipx", "ipx", "ROUTER_IPX_IP")],
         "core router of the operator: sbi, n6, ims and the inter-operator network", ["net.ipv4.ip_forward=1"]),
    Role("mongo", "mongo", [("sbi", 2, "MONGO_IP")], "MongoDB: 5G subscribers (UDR, PCF, BSF)"),
    Role("nrf", "open5gs", [("sbi", 12, "NRF_IP")], "NRF - Network Repository Function"),
    Role("scp", "open5gs", [("sbi", 35, "SCP_IP")], "SCP - Service Communication Proxy"),
    Role("ausf", "open5gs", [("sbi", 11, "AUSF_IP")], "AUSF - Authentication Server Function"),
    Role("udm", "open5gs", [("sbi", 13, "UDM_IP")], "UDM - Unified Data Management"),
    Role("udr", "open5gs", [("sbi", 14, "UDR_IP")], "UDR - Unified Data Repository"),
    Role("pcf", "open5gs", [("sbi", 27, "PCF_IP")], "PCF - Policy Control Function (N5 from the P-CSCF)"),
    Role("bsf", "open5gs", [("sbi", 29, "BSF_IP")], "BSF - Binding Support Function"),
    Role("nssf", "open5gs", [("sbi", 28, "NSSF_IP")], "NSSF - Network Slice Selection Function"),
    Role("smf", "open5gs", [("sbi", 7, "SMF_IP"), ("n4", 7, "SMF_PFCP_IP")], "SMF - Session Management Function"),
    Role("amf", "open5gs", [("sbi", 10, "AMF_IP"), ("ran", 10, "AMF_NGAP_IP")],
         "AMF - Access and Mobility Management Function (N2)"),
    Role("upf", "open5gs", [("ran", 8, "UPF_IP"), ("n4", 8, "UPF_PFCP_IP"), ("n6", 8, "UPF_N6_IP")],
         "UPF - User Plane Function (N3, N4, N6)"),
    Role("gnb", "ueransim", [("radio", 23, "NR_GNB_IP"), ("ran", 23, "NR_GNB_N2N3_IP")], "UERANSIM gNB"),
    Role("ue", "ueransim", [("radio", 24, "NR_UE_IP")],
         "UERANSIM UEs of the operator and their IMS clients (ue-agent)"),
    Role("dns", "dns", [("ims", 15, "DNS_IP")], "DNS of the IMS domain (BIND)"),
    Role("mysql", "mysql", [("ims", 17, "MYSQL_IP")], "MySQL: PyHSS and the CSCFs"),
    Role("hss", "pyhss", [("ims", 18, "PYHSS_IP")], "HSS (PyHSS): Cx towards I-CSCF and S-CSCF"),
    Role("rtpengine", "rtpengine", [("ims", 16, "RTPENGINE_IP")], "RTPEngine: media anchored by the P-CSCF"),
    Role("icscf", "opensips", [("ims", 19, "ICSCF_IP")], "I-CSCF (OpenSIPS)"),
    Role("scscf", "opensips", [("ims", 20, "SCSCF_IP")], "S-CSCF (OpenSIPS): registrar, iFCs, number analysis"),
    Role("pcscf", "opensips", [("ims", 21, "PCSCF_IP")], "P-CSCF (OpenSIPS): first contact of the UEs, N5",
         ["net.ipv4.ip_nonlocal_bind=1"]),
    Role("mtas", "idms", [("ims", 30, "MTAS_IP")], "MTAS: multimedia telephony AS (MMTel supplementary services)"),
    Role("asli", "idms", [("ims", 31, "ASLI_IP")], "ASLI: application server for lawful interception"),
    Role("mrf", "idms", [("ims", 32, "MRF_IP")], "MRF: announcements and tones"),
    Role("gtw", "idms", [("ims", 33, "GTW_IP")], "GTW: BGCF and MGCF towards the PSTN"),
    Role("msc", "idms", [("ims", 34, "MSC_IP")], "MSC server: circuit-switched subscribers of the operator"),
    Role("ecscf", "idms", [("ims", 36, "ECSCF_IP")], "E-CSCF: emergency sessions towards the PSAP"),
    Role("bccas", "idms", [("ims", 35, "BCCAS_IP")], "BCCAS: conference focus (ad hoc conferences, TS 24.605)"),
    Role("atcf", "idms", [("ims", 41, "ATCF_IP")],
         "ATCF: access transfer control function of the roamers registered through this network (TS 24.237)"),
    Role("ibcf", "idms", [("ims", 40, "IBCF_IP"), ("ipx", "ipx+1", "IBCF_IPX_IP")],
         "IBCF: SIP border towards the other operators"),
]

# UEs of the roamers in a visited network (only for the operators that host roamers)
ROAM = Role("roam", "ueransim", [("radio", 25, "NR_ROAM_IP")],
            "UERANSIM UEs of the subscribers of other operators roaming in this network, and their IMS clients")

# devices outside the operators, on ipx
SHARED = [
    Role("pstn", "idms", [("ipx", 250, "PSTN_IP")], "PSTN emulator: fixed-line subscribers behind the gateways"),
]


def ip(op, seg, host):
    """Address of host <host> of operator <op> on segment <seg> ("ipx" is shared)."""
    o = OPERATORS[op]
    if seg == "ipx":
        if host == "ipx":
            host = o["ipx"]
        elif host == "ipx+1":
            host = o["ipx"] + 1
        return f"{IPX_NET}.{host}"
    return f"{o['net']}.{SEGMENTS[seg]}.{host}"


def ims_domain(op):
    o = OPERATORS[op]
    mnc = o["mnc"] if len(o["mnc"]) == 3 else "0" + o["mnc"]
    return f"ims.mnc{mnc}.mcc{o['mcc']}.3gppnetwork.org"


def device(op, role):
    return f"{op}_{role}" if op else role


def collision_domain(op, seg):
    return "ipx" if seg == "ipx" else f"{op}_{seg}"


def subscribers(op):
    """The 5G subscribers of an operator: [(index, IMSI, MSISDN, IP of the ims PDU session)]."""
    o = OPERATORS[op]
    out = []
    for i in range(1, o["ues"] + 1):
        imsi = f"{o['mcc']}{o['mnc']}{i:0{15 - len(o['mcc']) - len(o['mnc'])}d}"
        out.append((i, imsi, f"{o['msisdn']}{i:02d}", f"{o['ue_net']}.0.{i + 1}"))
    return out


def roles(op):
    """The roles of the devices of an operator."""
    return ROLES + ([ROAM] if any(v == op for _h, v, _n in ROAMING) else [])


def roamers(visited=None, home=None):
    """The roaming subscribers: dicts with home, visited, the home identities (index, imsi, msisdn) and the access
    subscription in the visited network (acc_index, acc_imsi, ip)."""
    out, next_home, next_acc = [], {}, {}
    for h, v, count in ROAMING:
        for _ in range(count):
            next_home[h] = next_home.get(h, OPERATORS[h]["ues"]) + 1
            next_acc[v] = next_acc.get(v, 0) + 1
            hi, ai = next_home[h], ACCESS_BASE + next_acc[v]
            o, ov = OPERATORS[h], OPERATORS[v]
            r = {"home": h, "visited": v, "index": hi, "msisdn": f"{o['msisdn']}{hi:02d}",
                 "imsi": f"{o['mcc']}{o['mnc']}{hi:0{15 - len(o['mcc']) - len(o['mnc'])}d}",
                 "acc_index": next_acc[v], "acc_imsi": f"{ov['mcc']}{ov['mnc']}{ai:0{15 - len(ov['mcc']) - len(ov['mnc'])}d}",
                 "ip": f"{ov['ue_net']}.0.{ai + 1}"}
            if (visited is None or v == visited) and (home is None or h == home):
                out.append(r)
    return out


def cs_subscribers(op):
    o = OPERATORS[op]
    return [f"{o['cs_msisdn']}{i:02d}" for i in range(1, o["cs_users"] + 1)]


def pstn_numbers():
    return [f"{PSTN_PREFIX}{i:02d}" for i in range(1, PSTN_USERS + 1)]


def nf_map():
    """Address -> (operator, role, NF identifier of the dataset or None) for every lab address."""
    out = {}
    for op in OPERATORS:
        for r in roles(op):
            for seg, host, _ in r.ifaces:
                out[ip(op, seg, host)] = (op, r.name, NF_IDS.get(r.name))
    for r in SHARED:
        for _seg, host, _ in r.ifaces:
            out[f"{IPX_NET}.{host}"] = (None, r.name, NF_IDS.get(r.name))
    return out
