# OpenSIPS IMS image (I-CSCF, S-CSCF, P-CSCF)
#
# Derived from herlesupreeth/docker_open5gs (opensips_ims_base/Dockerfile, commit 1f3bcf7),
# BSD 2-Clause License, Copyright (c) 2020-2025 Supreeth Herle.
#
# Differences: OpenSIPS version as an ARG, rest_client patch (patches/), CMD = bash
# (started from the Kathara .startup files).

FROM debian:bookworm

ARG OPENSIPS_VERSION=3.6.0
ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && \
	apt-get -y install tcpdump git gcc flex bison make pkg-config iproute2 net-tools iputils-ping procps \
					libssl-dev libcurl4-openssl-dev libxml2-dev libpcre2-dev bash-completion g++ autoconf \
					libmnl-dev libsctp-dev libradcli-dev libradcli4 libjson-c-dev libevent-dev libnghttp2-dev uuid-dev \
					libfreediameter-dev default-libmysqlclient-dev libpcre3-dev libmicrohttpd-dev librabbitmq-dev \
					libncurses-dev mariadb-client && \
	rm -rf /var/lib/apt/lists/*

# Lab patch (patches/opensips-5g-mcptt.patch):
#  - rest_client: no reuse of the HTTP/2 prior knowledge connections (N5 P-CSCF -> PCF,
#    intermittent error with libcurl 7.88); location_avp parameter to save the Location
#    header (URI of the N5 AppSession, needed to delete it on BYE)
#  - proto_ipsec: context lookup by port; reference counting of the contexts
#    (releases without a reference in proto_ipsec_send and in the sec-agree errors, re-REGISTER
#    on the same SA) that freed SAs still in use and blocked the P-CSCF processes;
#    integrity-protected computed correctly (upstream fix 66c6d5b62)
# Patch patches/opensips-ipsec-hardening.patch (after the previous one), proto_ipsec:
#  - ESP encryption: AES-GCM and AES-GMAC (AEAD with the salt of TS 33.203 annex I), AES-CBC,
#    DES-EDE3-CBC (CK1||CK2||CK1); kernel errors read (NLM_F_ACK)
#  - robust sec-agree with simultaneous registrations: ipsec_create() once per transaction,
#    REGISTER read from a private copy, abandoned temporary contexts torn down, reference
#    counting and locks fixed, users' IP tree fixed
# Patch patches/opensips-aaa-diameter.patch: the Diameter process sent only one request
# per wake-up (the others stayed queued, simultaneous UAR/MAR/SAR timed out), dm_send_request()
# freed the AVPs twice on a timeout (the I-CSCF terminated), the dispatch threads switched the
# cJSON allocators in parallel (segfault of the I-CSCF on simultaneous answers) and every answer
# leaked in shared memory
# Patch patches/opensips-path-size.patch: Path of the registrar up to 1024 characters (255 before),
# for the THIG tokens of the IBCFs in the Path of the roaming users (scenario s3)
# Patch patches/opensips-rest-patch.patch: rest_patch() in rest_client, for the N5
# Npcf_PolicyAuthorization_Update (HTTP PATCH) of the P-CSCF (priority of an MCPTT session)
COPY patches/ /patches/
RUN mkdir -p /usr/local && cd /usr/local && \
	git clone https://github.com/OpenSIPS/opensips && \
	cd opensips && git checkout tags/${OPENSIPS_VERSION} && \
	git apply /patches/opensips-5g-mcptt.patch && \
	git apply /patches/opensips-ipsec-hardening.patch && \
	git apply /patches/opensips-aaa-diameter.patch && \
	git apply /patches/opensips-path-size.patch && \
	git apply /patches/opensips-rest-patch.patch

COPY Makefile.conf /usr/local/opensips
RUN cd /usr/local/opensips && \
	make -j`nproc` all > make_all.txt 2>&1 && \
	make install > make_install.txt 2>&1 && \
	ldconfig

# Original dispatcher: starts /mnt/<cscf>/<cscf>_init.sh according to COMPONENT_NAME
COPY opensips_init.sh /
RUN chmod +x /opensips_init.sh

LABEL org.opencontainers.image.title="vonr/opensips" \
      org.opencontainers.image.description="OpenSIPS 3.6.0 with the lab patches (P/I/S-CSCF) - VoNR Emulator lab (from 5G-MCPTT)"

CMD ["/bin/bash"]
