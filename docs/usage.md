# Usage and tests

[Documentation](README.md) › Usage and tests

Every command of the lab and its options, the runs of the generator, and the tests: those of the code
(`make check`) and those of the running lab. The lab must be installed first ([Installation](installation.md)).

## The command line

`./5g-sip` runs on the host and calls the scripts of `scripts/` and `images/`; `./5g-sip help` lists the commands.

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
| `check` | the development checks (`make check`, [Tests of the code](#tests-of-the-code)) |

## The lab

```bash
./5g-sip start --wait      # 96 devices; returns when everything is up (about 2-3 minutes), then prints the state
./5g-sip status            # the state again: [OK]/[KO] per network function, gNB and UE device; exit code 1 on a [KO]
./5g-sip connect a_scscf   # a shell in a device (logs in /var/log/, e.g. /var/log/nr-ue.log in <op>_ue)
./5g-sip stop
```

`start` refuses to start when the files of `lab/` are older than `py/topology.py` (`./5g-sip lab` writes them
again). The idle lab takes about 4 GB of RAM and some CPU: stop it when it is not needed, or let a run stop it
(`--stop-lab`).

## Runs of the generator

A run plans the calls, starts the captures in the IMS cores, publishes the run to the devices, injects the anomalies,
waits for the last call and exports the dataset. It needs a running lab and lasts about `calls / rate` minutes plus
the last call: 1000 calls at 30 per minute take about 35 minutes. While it runs it is in `lab/shared/runs/<run>/`; at
the end it moves to `runs/<run>/`.

```bash
./5g-sip generate --calls 200 --rate 30                                    # uncalibrated profile, 30% with an anomaly
./5g-sip generate --calls 500 --profile calibrated-sip-classifier          # weights calibrated on a reference corpus
./5g-sip generate --calls 1000 --rate 30 --seed 42 --run big --stop-lab    # reproducible, named, then stop the lab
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
| `--li-targets N` | 1 | lawful interception targets per operator |
| `--plan-only` | | writes the plan (`lab/shared/runs/<run>/plan.json`) and stops, without calls |
| `--no-export` | | the run without the export of its dataset (later: `./5g-sip export <run>`) |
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

### Calibration

```bash
./5g-sip generate --calls 1000 --uniform --anomalies 0 --run measure-clean       # the measurements
./5g-sip generate --calls 1000 --uniform --anomalies 1 --run measure-anomalous
./5g-sip calibrate --dataset ~/data/corpus.csv --name my-profile \
    --runs measure-clean,measure-anomalous                                       # profiles/my-profile.json
./5g-sip generate --calls 1200 --profile my-profile --uniform-anomalies --anomalies 1 --run measure-anomalous-mix
./5g-sip calibrate --dataset ~/data/corpus.csv --name my-profile \
    --runs measure-clean,measure-anomalous --anomaly-runs measure-anomalous-mix    # the anomalies again
./5g-sip calibrate --compare <run> --profile my-profile                          # a run next to the corpus
```

The second stage measures the anomalies again on the calls of the profile (its mix of variants), and fits them on
those flows: [why](calibration.md#how-a-profile-is-calibrated).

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

How a calibration works and what it can match: [Profiles and calibration](calibration.md).

## Images

| Command | Options |
|---|---|
| `images build [image...]` | `--no-cache`, `--pull` (updated base images), `-k` (go on after an error), `--save DIR` (also `DIR/<image>.tar.gz`), `--push REPO` and `--push-tag TAG` (also push them), `-l` (list) |
| `images pull packages [image...]` | `-t TAG`, `--gitlab URL`, `--project group/name`, `--cacert FILE`, `-k`; needs `GITLAB_TOKEN` |
| `images pull registry REPO [image...]` | `-t TAG`; needs `docker login` to the registry |

No image names: all nine. See [Installation](installation.md#3-the-images) and
[The GitLab CI and the images](development.md#the-gitlab-ci-and-the-images).

## Tests of the code

The checks of the repository: shellcheck on the shell scripts, ruff on the Python code, the pytest tests, and the
generated files (`lab/`, the diagrams of `docs/img/`) up to date with `py/topology.py`. They do not need the lab.

```bash
make check                       # all of them, in the image of tools/devtools (built the first time)
make check CHECKS="tests"        # only some: shell, python, tests, lab
tools/check.sh                   # the same without Docker (shellcheck, ruff, pytest and cryptography installed)
tools/check.sh python tests
```

The GitLab CI runs `tools/check.sh` on every push (job `checks`). Single tests, with the options of pytest, in a
shell of the devtools image:

```bash
make shell                                        # the repository on /src
pytest tests/test_sip.py                          # one file
pytest -k transactions                            # the tests whose name matches
pytest -x --tb=long                               # stop at the first failure, full tracebacks
```

| File | What it tests |
|---|---|
| `tests/test_aka.py` | IMS-AKA: Milenage (test set 1 of TS 35.207) and the AKAv1-MD5 digest |
| `tests/test_sip.py` | SIP messages, transactions and retransmissions, dialogs, the matching of the plan, SDP |
| `tests/test_flows.py` | the flows of the dataset: message identifiers, sessions, pcap reading, features, calibration fit, windows of the network anomalies |
| `tests/test_topology.py` | the description of the lab: unique addresses, roamers, generated files up to date, catalogue, scopes and groups |

## Tests of the lab

The tests of the code do not start the lab. To test the lab itself, after an installation, a change of the
images, of `nf/`, of `roles/` or of the network functions:

```bash
./5g-sip start --wait                                                    # only [OK] lines
./5g-sip generate --calls 20 --rate 30 --seed 1 --run smoke --stop-lab   # about two minutes
./5g-sip runs                                                            # smoke: as many flows as calls (20)
rm -rf runs/smoke                                                        # a test run is not a dataset
```

A working lab gives one flow per call and, usually, no unknown flow (2): a clean call that did not end as its
variant expects. Fewer flows than calls mean calls that never started (a UE without its registration: see
`./5g-sip status` and [Troubleshooting](installation.md#troubleshooting)); unknown flows mean something the generator
did not inject (the events of the run, `runs/<run>/events/`, and the logs of the devices tell what).

A variant or an anomaly on its own, for example after changing it in the catalogue:

```bash
./5g-sip generate --calls 10 --only cfu --anomalies 0 --run test-cfu                    # 10 valid flows
./5g-sip generate --calls 10 --only-anomalies mtas-500 --anomalies 1 --run test-500     # 10 anomalous flows
```

Every fault of a network function should act on its call: `faults_applied` in `dialogs.csv` counts the messages it
acted on, and 0 means that the call never reached it as planned (with `--anomalies 1` and the process anomalies, a
network function frozen by the window of another call can hold the call back). A flow with an anomaly is valid
(unknown with `export --strict`) when the anomaly had no visible effect: its signalling is the one of a clean call
([Labels](dataset.md#labels)). All the faults of the network functions at once:

```bash
./5g-sip generate --calls 180 --rate 30 --uniform --anomalies 1 --run test-faults \
    --only-anomalies $(python3 -c 'import sys; sys.path.insert(0, "py"); from imslab import catalog; print(",".join(a for a, x in catalog.ANOMALIES.items() if x["where"] == "nf"))')
```
