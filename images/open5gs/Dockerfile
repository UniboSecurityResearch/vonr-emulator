# Open5GS image (5GC: NRF, SCP, AUSF, UDM, UDR, PCF, BSF, NSSF, SMF, UPF, AMF + WebUI)
#
# Derived from herlesupreeth/docker_open5gs (base/Dockerfile, commit 1f3bcf7),
# BSD 2-Clause License, Copyright (c) 2020-2025 Supreeth Herle.
# See ../LICENSE.docker_open5gs.
#
# Differences from the original:
#  - Open5GS version pinned through an ARG (same commit used by docker_open5gs)
#  - added iproute2/procps/tcpdump (Kathara configures the interfaces with `ip`)
#  - CMD = bash: in Kathara the daemons are started by the <device>.startup files
#  - WebUI built for production (npm run build) and started with npm run start (webui_init.sh)
#  - patch patches/open5gs-qos-flow-release-order.patch (SMF: release of the QoS flows first
#    in the gNB and then in the UPF, TS 23.502 clause 4.3.3.2)
#  - patch patches/open5gs-upf-n3-metrics.patch (UPF: GTP-U packet and volume counters of N3,
#    disabled upstream in the data path, enabled again for the metrics of the lab)
#  - patch patches/open5gs-pcf-reservation-priority.patch (PCF: ARP of the PCC rules of an AppSession
#    from its reservation priority, resPrio of TS 29.514, with reservation_priority in pcf.yaml; SMF:
#    a change of the ARP of an existing QoS flow sent to the gNB)

ARG UBUNTU_VERSION=22.04

FROM ubuntu:${UBUNTU_VERSION} AS builder

ARG OPEN5GS_COMMIT=f87da618b5896f57c3a2bacc7e011974403c4d28
ARG NODE_MAJOR=20

ENV DEBIAN_FRONTEND=noninteractive

SHELL ["/bin/bash", "-o", "pipefail", "-c"]
RUN apt-get update && \
    apt-get install -y gnupg curl ca-certificates && \
    curl -fsSL https://www.mongodb.org/static/pgp/server-8.0.asc | gpg -o /usr/share/keyrings/mongodb-server-8.0.gpg --dearmor && \
    echo "deb [ arch=amd64,arm64 signed-by=/usr/share/keyrings/mongodb-server-8.0.gpg ] https://repo.mongodb.org/apt/ubuntu jammy/mongodb-org/8.0 multiverse" > /etc/apt/sources.list.d/mongodb-org-8.0.list && \
    mkdir -p /etc/apt/keyrings && \
    curl -fsSL https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key | gpg --dearmor -o /etc/apt/keyrings/nodesource.gpg && \
    echo "deb [signed-by=/etc/apt/keyrings/nodesource.gpg] https://deb.nodesource.com/node_${NODE_MAJOR}.x nodistro main" > /etc/apt/sources.list.d/nodesource.list && \
    apt-get update && \
    apt-get install -y --no-install-recommends \
        python3-pip python3-setuptools python3-wheel ninja-build build-essential \
        flex bison git cmake meson pkg-config \
        libsctp-dev libgnutls28-dev libgcrypt-dev libssl-dev libidn11-dev \
        libmongoc-dev libbson-dev libyaml-dev libmicrohttpd-dev \
        libcurl4-gnutls-dev libnghttp2-dev libtins-dev libtalloc-dev \
        nodejs && \
    rm -rf /var/lib/apt/lists/*

# Open5GS sources at the pinned commit, with the lab patches (patches/)
COPY patches /patches
RUN git clone --recursive https://github.com/open5gs/open5gs /open5gs && \
    cd /open5gs && git checkout ${OPEN5GS_COMMIT} && git submodule update --init --recursive && \
    for p in /patches/*.patch; do git apply -v "$p"; done && \
    meson build --prefix=/open5gs/install && \
    ninja -C build && cd build && ninja install && \
    mkdir -p /open5gs/install/include

# WebUI (npm ci uses package-lock.json -> reproducible dependencies), built for production
# (next build): the pages are compiled once here instead of at the first request (npm run dev)
RUN cd /open5gs/webui && npm ci && npm run build

FROM ubuntu:${UBUNTU_VERSION}

ARG NODE_MAJOR=20
ENV DEBIAN_FRONTEND=noninteractive

SHELL ["/bin/bash", "-o", "pipefail", "-c"]
RUN apt-get update && \
    apt-get install -y --no-install-recommends gnupg curl ca-certificates && \
    curl -fsSL https://www.mongodb.org/static/pgp/server-8.0.asc | gpg -o /usr/share/keyrings/mongodb-server-8.0.gpg --dearmor && \
    echo "deb [ arch=amd64,arm64 signed-by=/usr/share/keyrings/mongodb-server-8.0.gpg ] https://repo.mongodb.org/apt/ubuntu jammy/mongodb-org/8.0 multiverse" > /etc/apt/sources.list.d/mongodb-org-8.0.list && \
    mkdir -p /etc/apt/keyrings && \
    curl -fsSL https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key | gpg --dearmor -o /etc/apt/keyrings/nodesource.gpg && \
    echo "deb [signed-by=/etc/apt/keyrings/nodesource.gpg] https://deb.nodesource.com/node_${NODE_MAJOR}.x nodistro main" > /etc/apt/sources.list.d/nodesource.list && \
    apt-get update && \
    apt-get install -y --no-install-recommends \
        libssl-dev libyaml-dev libmicrohttpd-dev libmongoc-dev libsctp-dev \
        libcurl4-gnutls-dev libtins-dev libidn11-dev libtalloc-dev \
        netbase ifupdown net-tools iproute2 iputils-ping procps \
        python3-setuptools python3-wheel python3-pip python3-click \
        iptables iperf iperf3 traceroute tcpdump \
        mongodb-mongosh nodejs && \
    rm -rf /var/lib/apt/lists/* && \
    update-ca-certificates

COPY --from=builder /open5gs/install/bin /open5gs/install/bin
COPY --from=builder /open5gs/install/etc /open5gs/install/etc
COPY --from=builder /open5gs/install/include /open5gs/install/include
COPY --from=builder /open5gs/install/lib /open5gs/install/lib
COPY --from=builder /open5gs/webui /open5gs/webui
COPY --from=builder /open5gs/misc/db /open5gs/misc/db

RUN mkdir -p /open5gs/install/var/log/open5gs && \
    echo "/open5gs/install/lib/$(uname -m)-linux-gnu" > /etc/ld.so.conf.d/open5gs.conf && ldconfig

# Original docker_open5gs dispatcher: starts /mnt/<nf>/<nf>_init.sh according to COMPONENT_NAME
COPY open5gs_init.sh /
RUN chmod +x /open5gs_init.sh

WORKDIR /open5gs
LABEL org.opencontainers.image.title="vonr/open5gs" \
      org.opencontainers.image.description="Open5GS (5G SA core) and WebUI - VoNR Emulator lab (from 5G-MCPTT)"

CMD ["/bin/bash"]
