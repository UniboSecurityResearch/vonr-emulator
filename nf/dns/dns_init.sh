#!/bin/bash
# DNS of the IMS domain of the operator (BIND9): its own zone (ims_zone) and, from SIP_ZONES
# ("<domain>=<ip>:<port> ..."), the IMS domains of the other operators towards its IBCF.
# Copyright (c) 2020-2025, Supreeth Herle (docker_open5gs, BSD 2-Clause); adapted for the VoNR Emulator lab.
set -e
for f in epc_zone ims_zone pub_3gpp_zone e164.arpa named.conf; do cp "/mnt/dns/$f" /etc/bind/; done
[ ${#MNC} == 3 ] && EPC_DOMAIN="epc.mnc${MNC}.mcc${MCC}.3gppnetwork.org" || EPC_DOMAIN="epc.mnc0${MNC}.mcc${MCC}.3gppnetwork.org"
[ ${#MNC} == 3 ] && PUB_3GPP_DOMAIN="mnc${MNC}.mcc${MCC}.pub.3gppnetwork.org" || PUB_3GPP_DOMAIN="mnc0${MNC}.mcc${MCC}.pub.3gppnetwork.org"
render() { # render <file>: placeholders replaced with the parameters of /etc/lab.env
	sed -i -e "s|EPC_DOMAIN|$EPC_DOMAIN|g" -e "s|PUB_3GPP_DOMAIN|$PUB_3GPP_DOMAIN|g" -e "s|IMS_DOMAIN|$IMS_DOMAIN|g" \
		-e "s|DNS_IP|$DNS_IP|g" -e "s|PCSCF_IP|$PCSCF_IP|g" -e "s|ICSCF_IP|$ICSCF_IP|g" -e "s|SCSCF_IP|$SCSCF_IP|g" \
		-e "s|PYHSS_IP|$PYHSS_IP|g" -e "s|MTAS_IP|$MTAS_IP|g" -e "s|ASLI_IP|$ASLI_IP|g" -e "s|MRF_IP|$MRF_IP|g" \
		-e "s|GTW_IP|$GTW_IP|g" -e "s|MSC_IP|$MSC_IP|g" -e "s|IBCF_IP|$IBCF_IP|g" -e "s|OSMOEPDG_IP|$OSMOEPDG_IP|g" \
		-e "s|ECSCF_IP|$ECSCF_IP|g" -e "s|BCCAS_IP|$BCCAS_IP|g" -e "s|ATCF_IP|$ATCF_IP|g" \
		-e "s|PCRF_IP|$PCRF_IP|g" -e "s|ENTITLEMENT_SERVER_IP|$ENTITLEMENT_SERVER_IP|g" \
		-e "s|DOCKER_HOST_IP|$DOCKER_HOST_IP|g" "$1"
}
for f in epc_zone ims_zone pub_3gpp_zone e164.arpa named.conf; do render "/etc/bind/$f"; done
for z in $SIP_ZONES; do
	d=${z%%=*} e=${z#*=}
	sed -e "s|ZONE_DOMAIN|$d|g" -e "s|DNS_IP|$DNS_IP|g" -e "s|ENTRY_IP|${e%:*}|g" -e "s|ENTRY_PORT|${e#*:}|g" \
		/mnt/dns/sip_zone > "/etc/bind/sip_zone.$d"
	printf '\nzone "%s" {\n        type master;\n        file "/etc/bind/sip_zone.%s";\n};\n' "$d" "$d" >> /etc/bind/named.conf
done
# no forwarders: the lab has no Internet access
sed -i '/forwarders {/,/};/d' /etc/bind/named.conf
exec /usr/sbin/named -c /etc/bind/named.conf -g -u bind "$@"
