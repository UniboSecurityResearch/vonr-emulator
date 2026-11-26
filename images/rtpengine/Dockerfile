# RTPEngine image (media relay used by the P-CSCF)
#
# Derived from herlesupreeth/docker_open5gs (rtpengine/Dockerfile, commit 1f3bcf7),
# BSD 2-Clause License, Copyright (c) 2020-2025 Supreeth Herle.
#
# Media forwarding: with the nft_rtpengine kernel module loaded on the host (built and
# loaded by scripts/rtpengine-kmod.sh of 5G-MCPTT from the source of the rtpengine-kernel-dkms package
# of this image) rtpengine forwards RTP and floor control in the kernel (--table=0);
# without the module it works in userspace (NO_FALLBACK=no).

FROM debian:bookworm

ENV DEBIAN_FRONTEND=noninteractive
ENV DEB_BUILD_PROFILES="pkg.ngcp-rtpengine.nobcg729"
ARG DIST=bookworm
ARG REL=LTS

RUN apt-get update && \
	apt-get -y install wget git gnupg ca-certificates && \
	wget https://rtpengine.dfx.at/latest/pool/main/r/rtpengine-dfx-repo-keyring/rtpengine-dfx-repo-keyring_1.0_all.deb && \
	dpkg -i rtpengine-dfx-repo-keyring_1.0_all.deb && \
	apt-get install -y -f && rm -f rtpengine-dfx-repo-keyring_1.0_all.deb

RUN echo "deb [signed-by=/usr/share/keyrings/dfx.at-rtpengine-archive-keyring.gpg] https://rtpengine.dfx.at/$REL $DIST main" > /etc/apt/sources.list.d/dfx.at-rtpengine.list && \
	apt-get update && \
	apt-get -y install rtpengine iptables iproute2 nftables iputils-ping procps tcpdump kmod && \
	rm -rf /var/lib/apt/lists/*

# Kernel module interface: /proc/rtpengine/... In unprivileged Kathara containers the
# docker-default AppArmor profile forbids writes under /proc, so the lab mounts the host's
# /proc/rtpengine folder on /krnl/rtpengine (rtpengine-kmod.sh enable, 5G-MCPTT) and the
# daemon uses that path: same length, replaced in the binary
RUN perl -pi -e 's{/proc/rtpengine}{/krnl/rtpengine}g' /usr/bin/rtpengine && \
	test "$(grep -c /krnl/rtpengine /usr/bin/rtpengine)" -ge 1

LABEL org.opencontainers.image.title="vonr/rtpengine" \
      org.opencontainers.image.description="RTPEngine (media relay of the P-CSCF) - VoNR Emulator lab (from 5G-MCPTT)"

CMD ["/bin/bash"]
