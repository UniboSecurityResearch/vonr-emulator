# UERANSIM image (simulated 5G gNodeB and UEs) of the VoNR Emulator lab
#
# Derived from the UERANSIM Dockerfile of herlesupreeth/docker_open5gs, BSD 2-Clause License,
# Copyright (c) 2020-2025 Supreeth Herle, through the ueransim image of 5G-MCPTT (same UERANSIM build and
# patches). The IMS clients of the UEs are not in the image: they are the ue-agent of the lab (py/nf/ue_agent.py,
# copied into the devices at startup), which needs only Python 3 and cryptography (IMS-AKA). So there is no
# PJSIP, Linphone or MCPTT client here, unlike in the image of 5G-MCPTT.
#
# Differences from the original:
#  - UERANSIM patches for the modification of PDU sessions (dedicated QoS flows), for the DSCP marking per
#    5QI and for the simulated radio (QFI chosen by the UE with the QoS rules, MAC scheduler emulated in the gNB),
#    and the recovery of a UE after a radio link failure (stale context in the gNB, user plane of the UE)
#  - gnb-supervisor: restarts nr-gnb until the NG Setup with the AMF succeeds (roles/gnb.sh)
#  - Python 3 with cryptography, iptables and diagnostic tools (tcpdump, procps); CMD = bash

ARG UBUNTU_VERSION=22.04

# ----------------------------------------------------------------- UERANSIM
FROM ubuntu:${UBUNTU_VERSION} AS builder

ARG UERANSIM_VERSION=v3.2.6
ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && \
    apt-get -y install make g++ libsctp-dev lksctp-tools git iproute2 libssl-dev cmake && \
    rm -rf /var/lib/apt/lists/*

# Lab patches:
#  - ueransim-pdu-session-modify.patch: PDU Session Resource Modify (gNB) and PDU Session
#    Modification (UE), for the dedicated QoS flows requested by the IMS via N5;
#  - ueransim-qos-dscp.patch: the gNB marks every user packet with the DSCP of the 5QI of
#    its flow (per-5QI scheduling of the simulated radio)
#  - ueransim-radio-mac.patch: the UE classifies uplink packets with the QoS rules and the QFI
#    travels with the packet over the RLS; MAC scheduler emulated in the gNB (slots, Priority Level
#    of the 5QI, GFBR/MFBR, HARQ) and optional NR physical layer (resource blocks, TDD, channel of
#    each UE, CQI and link adaptation, TBS of TS 38.214, SR/BSR/configured grant, several cells),
#    configured at runtime (scripts/radio-qos.sh in 5G-MCPTT)
#  - ueransim-rrc-setup-stale-context.patch (VoNR Emulator): a RRC Setup Request of a UE whose context the gNB still
#    has releases that stale context as a radio link failure, so that the UE can connect again (before, the gNB
#    discarded it and a UE that had declared a radio link failure could not connect any more)
#  - ueransim-ue-user-plane-reactivation.patch (VoNR Emulator): the UE knows that the user plane of its PDU sessions
#    is released when it goes to CM-IDLE, and asks for it again with a Service Request with the Uplink data status
#    when it has uplink data, also in CM-CONNECTED (before, a UE connected again for signalling only sent its data to
#    a gNB without the resources of the session, and never asked for them: its data path stayed dead); a Service
#    Request that fails (RRC release before the Service Accept, T3517) starts again while uplink data are pending
#  - ueransim-ue-vplmn-selection.patch (VoNR Emulator): automatic network selection of TS 23.122, a UE without its
#    HPLMN selects another PLMN available (before, only the HPLMN and the equivalent PLMNs: a UE in a visited network
#    never registered, so the roaming of the 5G core could not be used)
COPY patches/ueransim-pdu-session-modify.patch patches/ueransim-qos-dscp.patch \
     patches/ueransim-radio-mac.patch patches/ueransim-rrc-setup-stale-context.patch \
     patches/ueransim-ue-user-plane-reactivation.patch patches/ueransim-ue-vplmn-selection.patch /patches/
RUN git clone https://github.com/aligungr/UERANSIM && \
    cd UERANSIM && git checkout tags/${UERANSIM_VERSION} && \
    git apply /patches/ueransim-pdu-session-modify.patch && \
    git apply /patches/ueransim-qos-dscp.patch && \
    git apply /patches/ueransim-radio-mac.patch && \
    git apply /patches/ueransim-rrc-setup-stale-context.patch && \
    git apply /patches/ueransim-ue-user-plane-reactivation.patch && \
    git apply /patches/ueransim-ue-vplmn-selection.patch && \
    make -j`nproc`

# ----------------------------------------------------------------- final image
FROM ubuntu:${UBUNTU_VERSION}

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        libsctp1 lksctp-tools iproute2 iptables netbase \
        iputils-ping procps tcpdump less nano \
        python3 python3-cryptography && \
    rm -rf /var/lib/apt/lists/*

COPY --from=builder /UERANSIM/build /UERANSIM/build
COPY --from=builder /UERANSIM/config /UERANSIM/config

WORKDIR /UERANSIM/build

COPY bin/ /usr/local/bin/
RUN chmod +x /usr/local/bin/*

LABEL org.opencontainers.image.title="vonr/ueransim" \
      org.opencontainers.image.description="UERANSIM v3.2.6 with the PDU Session Modify, DSCP per 5QI, UE QFI and cell MAC scheduler patches and the recovery of a UE after a radio link failure and the selection of a visited PLMN, Python 3 for the IMS clients of the lab - VoNR Emulator lab (from 5G-MCPTT)"

CMD ["/bin/bash"]
