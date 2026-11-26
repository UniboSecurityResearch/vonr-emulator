# Images

[Documentation](README.md) › Images

The devices of the lab run on nine Docker images, with the names that `lab/lab.conf` uses: `vonr/<name>:1.0`.
They are built from `images/<name>/`, or downloaded already built.

## The nine images

| Image | Devices | Content |
|---|---|---|
| `open5gs` | the 5G core network functions and the SEPPs (36) | Open5GS (commit `f87da61`) and its WebUI, 3 patches |
| `idms` | the Python network functions, the routers, the PSTN emulator (31) | Alpine with Python 3, iptables, tcpdump |
| `opensips` | P-CSCF, I-CSCF, S-CSCF (9) | OpenSIPS 3.6.0, 5 patches |
| `ueransim` | gNBs, UEs, roaming UEs (8) | UERANSIM v3.2.6, 6 patches; Python 3 for the IMS clients of the UEs |
| `pyhss` | HSS (3) | PyHSS 1.0.2, 3 patches |
| `mysql` | the database of PyHSS and of the CSCFs (3) | MySQL 8 |
| `mongo` | the 5G subscribers (3) | MongoDB 6.0 |
| `dns` | DNS of the IMS domains (3) | BIND 9 |
| `rtpengine` | media relay of the P-CSCF (3) | RTPEngine (LTS) |

The images derive from those of 5G-MCPTT, and through them from
[docker_open5gs](https://github.com/herlesupreeth/docker_open5gs) (BSD 2-Clause, `images/LICENSE.docker_open5gs`),
with the same versions and patches. Each Dockerfile says, in its header, what it changes and what every patch does.
The UEs run the IMS client of this lab, `py/nf/ue_agent.py`.

Three patches of `ueransim` belong to this lab. Two recover a UE after a radio link failure (a UE whose uplink RRC
messages are not acknowledged in time, under load); before them the UE stayed registered with a dead data path for
the rest of the run:

| Patch | Before | After |
|---|---|---|
| `ueransim-rrc-setup-stale-context.patch` | the gNB discarded the new connection of a UE whose old context it still had | the gNB releases the old context and accepts the UE |
| `ueransim-ue-user-plane-reactivation.patch` | the UE, connected again for signalling only, sent its data to a gNB without the resources of its PDU sessions and never asked for them | the UE asks for them with a Service Request (Uplink data status) when it has data, and asks again if that request fails |

After a radio outage of 10 s on all the UEs of a device, every data path answers again within 40 s. The third,
`ueransim-ue-vplmn-selection.patch`, is the automatic network selection of TS 23.122: a UE without its home PLMN
selects another one available (before, only the home PLMN and the equivalent ones, so a roaming UE never
registered).

## Downloading them

```bash
./vonr images pull              # all nine, for the architecture of this machine (amd64 or arm64)
./vonr images pull ueransim     # only some
```

`pull` downloads `ghcr.io/unibosecurityresearch/vonr-emulator/<name>:1.0`, from the container registry of the GitHub
repository (public, no login), and names it `vonr/<name>:1.0`. A copy of the repository hosted elsewhere downloads
them from the same registry.

From a machine that has the images, without any registry:

```bash
docker save $(docker images --format '{{.Repository}}:{{.Tag}}' | grep -E '^vonr/.+:1\.0$') | gzip > images.tar.gz
gunzip -c images.tar.gz | docker load        # on the other machine, of the same architecture
```

## Building them

```bash
./vonr images build                      # all nine, the fastest first
./vonr images build ueransim opensips    # only some
```

The images are built for the architecture of the machine. The build downloads packages and sources from the Internet
and needs about 25 GB free; it takes from a few minutes (`idms`, `dns`) to about half an hour (`open5gs`,
`opensips`). The log of each image is in `images/logs/<name>.log`. Options: [Usage](usage.md#images).

## Publishing them

On GitHub, `.github/workflows/images.yml` builds the nine images for amd64 and arm64, each on a runner of its
architecture, and publishes them in the container registry of the repository with the tag of `lab/lab.conf`: on a
push to `main` that changes `images/` (or the tag in `py/topology.py`), or by hand (Actions › Images › Run workflow).
A new package of the registry is private: it must be made public once, in its settings (Package settings › Change
visibility), for `pull` to work without a login.

From a machine, instead (`docker login ghcr.io` first, with a token with the `write:packages` scope):

```bash
./vonr images build --platform linux/amd64,linux/arm64    # both platforms: the other one with QEMU, much slower
./vonr images push
```
