# Image of the Python network functions of the VoNR Emulator lab (application servers, gateways, MSC server, IBCF,
# ATCF), of the PSTN emulator and of the routers (iptables). The network functions are the
# Python programs of the lab (standard library + cryptography), copied into the devices at startup: the image
# contains only the environment. The name comes from 5G-MCPTT, where the same image runs the MCPTT IdMS.

FROM alpine:3.20

RUN apk add --no-cache bash iproute2 iptables tcpdump procps coreutils curl python3 py3-cryptography

LABEL org.opencontainers.image.title="vonr/idms" \
      org.opencontainers.image.description="Python 3 for the network functions of the lab, iptables for the routers - VoNR Emulator lab (from 5G-MCPTT)"

CMD ["/bin/bash"]
