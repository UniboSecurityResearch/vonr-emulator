# MySQL image (database of PyHSS and of the OpenSIPS tables of the CSCFs)
#
# Derived from herlesupreeth/docker_open5gs (mysql/Dockerfile, commit 1f3bcf7),
# BSD 2-Clause License, Copyright (c) 2020-2025 Supreeth Herle.
#
# The original init script (mysql_init.sh) is in the device folder
# (mysql/mnt/mysql/) and is launched by mysql.startup.

FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && \
    apt-get -y install mysql-server ca-certificates iproute2 iputils-ping procps tcpdump && \
    rm -rf /var/lib/apt/lists/*

RUN /etc/init.d/mysql stop || true

LABEL org.opencontainers.image.title="vonr/mysql" \
      org.opencontainers.image.description="MySQL 8 for PyHSS and the OpenSIPS CSCFs - VoNR Emulator lab (from 5G-MCPTT)"

CMD ["/bin/bash"]
