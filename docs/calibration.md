# Profiles and calibration

[Documentation](README.md) › Profiles and calibration

A **profile** holds the weights of a run: of the variants, of the scopes, groups and setups of the calls (also
separately for the calls with an anomaly), of the anomalies, and the share of the calls with an anomaly.

| Profile | Weights | Use |
|---|---|---|
| `uncalibrated` (default) | those of the catalogue, chosen without any reference corpus | a synthetic dataset independent of any operational one: transfer and generalisation tests of a classifier trained elsewhere |
| calibrated, e.g. `calibrated-sip-classifier` | fitted on the aggregate statistics of a reference corpus (`profiles/<name>.json`) | a synthetic dataset close in composition to the corpus: more data of the same kind, controlled variations of it |

```bash
./vonr generate --calls 1000                                        # uncalibrated
./vonr generate --calls 1000 --profile calibrated-sip-classifier    # calibrated
```

## How a profile is calibrated

[`scripts/calibrate.py`](../scripts/calibrate.py) reads a corpus in the format of the SIP-Classifier dataset (a CSV
with `Signaling Flow` and `Class`, or `Replaced Signalling Description` and `label`), kept outside the repository, and
uses only aggregate statistics of it. The profile never contains flows of the corpus.

1. **Features.** For a set of flows ([`imslab/features.py`](../py/imslab/features.py)), the share of the flows that
   cross each network function, that start at each network function (where the session enters the observed core),
   that contain each message identifier, each response code to INVITE, and their length (1-4, 5-15, 16-50, more than
   50 messages): 52 features, computed on the valid and on the anomalous flows of the corpus.
2. **Signatures.** The same features measured on runs of the lab: of the valid flows of every cell (variant, scope,
   group, setup) and of the anomalous flows of every anomaly. A cell with fewer than three flows is estimated from
   its variant and the effects of its scope, group and setup.
3. **Fit of the valid flows.** The weights of the variants, scopes, groups and setups whose mixture of signatures is
   closest to the valid flows of the corpus (least squares, weights non-negative and summing to one, a small pull
   towards the uncalibrated weights, `--reg`), fitted in turn until they settle.
4. **Fit of the anomalous flows.** The weights of the anomalies, and the scopes, groups and setups of the calls with
   an anomaly, fitted the same way on the anomalous flows of the corpus. The anomalies are fitted as shares of the
   anomalous flows and then turned into weights of the calls: an anomaly that splits the legs of a call gives two
   anomalous flows, one that often has no visible effect less than one.
5. **Share of the calls with an anomaly.** The one that gives the share of anomalous flows asked
   (`--anomalous-share`, default 0.25).
6. **Authenticated INVITEs.** The share of the calls from a P-CSCF whose INVITE the S-CSCF challenges (407) is taken
   from the corpus as it is, for the valid and for the anomalous flows: the generator draws it for the calls of a 5G
   caller in its home network (0.3 in the uncalibrated profile).
7. **Lawful interception.** The share of the calls with a lawful interception target among their parties (the ASLI
   stays in the session) is taken from the corpus the same way, and the generator draws it for every call with a 5G
   party; in the uncalibrated profile the targets (`generate --li-targets`) take part in the calls as any other
   subscriber. The calls with a target are left out of the signatures: the ASLI answers 500 to every call except
   those to a target, so a cell measured with or without them gives different flows, and the share comes from the
   corpus alone.
