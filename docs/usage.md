# Usage

[Documentation](README.md) › Usage

Every command of the lab and its options. The lab must be installed first ([Installation](installation.md)); the
tests are in [Tests](testing.md).

## The command line

`./vonr` runs on the host and calls the scripts of `scripts/` and `images/`; `./vonr help` lists the commands.

| Command | What it does |
|---|---|
| `start [--wait]` | starts the lab (`kathara lstart`); `--wait`: until every network function is up and every UE is registered |
| `stop` | stops the lab (`kathara lclean` of this lab only) |
| `status` | the network functions, the NG Setup of the gNBs and the IMS registrations of every operator |
| `generate [options]` | a run: plan, calls, captures, anomalies, dataset ([Runs](#runs-of-the-generator)) |
| `runs` | the runs that are over, with the calls of their plan and the flows of their dataset by label |
| `export <run> [options]` | the dataset of a run again ([Export](#export)) |
| `calibrate [options]` | a calibrated profile, or a run next to the corpus of a profile ([Calibration](#calibration)) |
| `connect <device>` | a shell in a device (`a_pcscf`, `b_ue`, `pstn`...) |
| `restart <role...>` | restarts network functions after a change of their code or configuration ([Development](development.md)) |
| `lab` | `lab/lab.conf`, the startups, the device folders and the diagrams again from `py/topology.py` |
| `images build\|pull [...]` | the Docker images of the lab ([Images](#images)) |
| `check` | the checks of the code (`make check`, [Tests](testing.md)) |

## The lab

```bash
./vonr start --wait      # 107 devices; returns when everything is up (about 2-3 minutes), then prints the state
./vonr status            # the state again: [OK]/[KO] per network function, gNB and UE device; exit code 1 on a [KO]
./vonr connect a_scscf   # a shell in a device (logs in /var/log/, e.g. /var/log/nr-ue.log in <op>_ue)
./vonr stop
```

`start` refuses to start when the files of `lab/` are older than `py/topology.py` (`./vonr lab` writes them
again). The idle lab takes about 4 GB of RAM and some CPU: stop it when it is not needed, or let a run stop it
(`--stop-lab`).

## Runs of the generator

A run plans the calls, starts the captures in the IMS cores, publishes the run to the devices, injects the anomalies,
waits for the last call and exports the dataset. It needs a running lab and lasts about `calls / rate` minutes plus
the last call: 1000 calls at 30 per minute take about 35 minutes. While it runs it is in `lab/shared/runs/<run>/`; at
the end it moves to `runs/<run>/`. Ctrl-C (or SIGTERM) stops a run cleanly: the anomalies of the network are reverted,
the faults cleared, the captures stopped, and the devices drop the calls of its plan still to come; what it captured
stays in `lab/shared/runs/<run>/`, not exported (`rm -rf` it, or `./vonr export` it).

```bash
./vonr generate --calls 200 --rate 30                                    # uncalibrated profile, 30% with an anomaly
./vonr generate --calls 500 --profile calibrated-sip-classifier          # weights calibrated on a reference corpus
./vonr generate --calls 1000 --rate 30 --seed 42 --run big --stop-lab    # reproducible, named, then stop the lab
```

| Option | Default | Meaning |
|---|---|---|
| `--calls N` | 100 | number of calls |
| `--rate R` | 20 | calls per minute (Poisson arrivals) |
| `--anomalies P` | 0.3, or that of the profile | share of the calls with an anomaly: 0 for a clean run, 1 for every call |
| `--profile NAME` | `uncalibrated` | weights of the variants and anomalies: `uncalibrated` (the catalogue) or a profile of `profiles/` ([Profiles and calibration](calibration.md)) |
| `--uniform` | | every variant, scope, group, setup and anomaly with the same weight (the measurements of a calibration) |
| `--uniform-anomalies` | | the variants, scopes, groups and setups of `--profile`, every anomaly with the same weight (the measurement of the anomalies on the calls of a calibrated profile) |
| `--only V,...` | all | only these variants (names of [the catalogue](dataset.md#variants), e.g. `basic,cfu,to-pstn`) |
| `--only-anomalies A,...` | all | only these anomalies (names of [the catalogue](dataset.md#anomalies), e.g. `mtas-500,ibcf-403`) |
| `--seed S` | random, printed | seed of the plan: the same seed and options give the same plan |
| `--run NAME` | `run-<date>-<time>` | name of the run; it must not exist in `runs/` |
| `--li-targets N` | 1 | lawful interception targets per operator, drawn in every run; with a calibrated profile the share of the calls with a target is that of its corpus (none for `calibrated-sip-classifier`), otherwise the targets take part in the calls as any other subscriber |
| `--latency CORE[,IPX]` | none | one-way delay in milliseconds (10% jitter) on the interfaces of the IMS network functions and on the inter-operator network (IPX: the same as CORE when missing), e.g. `2,20`; without it the latency is that of a lab on one machine (under a millisecond) |
| `--plan-only` | | writes the plan (`lab/shared/runs/<run>/plan.json`) and stops, without calls |
| `--no-export` | | the run without the export of its dataset (later: `./vonr export <run>`) |
| `--stop-lab` | | stops the lab when the run is over, also after an error |

The names of the variants and of the anomalies are in [Generator and dataset](dataset.md), or:

```bash
python3 -c 'import sys; sys.path.insert(0, "py"); from imslab import catalog; print(*catalog.VARIANTS)'
python3 -c 'import sys; sys.path.insert(0, "py"); from imslab import catalog; print(*catalog.ANOMALIES)'
```

A run writes into `runs/<run>/`:

| Path | Content |
|---|---|
| `plan.json` | the plan: options, seed, calls with their variant, operators, anomaly and timing |
| `plan/<device>.json` | the plan of each user agent |
| `pcap/<device>.pcap` | the captures of the IMS network functions |
| `events/<device>.jsonl` | the events of the devices (calls, faults applied) |
| `dataset/dataset.csv`, `dataset/dialogs.csv` | the dataset ([Dataset](dataset.md#dataset)) |

### Export

`generate` exports the dataset at the end of the run; `export` does it again, for example after a change of the
exporter:

| Option | Meaning |
|---|---|
| `<run>` | a run of `runs/` (or of `lab/shared/runs/` while it is in progress), or its path |
| `--out DIR` | write the dataset into `DIR` instead of `<run>/dataset/` |
| `--strict` | a flow with an anomaly that had no visible effect is unknown (2) instead of valid |
| `--no-history` | the reference flows of the clean calls from this run only, not from the other runs |
| `--retransmissions keep\|drop` | the messages sent again over UDP in the flows; default: that of the profile of the run (`drop` for `calibrated-sip-classifier`), otherwise `keep` ([Dataset](dataset.md#dataset)) |

### Calibration

`calibrate` fits a profile on a reference corpus, or compares a run with the corpus of a profile. The procedure, in
two stages: [Calibrating a profile](calibration.md#calibrating-a-profile).

```bash
./vonr calibrate --dataset ~/data/corpus.csv --name my-profile --runs sig-clean,sig-anom --anomaly-runs sig-anom-mix
./vonr calibrate --compare check --profile my-profile
```

| Option | Default | Meaning |
|---|---|---|
| `--dataset PATH` | | CSV of the reference corpus (flows and labels), kept outside the repository |
| `--name NAME` | `calibrated-sip-classifier` | name of the profile written |
| `--runs RUN,...` | every exported run | runs whose flows measure the variants and anomalies |
| `--anomaly-runs RUN,...` | `--runs` | runs whose flows measure the anomalies (a run of `generate --uniform-anomalies`) |
| `--reg X` | 0.05 | pull towards the weights of the uncalibrated profile |
| `--anomalous-share X` | 0.25 | share of anomalous flows the profile aims at |
| `--compare RUN` | | compares the flows of a run with the corpus of `--profile` |
| `--profile NAME` | `calibrated-sip-classifier` | the profile of `--compare` |

## Images

What the images contain, how to download or build them: [Images](images.md).

| Command | Options |
|---|---|
| `images build [image...]` | `--no-cache`, `--pull` (updated base images), `-k` (go on after an error), `-l` (list) |
| `images pull [image...]` | downloads the published images for the architecture of the machine ([Images](images.md#downloading-them)); `-t TAG`, `--repo REPO` (another registry) |
| `images push [image...]` | publishes the images built here for amd64 and arm64 ([Images](images.md#publishing-them)); `-t TAG`, `--repo REPO`, `--platform LIST` |

No image names: all nine.
