# Profiles and calibration

[Documentation](README.md) › Profiles and calibration

The weights of the variants, of the scopes, groups and setups of the calls (also separately for the calls with an
anomaly), of the anomalies, and the share of the calls with an anomaly, form a **profile**. Two kinds of profiles serve two uses of the lab:

| Profile | Weights | Use |
|---|---|---|
| `uncalibrated` (default) | those of the catalogue, chosen without any reference corpus | a synthetic dataset independent of any operational one: transfer and generalisation tests of a classifier trained elsewhere |
| calibrated, e.g. `calibrated-sip-classifier` | fitted on the aggregate statistics of a reference corpus (`profiles/<name>.json`) | a synthetic dataset close in composition to the corpus: more data of the same kind, controlled variations of it |

```bash
./5g-sip generate --calls 1000                                        # uncalibrated
./5g-sip generate --calls 1000 --profile calibrated-sip-classifier    # calibrated
```

## How a profile is calibrated

[`scripts/calibrate.py`](../scripts/calibrate.py) reads a corpus in the format of the SIP-Classifier dataset (a CSV with
`Signaling Flow` and `Class`, or `Replaced Signalling Description` and `label`), kept outside the repository, and uses
only aggregate statistics of it:

1. the **features** of a set of flows ([`imslab/features.py`](../py/imslab/features.py)): the share of the
   flows that cross each network function, that start at each network function (where the session enters the
   observed core: a P-CSCF, the GTW, the IBCF...), that contain each message identifier (181, 182, 183, INFO, UPDATE,
   PRACK, CANCEL, BYE, REFER, NOTIFY, SUBSCRIBE...), each response code to INVITE, and their length (1-4, 5-15, 16-50,
   more than 50 messages); 52 features, computed on the valid and on the anomalous flows of the corpus;
2. the **signatures** of the lab: the same features of the valid flows of every cell (variant, scope, group, setup)
   and of the anomalous flows of every anomaly, measured on the runs already exported (first
   `generate --uniform --anomalies 0` and `generate --uniform --anomalies 1`, about a thousand calls each); a cell with
   fewer than three flows is estimated from its variant and the main effects of its scope, group and setup on that
   variant;
3. the **fit of the valid flows**: the weights of the variants, scopes, groups and setups, each non-negative and
   summing to one, whose mixture of cell signatures is closest to the features of the valid flows of the corpus
   (least squares, with a small pull towards the uncalibrated weights, `--reg`); the four sets of weights are fitted
   in turn until they settle;
4. the **fit of the anomalous flows**: the weights of the anomalies and the scopes, groups and setups of the calls
   with an anomaly (an operational corpus may concentrate its anomalies on some kinds of calls), fitted in the same
   way; the signature of an anomaly is measured on its flows weighted by the fitted mix of the variants, plus the
   main effects of the scope, group and setup of the calls it can hit (as the generator draws them: the anomaly
   first, then a call it can hit). Two details keep the fit honest about what a run will produce:
   - the anomalies are fitted as **shares of the anomalous flows** and then turned into weights of the calls with
     the anomalous flows that each anomaly gives per call: one that splits the legs of a call gives two, one that
     often has no visible effect gives less than one, and a run weighs them so;
   - the flows of an anomaly depend on the call it hits, and the calibrated mix of the variants is far from the
     uniform one of the measurements (`calibrated-sip-classifier` puts 41% of the calls on `from-pstn-callee-hangup`
     and most of the rest on calls to the PSTN): measured on uniform calls, the signature of an anomaly weighted by
     the fitted mix rests on one or two of its flows, and the fit chooses the anomalies whose few flows happen to
     look like the corpus. So the anomalies are **measured again on the calls of the profile**
     (`generate --profile NAME --uniform-anomalies --anomalies 1`) and fitted again on those flows
     (`--anomaly-runs`): the mix of the variants is then the one of the measurement and the signature of an anomaly
     rests on all its flows (pulled towards their plain mean by `SHRINK / (effective flows + SHRINK)`,
     `SHRINK = 5`, when the weights still rest on a few flows);
5. the **share of the calls with an anomaly**: the one that gives the share of anomalous flows asked
   (`--anomalous-share`, default 0.25), given how many anomalous flows an anomaly gives per call in the lab (more
   than one when the legs are split) and how often it has no visible effect.

The balance of the classes of the corpus is not calibrated: a corpus curated for validation has as many anomalous
flows as its curators collected (the SIP-Classifier dataset has 10,000 valid and 8,344 anomalous flows), not the
prevalence of the anomalies in an operational network, where they are a small part of the traffic. The calibration
takes from the corpus what each class looks like, and the share of anomalous flows of a run is a choice: the one of
the profile (`--anomalous-share` of the calibration) or `generate --anomalies` (share of the calls).

The profile keeps the weights, the share of the anomalous calls, the features of the corpus next to those of the
fitted mixture (the quality of the fit, feature by feature), the runs that gave the signatures, and the share of the
corpus flows that cross network functions the lab does not have (`TSC`, `SLEVOOSP`, `LBIMP`, `Undefined`). It never
contains flows of the corpus.

```bash
./5g-sip calibrate --dataset ~/data/sip_dataset.csv --name calibrated-sip-classifier
./5g-sip calibrate --compare <run> --profile calibrated-sip-classifier    # a run next to the corpus of the profile
```

The comparison prints the features of the valid and anomalous flows of a run next to those of the corpus, and their
distances: the check of a calibrated run.

The signatures are those of the runs a profile was fitted on: when the lab changes what a variant or an anomaly
produces (its network functions, the calls an anomaly can hit, how a fault recognises its call), measure again and
calibrate on the new runs only (`--runs`), or the profile mixes the old behaviour with the new one.

```bash
./5g-sip generate --calls 1200 --rate 50 --uniform --anomalies 0 --run sig5-clean
./5g-sip generate --calls 1200 --rate 50 --uniform --anomalies 1 --run sig5-anom
./5g-sip calibrate --dataset ~/data/sip_dataset.csv --name calibrated-sip-classifier --runs sig5-clean,sig5-anom
# the anomalies again, on the calls of the profile just fitted
./5g-sip generate --calls 1200 --rate 40 --profile calibrated-sip-classifier --uniform-anomalies --anomalies 1 \
    --run sig6-anom-mix
./5g-sip calibrate --dataset ~/data/sip_dataset.csv --name calibrated-sip-classifier --runs sig5-clean,sig5-anom \
    --anomaly-runs sig6-anom-mix
```

The second stage is what makes the fit of the anomalous flows hold in a run. With the signatures of the uniform
calls the fit promised a distance of 0.86 from the anomalous flows of the corpus and a run of 1000 calls gave 1.59
(1.24 with the weights fitted before the change to shares of the flows); with the signatures of `sig6-anom-mix` the
fit gives 1.07 and the run 1.09. The same signatures predict the anomalous flows of the earlier run (given its own
anomalies) at a distance of 0.23, against 0.91 for those of the uniform calls.

The valid flows of a run vary more than the fit says (0.21 for the fit, 0.30 to 0.38 in runs of 1000 calls with the
same weights): the ASLI answers 500 to the INVITE of every call except those of the lawful interception targets (one
per operator, drawn in every run, `generate --li-targets`), and with the calibrated mix the share of the calls to a
target goes from 13% to 30% depending on the subscriber drawn.

## What a calibration can and cannot match

The calibration matches the composition of the corpus (how often each kind of node, entry point, message and outcome
appears), not its sequences: the flows of a calibrated run are still those of the lab, with its network functions,
its routing and its timing. The distance that remains after the fit measures what the lab cannot produce with any mix
of its variants, scopes, groups and anomalies: network functions or procedures of the operational networks that the
lab does not model, or a different routing of the same calls. For the SIP-Classifier corpus the largest gap is in the
anomalous flows: almost half of them have at most 4 messages, a length that the anomalies of the network of the lab
(faults, failures, links, misconfigurations: the network goes on with retransmissions, timeouts and error responses)
almost never produce.
