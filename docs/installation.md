# Installation

[Documentation](README.md) › Installation

From a clean Linux host to the first dataset, in five steps.

## Requirements

| | |
|---|---|
| System | Linux, amd64 (arm64: the images build, the lab has not been tested on it yet) |
| Docker | Docker Engine ≥ 20.10, usable without `sudo`; the containers of the lab are not privileged |
| Kathara | ≥ 3.7 |
| Python | ≥ 3.10 on the host (only the standard library) |
| Kernel | the `sctp` module (N2 between the gNBs and the AMFs: containers cannot load it) |
| Tools | git, curl; make for the tests of the code |
| Resources | about 4 GB of RAM for the 107 devices, 8 GB of disk for the images |

Tested on Ubuntu 24.04 (amd64) with Docker 29.10, Kathara 3.8.3 and Python 3.12.

## 1. The host

On Ubuntu 22.04 or 24.04:

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER                                  # then log out and in again
sudo add-apt-repository ppa:katharaframework/kathara
sudo apt update && sudo apt install -y kathara git make curl python3
echo sctp | sudo tee /etc/modules-load.d/sctp.conf && sudo modprobe sctp    # loaded at every boot from now on
```

Check:

```bash
docker run --rm hello-world      # Docker without sudo
kathara check                    # Kathara starts a test device
lsmod | grep -w sctp             # the module is loaded
```

## 2. The repository

```bash
git clone <repository URL> vonr-emulator
cd vonr-emulator
```

## 3. The images

The lab needs nine Docker images, `vonr/<name>:1.0`. They can be downloaded or built:

```bash
./vonr images pull                              # downloaded, for the architecture of this machine
./vonr images build                             # or built here: from half an hour to an hour
docker images --filter reference='vonr/*:1.0'   # nine lines
```

What the images contain, and the other ways to get them: [Images](images.md).

## 4. First start

```bash
./vonr start --wait
```

`start` writes the folders of the devices (`lab/<device>/`) and starts the lab; `--wait` waits, up to about seven
minutes, until every network function is up and every UE is registered, then prints the state. The first start takes
a few minutes. A working lab ends with `107 devices running` and only `[OK]` lines.

## 5. A first run

```bash
./vonr generate --calls 20 --rate 30 --run first    # a short run: calls, captures, dataset
./vonr runs                                         # first: 20 calls, 20 flows
./vonr stop
```

The dataset is in `runs/first/dataset/` ([Generator and dataset](dataset.md)). Next: [Usage](usage.md).

## Updating

```bash
git pull
./vonr images pull                              # when images/ has changed (or: ./vonr images build <name>)
./vonr stop && ./vonr start --wait
```

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `permission denied` on the Docker socket | the user is not in the `docker` group yet: `sudo usermod -aG docker $USER`, then log in again |
| `images pull` fails with `not found` or `denied` | the images of that tag are not published yet, or a package of the registry is still private: [Images](images.md#publishing-them) |
| Kathara tries to pull `vonr/<name>:1.0` from Docker Hub and fails | the image is missing or has another name or tag: [step 3](#3-the-images) |
| `lab files out of date: ./vonr lab` | `py/topology.py` changed after the files of `lab/` were generated: `./vonr lab`, then `start` |
| `[KO] <op>_gnb: NG Setup` | the `sctp` module is not loaded: `sudo modprobe sctp`, then `./vonr stop` and `start --wait` again |
| `[KO]` on the registrations after `start --wait` | a UE without its `ims` session: `lab_nr_ue` restarts the UEs of the device after 90 s (`[lab_nr_ue]` lines in `/var/log/nr-ue.log`, `./vonr connect <op>_ue`); `./vonr status` again after a minute; check the free RAM |
| `the lab is not running` or `Device '<name>' is not running` | `status`, `generate` and `connect` need a running lab: `./vonr start --wait` |
