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

cp /mnt/udm/udm.yaml install/etc/open5gs
sed -i 's|UDM_IP|'$UDM_IP'|g' install/etc/open5gs/udm.yaml
sed -i 's|SCP_IP|'$SCP_IP'|g' install/etc/open5gs/udm.yaml
sed -i 's|NRF_IP|'$NRF_IP'|g' install/etc/open5gs/udm.yaml
sed -i 's|MAX_NUM_UE|'$MAX_NUM_UE'|g' install/etc/open5gs/udm.yaml

# Home network keys of the SUCI deconcealment (TS 33.501 annex C, profiles A and B): secrets of the
# installation, created at the first start in /shared/secrets/hnet and kept for the later starts
# (without a writable /shared, new keys at every start)
HNET=/shared/secrets/hnet
[ -w /shared/secrets ] || HNET=/tmp/hnet
mkdir -p "$HNET"
(
	flock 9
	[ -s "$HNET/curve25519-1.key" ] || openssl genpkey -algorithm X25519 -out "$HNET/curve25519-1.key"
	[ -s "$HNET/secp256r1-2.key" ] ||
		openssl ecparam -name prime256v1 -genkey -conv_form compressed -out "$HNET/secp256r1-2.key"
	chmod 600 "$HNET"/*.key
	chown -R "$(stat -c '%u:%g' /shared 2>/dev/null || echo 0:0)" "$HNET" 2>/dev/null
) 9> "$HNET/.lock"
cp "$HNET/curve25519-1.key" "$HNET/secp256r1-2.key" install/etc/open5gs/hnet

# VoNR Emulator: the 3GPP name of the NF (TS 23.003 clause 28.3.2.3), reached through the SEPPs from another PLMN
sed -i 's|UDM_FQDN|udm.'$FQDN_5GC'|g' install/etc/open5gs/udm.yaml

cd install/bin || exit 1
exec ./open5gs-udmd "$@"

# Sync docker time
#ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone
