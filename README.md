# 5G-sip

[![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)

A Kathara lab of three mobile operators with 5G SA cores, IMS cores and roaming subscribers, which generates labelled
SIP-IMS signalling: calls between the operators, the PSTN and circuit-switched subscribers, with injected anomalies,
captured in the IMS cores and exported as signalling flows in the format of the SIP-Classifier dataset [1].

![Operators, inter-operator network and roaming](docs/img/topology.svg)

- **Three operators** (two national, one foreign), each with an Open5GS 5G core, a UERANSIM RAN with its UEs and an IMS
  core (OpenSIPS P/I/S-CSCF, PyHSS, RTPEngine), with application servers (MMTel, lawful interception, broadcast call
  control, announcements, emergency), BGCF/MGCF and MSC server, and an IBCF with topology hiding on an
  inter-operator network.
- **Roaming**: subscribers of one operator on the RAN of another, registered to their home IMS through the visited
  P-CSCF and ATCF (local breakout of the IMS traffic).
- **Realistic sessions**: IMS-AKA registration, GSMA IR.92 calls with preconditions, PRACK and UPDATE, iFC chains with
  DefaultHandling, communication diversion, barring, privacy, hold, PSTN and CS interworking, emergency calls.
- **Generator**: 35 call variants with their scope (one operator, two operators, roaming), group and session setup
  (with or without preconditions), and 47 anomalies of the network (faults, lost call state, freezes and restarts
  of network functions, broken links, DNS misconfiguration, faulty user equipments, transport), each call planned and
  reproducible from a seed.
- **Dataset**: the flows of the sessions between the IMS network functions (the identifiers of the network functions
  and messages of [1]), with labels (valid, anomalous, unknown) and metadata (variant, operators, roaming, anomaly).
- **Two profiles**: `uncalibrated` (weights independent of any corpus) or calibrated on the aggregate statistics of a
  reference corpus (`calibrated-sip-classifier`).

## Quick start

Requirements: Linux, Docker, [Kathara](https://www.kathara.org/), the `sctp` kernel module and about 4 GB of RAM for
the 96 devices. Step by step, from a clean host: [Installation](docs/installation.md).

```bash
GITLAB_TOKEN=<token> ./5g-sip images pull packages   # the images built by the GitLab CI (or: ./5g-sip images build)
./5g-sip start --wait                                # the lab, until every UE is registered
./5g-sip generate --calls 200 --rate 30              # a run: plan, captures, anomalies, dataset (--stop-lab: then stop)
./5g-sip runs                                        # the runs: calls and flows of their datasets
./5g-sip stop
make check                                           # the tests of the code
```

Every command and its options, and how to test the lab: [Usage and tests](docs/usage.md).

The dataset of a run is in `runs/<run>/dataset/`: `dataset.csv` (`Replaced Signalling Description,label`) and `dialogs.csv`
(the flows with their metadata). An example of a valid flow, a call between two subscribers of the same operator:

```
PCSCF,SCSCF,I:SCSCF,PCSCF,T:SCSCF,ASLI,I:ASLI,SCSCF,T:ASLI,SCSCF,I-500:SCSCF,ASLI,A:SCSCF,MTAS,I:MTAS,SCSCF,T:...
```

## Documentation

[docs/](docs/README.md): [installation](docs/installation.md), [usage and tests](docs/usage.md),
[architecture](docs/architecture.md), [IMS signalling](docs/signalling.md), [generator and dataset](docs/dataset.md),
[profiles and calibration](docs/calibration.md), [development](docs/development.md).

## Limitations

- The 5G access of the roamers is a subscription of the visited network: the roaming of the 5G core (SEPP, N32,
  home-routed sessions) is not modelled yet.
- The UEs register without IPsec sec-agree; the Gm interface is not part of the flows.
- The circuit-switched access, the PSTN and the PSAP are emulated at the SIP level; `TSC`, `SLEVOOSP` and `LBIMP` of
  [1] have no counterpart.
- The timing is that of a lab on one machine; the flows carry no times.
- A calibrated profile matches the composition of the reference corpus (network functions, entry points, messages,
  outcomes), not its sequences: the flows remain those of the lab.

## References

[1] A. Iacobelli, G. Franceschelli, L. Rinieri, M. Musolesi, M. Prandini, F. Callegati, "SIP-Classifier: Unsupervised
Classification of SIP-IMS Signaling With Transformer and Clustering", IEEE Transactions on Network and Service
Management, vol. 23, pp. 6434-6449, 2026, doi:[10.1109/TNSM.2026.3715301](https://doi.org/10.1109/TNSM.2026.3715301).

## License

GPL-3.0-or-later ([LICENSE](LICENSE), [NOTICE](NOTICE)).
