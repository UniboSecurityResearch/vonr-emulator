# Installation

[Documentation](README.md) › Installation

How to install the lab on a Linux machine, from a clean host to the first dataset: the host, this repository and the
nine Docker images of the devices, which the GitLab CI of the project builds and publishes (or which you build with
`./5g-sip images build`).

## Requirements

- Linux x86_64.
- **Docker Engine** ≥ 20.10, usable by your user without `sudo`. The containers of the lab are not privileged.
- **Kathara** ≥ 3.7.
- **Python** ≥ 3.10 on the host: the command line and the scripts (generator, exporter, calibration, `genlab.py`) use
  only the standard library.
- The **`sctp`** kernel module (N2 between the gNBs and the AMFs): containers cannot load it themselves.
- Git and curl; `make` only for the development checks.
- Resources: about **4 GB of RAM** for the 96 devices; the images take about **8 GB** of disk. Building them instead
  of downloading them needs about 25 GB free and from half an hour to an hour, once.
- Access to the GitLab server of the project; Internet access only to build the images.

Tested on Ubuntu 24.04 with Docker 29.10, Kathara 3.8.3 and Python 3.12.

## 1. Host prerequisites (Ubuntu 22.04/24.04)

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER                                  # then log out and in again
sudo add-apt-repository ppa:katharaframework/kathara
sudo apt update && sudo apt install -y kathara git make curl python3
echo sctp | sudo tee /etc/modules-load.d/sctp.conf && sudo modprobe sctp    # also after every reboot
```

Check them:

```bash
docker run --rm hello-world      # Docker without sudo
kathara check                    # Kathara starts a test device
lsmod | grep -w sctp             # the module is loaded
```

## 2. The repository

```bash
git clone <repository URL> 5G-sip
cd 5G-sip
```

The clone asks for your GitLab user and a personal access token (`read_repository`).

## 3. The images

`lab/lab.conf` uses nine images, with the names `5g-sip/<name>:1.0`:

| Image | Devices |
|---|---|
| `open5gs` | the 5G core network functions (33) |
| `idms` | the Python network functions, the routers and the PSTN emulator (31) |
| `opensips` | P/I/S-CSCF (9) |
| `ueransim` | gNBs, UEs and roaming UEs (8) |
| `pyhss` `mysql` `mongo` `dns` `rtpengine` | HSS and its database, the 5G subscribers, DNS, media relay (3 each) |

The CI publishes them in the Package Registry of the project and, if the project has it enabled, in its Container
Registry ([The GitLab CI](development.md#the-gitlab-ci-and-the-images)); the first time, someone has to set it up
([Publishing the images](#publishing-the-images-once-per-project)). Get them in one of these ways.

**From the Package Registry** (*Deploy > Package Registry*, package `5g-sip-images`): with a personal access token
with the `read_api` scope (*User settings > Access tokens*),

```bash
export GITLAB_TOKEN=<token>
./5g-sip images pull packages                       # all nine; or some: ./5g-sip images pull packages ueransim
./5g-sip images pull packages --cacert ca.crt       # with the CA of the server; -k: without verification
```

It finds the server and the project from the `origin` remote (`--gitlab URL --project group/name` otherwise).

**From the Container Registry**, if it is enabled (its address is in *Deploy > Container Registry*): Docker has to
trust the CA of the server (`/etc/docker/certs.d/<registry>/ca.crt`) and log in with a token with the
`read_registry` scope,

```bash
docker login <registry>
./5g-sip images pull registry <registry>/<group>/<project>
```

**Building them** from `images/` (logs in `images/logs/<name>.log`):

```bash
./5g-sip images build                    # all nine, fastest first
./5g-sip images build ueransim opensips  # only some
```

**Copying them** from a machine that has them:

```bash
docker save $(docker images --format '{{.Repository}}:{{.Tag}}' | grep -E '^5g-sip/.+:1\.0$') | gzip > images.tar.gz
gunzip -c images.tar.gz | docker load        # on the new machine
```

Then check that all nine are there:

```bash
docker images --filter reference='5g-sip/*:1.0'
```

## 4. First start

```bash
./5g-sip start --wait
```

`start` checks that the generated lab files are up to date, writes the folders of the devices (`lab/<device>/`, from
`nf/`, `py/` and `roles/`) and starts the lab with `kathara lstart`; `--wait` waits, up to about seven minutes, until
every network function is up and every UE is registered, then prints the state. The first start takes a few minutes.
A working lab ends with `96 devices running` and only `[OK]` lines; `./5g-sip status` prints the state again.

## 5. A first run

```bash
./5g-sip generate --calls 20 --rate 30 --run first    # a short run: plan, calls, captures, export
./5g-sip runs                                         # the runs, with their flows by label
./5g-sip stop
```

`./5g-sip runs` should show as many flows as calls (20) for `first`; the dataset is in `runs/first/dataset/`
([Generator and dataset](dataset.md)). Every command and its options, the tests of the code (`make check`) and of
the lab: [Usage and tests](usage.md).

## Publishing the images (once per project)

The images are built by the GitLab CI of the project (`.gitlab-ci.yml`); until its first pipeline has run, there is
nothing to download. Someone with the *Maintainer* role sets it up once:

1. **A runner** for the project (*Settings > CI/CD > Runners*). Its jobs run Buildah in a container, which the
   default Docker executor does not allow: the runner needs `privileged = true` or
   `security_opt = ["seccomp:unconfined", "apparmor:unconfined"]` in the `[runners.docker]` section of its
   `config.toml` (ask the administrator of a shared runner). A project runner on a Linux machine with Docker and
   Internet access (the builds download packages and sources): create it in *Settings > CI/CD > Runners > New project
   runner*, then on the machine, with the token it shows,

   ```bash
   sudo gitlab-runner register --url https://<gitlab server> --token <glrt-token> --executor docker \
       --docker-image alpine:3.20 --docker-security-opt seccomp:unconfined --docker-security-opt apparmor:unconfined \
       --tls-ca-file /path/to/ca.crt     # the CA of the company, also given to the jobs (CI_SERVER_TLS_CA_FILE)
   ```

   A runner with the shell executor on a machine with Docker works as well (the user `gitlab-runner` in the group
   `docker`).
2. **The registries.** The Package Registry is enough (*Settings > General > Visibility, project features,
   permissions > Package registry*, on by default). The Container Registry is used too when the instance has it and
   the project enables it.
3. **The first pipeline.** The push that brings `.gitlab-ci.yml` and `images/` to `main` starts it: every folder of
   `images/` is new, so it builds the nine images (from a few minutes for `idms` to about half an hour for `open5gs`
   and `opensips`; in parallel if the runner allows several jobs, `concurrent` in `config.toml`) and publishes them.
   Push only `main`: the pipeline of a new branch builds the nine images as well, without publishing them. If the
   runner was not ready or a job failed, *Build > Pipelines > Run pipeline* on `main` builds them all again. Then
   *Deploy > Package Registry* shows the package `5g-sip-images`, version `1.0`, with nine files.

Afterwards the CI rebuilds and publishes an image when its folder in `images/` changes on `main`. Details, variables
of the pipeline and errors: [The GitLab CI and the images](development.md#the-gitlab-ci-and-the-images).

## Updating

`git pull`. When the CI has published new images (a change of `images/`), download them again
(`./5g-sip images pull ...`) or rebuild those that changed (`./5g-sip images build <name>...`); then stop and start
the lab again.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `permission denied` on the Docker socket | the user is not in the `docker` group yet: `sudo usermod -aG docker $USER`, then log in again |
| `SSL certificate problem` (git, curl) | the CA of the server is not trusted: see step 2, `--cacert` or `-k` for `images pull packages` |
| `401` or `404` from `images pull packages` | the token lacks `read_api` or the access to the project, or the CI has not published the images yet ([Publishing the images](#publishing-the-images-once-per-project)) |
| an image job fails with `unshare(CLONE_NEWUSER): Operation not permitted` | the runner does not let Buildah build: `privileged` or `security_opt` ([Publishing the images](#publishing-the-images-once-per-project)) |
| `lab files out of date: ./5g-sip lab` | `py/topology.py` changed after the files of `lab/` were generated: `./5g-sip lab`, then `start` |
| Kathara tries to pull `5g-sip/<name>:1.0` from Docker Hub and fails | the image is missing or has another name or tag: step 3 |
| `[KO] <op>_gnb: NG Setup` | the `sctp` module is not loaded: `sudo modprobe sctp`, then `./5g-sip stop` and `start --wait` again |
| `[KO]` on the registrations after `start --wait` | a UE without its ims session: `lab_nr_ue` restarts the UEs of the device after 90 s (`[lab_nr_ue]` lines in `/var/log/nr-ue.log` of the device, `./5g-sip connect <op>_ue`); `./5g-sip status` again after a minute; check the free RAM |
| `the lab is not running` or `Device '<name>' is not running` | `status`, `generate` and `connect` need a running lab: `./5g-sip start --wait` |
