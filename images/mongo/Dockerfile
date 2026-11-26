# MongoDB image (database of the Open5GS 5G subscribers: UDR, PCF, BSF, WebUI)
#
# Same version used in sa-vonr-opensips-ims-deploy.yaml (mongo:6.0), with
# the network tools required by Kathara. CMD = bash: mongod is started
# by mongo.startup.

ARG MONGO_VERSION=6.0
FROM mongo:${MONGO_VERSION}

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && \
    apt-get install -y --no-install-recommends iproute2 iputils-ping procps tcpdump && \
    rm -rf /var/lib/apt/lists/*

ENTRYPOINT []
LABEL org.opencontainers.image.title="vonr/mongo" \
      org.opencontainers.image.description="MongoDB 6.0 for the Open5GS 5G subscribers - VoNR Emulator lab (from 5G-MCPTT)"

CMD ["/bin/bash"]
