# DNS image (BIND9) for the IMS/EPC domains (ims.mncXXX.mccYYY.3gppnetwork.org)
#
# Derived from herlesupreeth/docker_open5gs (dns/Dockerfile, commit 1f3bcf7),
# BSD 2-Clause License, Copyright (c) 2020-2025 Supreeth Herle.

FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && \
	apt-get -y install tcpdump iproute2 net-tools iputils-ping procps dnsutils bind9 && \
	rm -rf /var/lib/apt/lists/*

LABEL org.opencontainers.image.title="vonr/dns" \
      org.opencontainers.image.description="BIND9 with the IMS/EPC zones of the lab - VoNR Emulator lab (from 5G-MCPTT)"

CMD ["/bin/bash"]
