#!/bin/bash

# BSD 2-Clause License

# Copyright (c) 2020-2025, Supreeth Herle
# All rights reserved.

# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are met:

# 1. Redistributions of source code must retain the above copyright notice, this
#    list of conditions and the following disclaimer.

# 2. Redistributions in binary form must reproduce the above copyright notice,
#    this list of conditions and the following disclaimer in the documentation
#    and/or other materials provided with the distribution.

# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
# AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
# IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
# DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
# FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
# DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
# SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
# CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
# OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
# OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

IP_ADDR=$(awk 'END{print $1}' /etc/hosts)
export IP_ADDR

# VoNR Emulator: one configuration per nr-ue process of the device (UE_CONFIG: the roamers of each home operator)
CFG=/UERANSIM/config/${UE_CONFIG:-$COMPONENT_NAME}.yaml
cp /mnt/ueransim/${COMPONENT_NAME}.yaml "$CFG"
sed -i 's|MNC|'$MNC'|g' "$CFG"
sed -i 's|MCC|'$MCC'|g' "$CFG"

sed -i 's|UE1_KI|'$UE1_KI'|g' "$CFG"
sed -i 's|UE1_OPC|'$UE1_OPC'|g' "$CFG"
sed -i 's|UE1_AMF|'$UE1_AMF'|g' "$CFG"
sed -i 's|UE1_IMEISV|'$UE1_IMEISV'|g' "$CFG"
sed -i 's|UE1_IMEI|'$UE1_IMEI'|g' "$CFG"
sed -i 's|UE1_IMSI|'$UE1_IMSI'|g' "$CFG"
sed -i 's|NR_GNB_IP|'$NR_GNB_IP'|g' "$CFG"

# Kathara: nr-ue in the foreground (supervised by lab_nr_ue of shared.startup, see roles/ue.sh)
# instead of the `./nr-ue ... & exec bash` used with docker compose
cd /UERANSIM/build || exit 1
exec ./nr-ue -c "$CFG" "$@"

# Sync docker time
#ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone
