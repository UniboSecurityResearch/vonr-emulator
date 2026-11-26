# Architecture

[Documentation](README.md) › Architecture

The lab is a Kathara network of three mobile operators, an inter-operator network and a PSTN. Its single description is
[`py/topology.py`](../py/topology.py): `scripts/genlab.py` writes `lab/lab.conf`, one startup per
device and the parameters of every operator (`lab/shared/env/*.env`) from it; `docs/diagrams.py` draws the
diagrams of these pages from it too (`make lab`).

![Operators, inter-operator network and roaming](img/topology.svg)

## Operators

| Operator | PLMN | IMS domain | MSISDNs | CS subscribers | Networks | UE pool |
|---|---|---|---|---|---|---|
| A | 001/01 | `ims.mnc001.mcc001.3gppnetwork.org` | `39310000000NN` | `39319000000NN` | `10.10.0.0/16` | `10.11.0.0/24` |
| B | 001/02 | `ims.mnc002.mcc001.3gppnetwork.org` | `39320000000NN` | `39329000000NN` | `10.20.0.0/16` | `10.21.0.0/24` |
| C (foreign) | 999/70 | `ims.mnc070.mcc999.3gppnetwork.org` | `4477009000NN` | `4477009009NN` | `10.30.0.0/16` | `10.31.0.0/24` |

The PSTN numbers are `390510000NN` and the emergency number is `112`. The subscribers of the other service provider
are `390690000NN`; the service numbers of A and B are `3931080000NN` and `3932080000NN`.

Every operator has these devices (`<op>_<role>`):

| Plane | Devices | Notes |
|---|---|---|
| 5G core | `nrf scp ausf udm udr pcf bsf nssf smf amf upf sepp mongo` | Open5GS, one network function per device; the SEPP on the inter-operator network too (N32, 5G roaming) |
| RAN | `gnb ue` | UERANSIM: the gNB and one process with the UEs of the operator (6, 6, 4) |
| IMS | `pcscf icscf scscf hss mysql dns rtpengine` | OpenSIPS CSCFs, PyHSS, RTPEngine (media anchored by the P-CSCF, with the media watchdog: the RTP inactivity timer of the P-CSCF) |
| Services | `mtas asli bccas mrf ecscf` | Python application servers (MMTel, lawful interception, broadcast call control, announcements, emergency) |
| Gateways | `gtw msc` | BGCF/MGCF towards the PSTN, MSC server of the circuit-switched subscribers |
| Border | `ibcf atcf router` | IBCF with topology hiding, ATCF of the roamers, core router |
| Roaming | `roam` | UEs of the subscribers of other operators attached here (only in the visited networks) |
| Other providers | `slevoosp lbimp svcp` | only A and B: SLEVOOSP, the interconnection with the other service providers; LBIMP, the load balancer in front of the service platforms (`svcp`, three instances) of the service numbers |

Shared devices on the inter-operator network:

| Device | Address | Role |
|---|---|---|
| `pstn` | `.250` | the fixed-line subscribers and the PSAP, behind the gateways (MGCF) of the operators |
| `osp` | `.251` | the OSP clearinghouse (ETSI TS 101 321): authorisation and usage of the calls between the providers, on HTTP port 1080 |
| `provider` | `.252` | another service provider: its subscribers, behind the SLEVOOSPs |

## Collision domains

| Domain | Subnet | Members |
|---|---|---|
| `<op>_radio` | `.1.0/24` | gNB, UEs, roaming UEs (UERANSIM radio link simulation) |
| `<op>_ran` | `.2.0/24` | gNB, AMF (N2), UPF (N3) |
| `<op>_sbi` | `.3.0/24` | 5G core network functions, MongoDB, router |
| `<op>_n4` | `.4.0/24` | SMF and UPF |
| `<op>_n6` | `.5.0/24` | UPF and router |
| `<op>_ims` | `.6.0/24` | IMS core, application servers, gateways, IBCF, router |
| `ipx` | `10.250.0.0/24` | routers (`.10 .20 .30`), IBCFs (`.11 .21 .31`), SEPPs (`.12 .22 .32`), PSTN (`.250`), clearinghouse (`.251`), other provider (`.252`) |

The routers reach, across `ipx`, only the IMS segments of the other operators (the media between their RTPEngines and
the gateways), their RAN segments (N9 between the UPFs, the home-routed sessions of the roamers) and the PSTN: the 5G
cores and the UE pools stay private to each operator. SIP between the operators passes only through the IBCFs, the
service-based interfaces between their 5G cores only through the SEPPs (N32).

## Network functions in the flows

The exported flows name the network functions with the identifiers of Table I of the SIP-Classifier paper [1]:

| Identifier | Lab device | Role |
|---|---|---|
| `PCSCF` `ICSCF` `SCSCF` | `pcscf icscf scscf` | OpenSIPS (configurations from docker_open5gs and 5G-MCPTT) |
| `MTAS` | `mtas` | MMTel services (TS 24.173): barring, OIR, ACR, communication diversion with 181 and History-Info |
| `ASLI` | `asli` | lawful interception: 500 for the users that are not targets (the S-CSCF continues), a B2BUA for the targets |
| `BCCAS` | `bccas` | broadcast call control of a group of users: a B2BUA for the calls in the group, 500 otherwise; conference focus |
| `OPBMRF` | `mrf` | announcements as early media |
| `GTW` | `gtw` | BGCF and MGCF towards the PSTN emulator |
| `MSC` | `msc` | the circuit-switched subscribers of the operator |
| `IBCF` | `ibcf` | border towards the other operators, THIG |
| `ATCF` | `atcf` | anchor of the roamers in the visited network |
| `ECSCF` | `ecscf` | emergency sessions towards the PSAP |
| `SLEVOOSP` | `slevoosp` | interconnection with the other service providers: authorisation and settlement of their calls by OSP |
| `LBIMP` | `lbimp` | load balancer in front of the service platforms of the operator |

`TSC` of the paper has no counterpart in the lab ([Limitations and to do](limitations.md)); an address that is not a
network function of the lab would be `Undefined`. The UEs, the PSTN emulator, the other provider, the clearinghouse,
the service platforms and the 5G core never appear in the flows: the probes of the operational networks are in the
IMS cores.

The devices run on nine Docker images, one per kind of software: [Images](images.md).

[1] A. Iacobelli, G. Franceschelli, L. Rinieri, M. Musolesi, M. Prandini, F. Callegati, "SIP-Classifier: Unsupervised
Classification of SIP-IMS Signaling With Transformer and Clustering", IEEE TNSM, vol. 23, 2026,
doi:10.1109/TNSM.2026.3715301.
