# Installation

[Documentation](README.md) › Installation

How to install the lab on a Linux machine, from a clean host to the first dataset. The lab has no Dockerfile of its
own: its devices run on the images of the [5G-MCPTT](https://github.com/UniboSecurityResearch/5G-MCPTT) repository,
so the installation is that of the host, of those images and of this repository.

## Requirements

- Linux x86_64 (or arm64, with the images built or pulled for arm64).
- **Docker Engine** ≥ 20.10, usable by your user without `sudo`. The containers of the lab are not privileged.
- **Kathara** ≥ 3.7.
- **Python** ≥ 3.10 on the host: the command line and the scripts (generator, exporter, calibration, `genlab.py`) use
  only the standard library.
- The **`sctp`** kernel module (N2 between the gNBs and the AMFs): containers cannot load it themselves.
- Git; `make` only for the development checks.
- Resources: about **4 GB of RAM** for the 96 devices; the 9 images take about **9 GB** of disk. Building them needs
  about 25 GB free and half an hour, once.
- Internet access only to build or pull the images.

Tested on Ubuntu 24.04 with Docker 29.10, Kathara 3.8.3 and Python 3.12.

## 1. Host prerequisites (Ubuntu 22.04/24.04)

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER                                  # then log out and in again
sudo add-apt-repository ppa:katharaframework/kathara
sudo apt update && sudo apt install -y kathara git make python3
echo sctp | sudo tee /etc/modules-load.d/sctp.conf && sudo modprobe sctp    # also after every reboot
```

Check them:

```bash
docker run --rm hello-world      # Docker without sudo
kathara check                    # Kathara starts a test device
lsmod | grep -w sctp             # the module is loaded
```

## 2. The repositories

Clone this repository and 5G-MCPTT side by side (the commands below assume this layout):

```bash
git clone https://github.com/UniboSecurityResearch/5G-MCPTT.git
git clone https://github.com/UniboSecurityResearch/5G-roaming.git
```

While the repositories are private, cloning needs a GitHub account with access to them (an SSH key, or
`gh auth login`).

## 3. The images

`lab/lab.conf` uses nine images of 5G-MCPTT, with the names `5g-mcptt/<name>:1.0`:

| Image | Devices |
|---|---|
| `open5gs` | the 5G core network functions (33) |
| `idms` | the Python network functions, the routers and the PSTN emulator (31) |
| `opensips` | P/I/S-CSCF (9) |
| `ueransim` | gNBs, UEs and roaming UEs (8) |
| `pyhss` `mysql` `mongo` `dns` `rtpengine` | HSS and its database, the 5G subscribers, DNS, media relay (3 each) |

Get them in one of three ways.

**Build them** (about half an hour; logs in `images/logs/<name>.log` of 5G-MCPTT):

```bash
cd 5G-MCPTT
./images/build.sh mongo mysql dns rtpengine pyhss idms opensips open5gs ueransim
```

**Pull them** from GHCR, where the CI of 5G-MCPTT publishes them for amd64 and arm64; `pull-images.sh` tags them with
the names of `lab/lab.conf`:

```bash
cd 5G-MCPTT
# while the packages are private: a GitHub token with the read:packages scope
echo "$TOKEN" | docker login ghcr.io -u <your GitHub user> --password-stdin
./scripts/pull-images.sh -r ghcr.io -u unibosecurityresearch -t 2.0.0 \
    mongo mysql dns rtpengine pyhss idms opensips open5gs ueransim
```

**Copy them** from a machine that has them:

```bash
docker save $(docker images --format '{{.Repository}}:{{.Tag}}' | grep -E '^5g-mcptt/.+:1\.0$') | gzip > images.tar.gz
gunzip -c images.tar.gz | docker load        # on the new machine
```

Then check that all nine are there:

```bash
docker images --filter reference='5g-mcptt/*:1.0'
```

More on the images (contents, versions, multi-arch builds):
[Deployment of 5G-MCPTT](https://github.com/UniboSecurityResearch/5G-MCPTT/blob/main/docs/deployment.md).

## 4. First start

```bash
cd 5G-roaming
./5g-roaming start --wait
```

`start` checks that the generated lab files are up to date, writes the folders of the devices (`lab/<device>/`, from
`nf/`, `py/` and `roles/`) and starts the lab with `kathara lstart`; `--wait` waits, up to about seven minutes, until
every network function is up and every UE is registered, then prints the state. The first start takes a few minutes.
A working lab ends with `96 devices running` and only `[OK]` lines; `./5g-roaming status` prints the state again.

## 5. A first run

```bash
./5g-roaming generate --calls 20 --rate 30 --run first    # a short run: plan, calls, captures, export
./5g-roaming runs                                         # the runs, with their flows by label
./5g-roaming stop
```

The dataset is in `runs/first/dataset/` ([Generator and dataset](dataset.md)).

## Development tools (optional)

`make check` runs the checks in the devtools image of 5G-MCPTT, built there once with `make devtools`. Without Docker,
as the CI does:

```bash
sudo apt install -y shellcheck && pip install ruff pytest cryptography
tools/check.sh
```

See [Development](development.md).

## Updating

`git pull` in both repositories. If the folders of the nine images in `5G-MCPTT/images/` changed, rebuild those images
(`./images/build.sh <name>...`) or pull the new version; then stop and start the lab again.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `permission denied` on the Docker socket | the user is not in the `docker` group yet: `sudo usermod -aG docker $USER`, then log in again |
| `lab files out of date: ./5g-roaming lab` | `py/topology.py` changed after the files of `lab/` were generated: `./5g-roaming lab`, then `start` |
| Kathara tries to pull `5g-mcptt/<name>:1.0` from Docker Hub and fails | the image is missing or has another name or tag: step 3 |
| `[KO] <op>_gnb: NG Setup` | the `sctp` module is not loaded: `sudo modprobe sctp`, then `./5g-roaming stop` and `start --wait` again |
| `[KO]` on the registrations right after `start --wait` | the first start is slower: `./5g-roaming status` again after a minute; check the free RAM |
| `the lab is not running` or `Device '<name>' is not running` | `status`, `generate` and `connect` need a running lab: `./5g-roaming start --wait` |
