#!/bin/bash
# SEPP of the operator (VoNR Emulator): its configuration from /etc/lab.env, with the SEPPs of the other operators as N32
# peers (their 3GPP names, TS 23.003 clause 28.3.2.3, on their address on the inter-operator network)
cd /open5gs || exit 1
export LD_LIBRARY_PATH=/open5gs/install/lib/$(uname -m)-linux-gnu
cfg=install/etc/open5gs/sepp.yaml
cp /mnt/sepp/sepp.yaml "$cfg"
peers=""
for o in $OPERATORS; do
	[ "$o" = "$OP" ] && continue
	v=${o^^}_FQDN_5GC; fqdn=sepp.${!v}
	v=${o^^}_SEPP_IPX_IP; ip=${!v}
	[ -n "$ip" ] || continue
	peers+="          - receiver: $fqdn\n            uri: http://$ip:7777\n"
done
awk -v peers="$peers" '/^SEPP_PEERS$/ { printf "%s", peers; next } { print }' "$cfg" > "$cfg.tmp" && mv "$cfg.tmp" "$cfg"
sed -i -e "s|SEPP_IPX_IP|$SEPP_IPX_IP|g" -e "s|SEPP_IP|$SEPP_IP|g" -e "s|SCP_IP|$SCP_IP|g" \
	-e "s|SEPP_FQDN|sepp.$FQDN_5GC|g" -e "s|MAX_NUM_UE|$MAX_NUM_UE|g" "$cfg"
cd install/bin || exit 1
exec ./open5gs-seppd -c "../etc/open5gs/sepp.yaml" "$@"