8. **Retransmissions.** When at most 1% of the flows of the corpus repeat a message right after itself (0.12% in the
   SIP-Classifier corpus: SIP over TCP, or probes that remove the retransmissions of UDP), the profile drops the
   retransmissions from its flows (`"retransmissions": "drop"`, see [Dataset](dataset.md#dataset)), and the runs of
   the signatures must be exported the same way: `calibrate` names those that are not, with the command that exports
   them again.

**Why the anomalies are measured twice.** The flows of an anomaly depend on the call it hits, and a calibrated mix of
the variants is far from the uniform one of the first measurements (`calibrated-sip-classifier` puts 44% of the calls
on `from-pstn`). Weighted by that mix, the signature of an anomaly measured on uniform calls rests on one or two of
its flows, and the fit picks the anomalies whose few flows happen to look like the corpus: it promises a distance that
a run does not keep. So, after the first fit, the anomalies are measured again on the calls of the profile
(`generate --uniform-anomalies`) and fitted again on those flows (`calibrate --anomaly-runs`). A signature that still
rests on few flows is pulled towards the plain mean of its flows (`SHRINK = 5`).

**What is not calibrated.** The balance of the classes: a corpus curated for validation has as many anomalous flows
as its curators collected (the SIP-Classifier dataset has 10,000 valid and 8,344 anomalous flows), not the
prevalence of the anomalies in an operational network. The share of anomalous flows of a run is a choice: the one of
the profile, or `generate --anomalies` (share of the calls).

## Calibrating a profile

```bash
# 1. the signatures: every variant and every anomaly with the same weight, about a thousand calls each
./vonr generate --calls 1200 --rate 50 --uniform --anomalies 0 --run sig-clean
./vonr generate --calls 1200 --rate 50 --uniform --anomalies 1 --run sig-anom

# 2. the first fit (for a corpus without retransmissions, first: ./vonr export sig-clean --retransmissions drop,
#    the same for sig-anom; the runs of a profile that drops them are exported that way already)
./vonr calibrate --dataset ~/data/sip_dataset.csv --name my-profile --runs sig-clean,sig-anom

# 3. the anomalies again, on the calls of the profile just fitted, and the final fit
./vonr generate --calls 1200 --rate 40 --profile my-profile --uniform-anomalies --anomalies 1 --run sig-anom-mix
./vonr calibrate --dataset ~/data/sip_dataset.csv --name my-profile --runs sig-clean,sig-anom \
    --anomaly-runs sig-anom-mix

# 4. the check: a run of the profile next to the corpus
./vonr generate --calls 1000 --profile my-profile --run check
./vonr calibrate --compare check --profile my-profile
```

`--compare` prints the features of the valid and anomalous flows of the run next to those of the corpus, and their
distances. The options: [Usage](usage.md#calibration).

The profile keeps, besides the weights, the features of the corpus next to those of the fitted mixture (the quality
of the fit, feature by feature), the runs of its signatures, and the share of the corpus flows that cross network
functions the lab does not have (`TSC`, `Undefined`).

The signatures belong to the lab that produced them: when a change of the lab alters what a variant or an anomaly
produces (its network functions, the calls an anomaly can hit, how a fault recognises its call), measure again and
calibrate on the new runs only (`--runs`), or the profile mixes the old behaviour with the new one.

## `calibrated-sip-classifier`

Calibrated on the SIP-Classifier corpus with the signatures of `sig-clean`, `sig-anom` and `sig-anom-mix` (the
procedure above), on the lab with SLEVOOSP and LBIMP. Distance from the corpus:

| | Valid flows | Anomalous flows |
|---|---|---|
| the fit | 0.13 | 1.02 |
| a run of 1000 calls (`check`) | 0.14 | 1.07 |
| for comparison: the fit on the uniform signatures only, in a run (an earlier version of the lab) | | 1.59 |

The run has 25.8% anomalous flows (the profile asks 25%). The profile drops the retransmissions: the corpus has almost
none, 23% of the anomalous flows of this run had them; the distances barely change, since the features record which
network functions and messages a flow has, not how many times. The corpus has no flow in which the ASLI stays in the
session, so the calls of the profile have no lawful interception target among their parties, and a run does not depend
on the targets drawn (`generate --li-targets`). The S-CSCF challenges the INVITE of 30% of the calls of a 5G caller in
its home network (27% of those with an anomaly), as in the corpus.

## What a calibration can and cannot match

The calibration matches the composition of the corpus (how often each kind of node, entry point, message and outcome
appears), not its sequences: the flows of a calibrated run are still those of the lab, with its network functions,
its routing and its timing. The distance left after the fit is what the lab cannot produce with any mix: network
functions or procedures of the operational networks that the lab does not model, or a different routing of the same
calls. For the SIP-Classifier corpus the largest gap is in the anomalous flows: almost half of them have at most 4
messages, a length that the anomalies of the lab (the network goes on with retransmissions, timeouts and error
responses) almost never produce.
