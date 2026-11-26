# PyHSS image (HSS of the IMS domain, Cx/Sh interfaces over Diameter + REST API on :8080)
#
# Derived from herlesupreeth/docker_open5gs (pyhss/Dockerfile, commit 1f3bcf7),
# BSD 2-Clause License, Copyright (c) 2020-2025 Supreeth Herle.
#
# Differences: PyHSS version as an ARG, iproute2/curl/jq for configuration and
# automatic provisioning, Diameter framing, latency and PSI patches, CMD = bash.

FROM ubuntu:22.04

ARG PYHSS_VERSION=1.0.2
ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        python3-pip python3-dev python3-setuptools python3-wheel \
        git pkg-config libsystemd-dev libmysqlclient-dev libsctp-dev gcc \
        mysql-client lsb-release curl gpg ca-certificates jq \
        iproute2 iputils-ping procps tcpdump && \
    rm -rf /var/lib/apt/lists/*

SHELL ["/bin/bash", "-o", "pipefail", "-c"]
RUN curl -fsSL https://packages.redis.io/gpg | gpg --dearmor -o /usr/share/keyrings/redis-archive-keyring.gpg && \
    echo "deb [signed-by=/usr/share/keyrings/redis-archive-keyring.gpg] https://packages.redis.io/deb $(lsb_release -cs) main" > /etc/apt/sources.list.d/redis.list && \
    apt-get update && \
    apt-get install -y --no-install-recommends redis && \
    rm -rf /var/lib/apt/lists/*

# patches/pyhss-diameter-framing.patch: splits the Diameter messages that arrive in the same
# read() of the TCP socket (they used to be lost with several UEs registering at once)
# patches/pyhss-psi-lir.patch: PSIs hosted by an AS (hss.psi), returned by the LIA in Server-Name
# patches/pyhss-inbound-latency.patch: the received Diameter requests reach hssService at once instead
# of after a 0.1 s batch window (about 50 ms more on every Cx request)
COPY patches/ /patches/
RUN git clone https://github.com/nickvsnetworking/pyhss /pyhss && \
    cd /pyhss && git checkout tags/${PYHSS_VERSION} && \
    git apply /patches/pyhss-diameter-framing.patch && \
    git apply /patches/pyhss-inbound-latency.patch && \
    git apply /patches/pyhss-psi-lir.patch && \
    pip3 install --no-cache-dir -r requirements.txt

RUN mkdir -p /pyhss/log/

WORKDIR /pyhss
LABEL org.opencontainers.image.title="vonr/pyhss" \
      org.opencontainers.image.description="PyHSS 1.0.2 (IMS HSS, Diameter Cx/Sh) - VoNR Emulator lab (from 5G-MCPTT)"

CMD ["/bin/bash"]
