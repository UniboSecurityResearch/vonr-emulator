# 5G-roaming

Multi-operator 5G SA + IMS lab for Kathara that generates labelled SIP-IMS signalling: every operator has its own
5G core (Open5GS), RAN (UERANSIM) and IMS core (OpenSIPS, PyHSS) with application servers, gateways and an IBCF;
a traffic generator places calls between operators, the PSTN and circuit-switched subscribers, injects anomalies
and exports the signalling flows seen in the IMS cores, with their labels, in the format of the SIP-Classifier
dataset.

Work in progress: the documentation follows.

```bash
python3 scripts/genlab.py                       # lab/lab.conf and the startups from lab/shared/py/topology.py
kathara lstart -d lab --noterminals             # the images of the 5G-MCPTT repository must be on the machine
./scripts/generate.py --calls 100 --rate 20     # a run: plan, captures, anomalies, dataset
```

The dataset of a run is in `lab/shared/runs/<run>/dataset/`: `dataset.csv` (Signaling Flow, Class) and
`dialogs.csv` (the flows with their metadata).
