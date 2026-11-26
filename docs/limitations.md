# Limitations and to do

[Documentation](README.md) › Limitations and to do

What the lab does not model yet, how much it matters for the dataset, and what modelling it would take. The figures
of the corpus are those of the SIP-Classifier dataset [1] (10,000 valid, 8,344 anomalous and 10,000 unknown flows).

| Limitation | Effect on the dataset | To do |
|---|---|---|
| **No IPsec sec-agree.** The UEs register without the IPsec security associations of the Gm interface between a UE and its P-CSCF | none: Gm is not part of the flows, and the P-CSCF removes the `Security-*` headers before the core | sec-agree in the IMS client of the UEs (`py/nf/ue_agent.py`): `Security-Client`, `Security-Server` and `Security-Verify`, the keys of IMS-AKA, the security associations with `ip xfrm` in the UE device |
| **No TSC** (Tunneled Services Control Function, 3GPP TS 24.322): the entry point of the clients that reach the IMS through a tunnel (TLS) from restrictive access networks | 1,697 flows of the corpus cross it, all of them unknown: it does not enter the calibration. In the corpus it never talks to the P-CSCF, only to the I-CSCF (the calls of its clients) and to the S-CSCF (the calls towards them) | a TSC device per operator (tunnel server: configuration with an inner address, keepalive, release; SIP entry point of its clients), a tunnel mode of the UE client and a new kind of access; anomalies of the tunnel (drop, keepalive timeout, restart) |
| **LBIMP only in part** (Load Balancer). The lab has the LBIMP in front of the service platforms of an operator (the calls towards its service numbers, through the SLEVOOSP); not what Table I of [1] adds: the load reports of the S-CSCFs and the deregistration of the users of an overloaded one | none: the 130 flows of the corpus that cross LBIMP (all valid, all on calls that enter through SLEVOOSP) show only the calls the S-CSCF sends to it, which it answers (100, 180, 200) and usually ends | at least two S-CSCFs in an operator; their load reports to the LBIMP; network-initiated deregistration of part of the users of an overloaded S-CSCF (the UEs register again on the other one) |

[1] A. Iacobelli, G. Franceschelli, L. Rinieri, M. Musolesi, M. Prandini, F. Callegati, "SIP-Classifier: Unsupervised
Classification of SIP-IMS Signaling With Transformer and Clustering", IEEE TNSM, vol. 23, 2026,
doi:[10.1109/TNSM.2026.3715301](https://doi.org/10.1109/TNSM.2026.3715301).
