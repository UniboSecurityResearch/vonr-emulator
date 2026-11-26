# Tests

[Documentation](README.md) › Tests

Two kinds of tests: those of the code, which do not need the lab, and those of the running lab.

## Tests of the code

`make check` runs every check of the repository in the image of `tools/devtools` (built the first time, so only
Docker is needed on the host):

| Check | What |
|---|---|
| `shell` | shellcheck on the shell scripts |
| `python` | ruff on the Python code |
| `tests` | the pytest tests of `tests/` |
| `lab` | the generated files (`lab/`, the diagrams of `docs/img/`) up to date with `py/topology.py` |

```bash
make check                       # all of them
make check CHECKS="tests"        # only some: shell, python, tests, lab
tools/check.sh python tests      # the same without Docker (shellcheck, ruff, pytest and cryptography installed)
```

On GitHub, `.github/workflows/ci.yml` runs `tools/check.sh` on every push; `.github/workflows/images.yml` builds and
publishes the images ([Images](images.md#publishing-them)).

Single tests, with the options of pytest, in a shell of the devtools image:

```bash
make shell                       # the repository on /src
pytest tests/test_sip.py         # one file
pytest -k transactions           # the tests whose name matches
pytest -x --tb=long              # stop at the first failure, full tracebacks
```

| File | What it tests |
|---|---|
| `tests/test_aka.py` | IMS-AKA: Milenage (test set 1 of TS 35.207) and the AKAv1-MD5 digest |
| `tests/test_sip.py` | SIP messages, transactions and retransmissions, dialogs, the matching of the plan, SDP |
| `tests/test_flows.py` | the flows of the dataset: message identifiers, sessions, pcap reading, features, calibration fit, windows of the network anomalies |
| `tests/test_faults.py` | how the faults of the network functions recognise and target their call, the weights of `--uniform-anomalies` |
| `tests/test_osp.py` | the Open Settlement Protocol: messages of the clearinghouse, tokens (signature, validity, called number) |
| `tests/test_topology.py` | the description of the lab: unique addresses, roamers, generated files up to date, catalogue, scopes and groups, interconnection with the other providers, numbering |

## Tests of the lab

After an installation, or a change of the images, of `nf/`, of `roles/` or of the network functions:

```bash
./vonr start --wait                                                    # only [OK] lines
./vonr generate --calls 20 --rate 30 --seed 1 --run smoke --stop-lab   # about two minutes
./vonr runs                                                            # smoke: as many flows as calls (20)
rm -rf runs/smoke                                                        # a test run is not a dataset
```

A working lab gives one flow per call and, usually, no unknown flow (label 2: a clean call that did not end as its
variant expects).

| Result | Meaning |
|---|---|
| fewer flows than calls | calls that never started: a UE without its registration (`./vonr status`, [Troubleshooting](installation.md#troubleshooting)) |
| unknown flows | something the generator did not inject: the events of the run (`runs/<run>/events/`) and the logs of the devices tell what |

A variant or an anomaly on its own, for example after changing it in the catalogue:

```bash
./vonr generate --calls 10 --only cfu --anomalies 0 --run test-cfu                    # 10 valid flows
./vonr generate --calls 10 --only-anomalies mtas-500 --anomalies 1 --run test-500     # 10 anomalous flows
./vonr generate --calls 20 --anomalies 0 --run test-providers \
    --only pstn-to-provider,pstn-to-provider-cancel,provider-to-service,pstn-to-service      # 20 valid flows
```

Every fault of a network function must act on its call: `faults_applied` in `dialogs.csv` counts the messages it
acted on, and 0 means that the call never reached it as planned (with `--anomalies 1` and the process anomalies, a
network function frozen by the window of another call can hold the call back). A flow with an anomaly that had no
visible effect is valid (unknown with `export --strict`): its signalling is that of a clean call
([Labels](dataset.md#labels)). All the faults of the network functions at once:

```bash
./vonr generate --calls 180 --rate 30 --uniform --anomalies 1 --run test-faults \
    --only-anomalies $(python3 -c 'import sys; sys.path.insert(0, "py"); from imslab import catalog; print(",".join(a for a, x in catalog.ANOMALIES.items() if x["where"] == "nf"))')
```
