# VoNR Emulator

[![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)

A Kathara lab of three mobile operators with 5G SA cores, IMS cores and roaming subscribers, which generates labelled
SIP-IMS signalling of Voice over NR (VoNR): calls between the operators, the PSTN and circuit-switched subscribers,
with injected anomalies, captured in the IMS cores and exported as signalling flows in the format of the
SIP-Classifier dataset [1].

![Operators, inter-operator network and roaming](docs/img/topology.svg)

- **Three operators** (two national, one foreign), each with an Open5GS 5G core, a UERANSIM RAN with its UEs and an IMS
  core (OpenSIPS P/I/S-CSCF, PyHSS, RTPEngine), with application servers (MMTel, lawful interception, broadcast call
  control, announcements, emergency), BGCF/MGCF and MSC server, and an IBCF with topology hiding on an
  inter-operator network.
- **Another service provider**: transit calls from the PSTN towards its subscribers and its calls towards the service
  numbers of the operators, through their SLEVOOSP, authorised and settled by an OSP clearinghouse (ETSI TS 101 321);
  the service platforms of an operator behind its load balancer (LBIMP).
- **Roaming**: subscribers of one operator on the RAN of another with the USIM of their home operator, authenticated
  by it through the SEPPs (N32), with a local breakout session (visited P-CSCF and ATCF) or a home-routed one (N9
  between the UPFs, the P-CSCF of the home network).
- **Realistic sessions**: IMS-AKA registration, SIP digest authentication of the INVITEs of some subscribers (407),
  GSMA IR.92 calls with preconditions, PRACK and UPDATE, iFC chains with DefaultHandling, communication diversion, barring, privacy, hold, PSTN and CS interworking, emergency calls.
- **Generator**: 40 call variants with their scope (one operator, two operators, roaming), group and session setup
  (with or without preconditions), and 51 anomalies of the network (faults, lost call state, freezes and restarts
  of network functions, broken links, DNS misconfiguration, faulty user equipments, transport), each call planned and
  reproducible from a seed.
- **Dataset**: the flows of the sessions between the IMS network functions (the identifiers of the network functions
  and messages of [1]), with labels (valid, anomalous, unknown) and metadata (variant, operators, roaming, anomaly).
- **Two profiles**: `uncalibrated` (weights independent of any corpus) or calibrated on the aggregate statistics of a
  reference corpus (`calibrated-sip-classifier`).

## Quick start

On Linux with Docker, [Kathara](https://www.kathara.org/), the `sctp` kernel module and about 4 GB of RAM
([Installation](docs/installation.md), step by step from a clean host):

```bash
./vonr images pull                                     # the nine images (or: ./vonr images build)
./vonr start --wait                                    # the lab, until every UE is registered
./vonr generate --calls 200 --rate 30                  # a run: calls, anomalies, captures, dataset
./vonr runs                                            # the runs, with their flows by label
./vonr stop
```

The dataset of a run is in `runs/<run>/dataset/`: `dataset.csv` (`Replaced Signalling Description,label`) and `dialogs.csv`
(the flows with their metadata). An example of a valid flow, a call between two subscribers of the same operator:

```
PCSCF,SCSCF,I:SCSCF,PCSCF,T:SCSCF,ASLI,I:ASLI,SCSCF,T:ASLI,SCSCF,I-500:SCSCF,ASLI,A:SCSCF,MTAS,I:MTAS,SCSCF,T:...
```

## Documentation

| | |
|---|---|
| [Installation](docs/installation.md) | from a clean host to the first dataset |
| [Usage](docs/usage.md) | every command and its options |
| [Tests](docs/testing.md) | the tests of the code and of the lab |
| [Generator and dataset](docs/dataset.md) | variants, anomalies, what a run writes, flows and labels |
| [Profiles and calibration](docs/calibration.md) | uncalibrated and calibrated profiles, how a profile is calibrated |
| [Architecture](docs/architecture.md) | operators, devices, networks, network functions in the flows |
| [IMS signalling](docs/signalling.md) | registration, sessions, between operators, roaming, services |
| [Images](docs/images.md) | the nine Docker images: content, download, build |
| [Development](docs/development.md) | layout of the repository, changing the lab, adding a variant or an anomaly |
| [Limitations and to do](docs/limitations.md) | what the lab does not model yet |

## Limitations

What the lab does not model yet, and what it would take: [Limitations and to do](docs/limitations.md).

## References

[1] A. Iacobelli, G. Franceschelli, L. Rinieri, M. Musolesi, M. Prandini, F. Callegati, "SIP-Classifier: Unsupervised
Classification of SIP-IMS Signaling With Transformer and Clustering", IEEE Transactions on Network and Service
Management, vol. 23, pp. 6434-6449, 2026, doi:[10.1109/TNSM.2026.3715301](https://doi.org/10.1109/TNSM.2026.3715301).

## License

GPL-3.0-or-later ([LICENSE](LICENSE), [NOTICE](NOTICE)).
