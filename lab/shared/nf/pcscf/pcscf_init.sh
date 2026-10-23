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

sh -c "echo 1 > /proc/sys/net/ipv4/ip_nonlocal_bind"
sh -c "echo 1 > /proc/sys/net/ipv6/ip_nonlocal_bind"

[ ${#MNC} == 3 ] && EPC_DOMAIN="epc.mnc${MNC}.mcc${MCC}.3gppnetwork.org" || EPC_DOMAIN="epc.mnc0${MNC}.mcc${MCC}.3gppnetwork.org"
[ ${#MNC} == 3 ] && IMS_DOMAIN="ims.mnc${MNC}.mcc${MCC}.3gppnetwork.org" || IMS_DOMAIN="ims.mnc0${MNC}.mcc${MCC}.3gppnetwork.org"

mkdir -p /etc/opensips
cp /mnt/pcscf/freeDiameter.conf /etc/opensips
cp /mnt/pcscf/pcscf.dictionary /etc/opensips
cp /mnt/pcscf/opensips_vonr.cfg /etc/opensips/opensips.cfg
# For mi_fifo module.
mkdir -p /var/run/opensips

while ! mysqladmin ping -h ${MYSQL_IP} --silent; do
	sleep 5;
done

# Sleep until permissions are set
sleep 10;

# Create PCSCF database, populate tables and grant privileges
if [[ -z "`mysql -u root -h ${MYSQL_IP} -qfsBe "SELECT SCHEMA_NAME FROM INFORMATION_SCHEMA.SCHEMATA WHERE SCHEMA_NAME='opensips_pcscf'" 2>&1`" ]];
then
	mysql -u root -h ${MYSQL_IP} -e "create database opensips_pcscf;"
	mysql -u root -h ${MYSQL_IP} opensips_pcscf < /usr/local/share/opensips/mysql/standard-create.sql
	mysql -u root -h ${MYSQL_IP} opensips_pcscf < /usr/local/share/opensips/mysql/presence-create.sql
	PCSCF_USER_EXISTS=`mysql -u root -h ${MYSQL_IP} -s -N -e "SELECT EXISTS(SELECT 1 FROM mysql.user WHERE User = 'opensips_pcscf' AND Host = '%')"`
	if [[ "$PCSCF_USER_EXISTS" == 0 ]]
	then
		mysql -u root -h ${MYSQL_IP} -e "CREATE USER 'opensips_pcscf'@'%' IDENTIFIED WITH mysql_native_password BY 'heslo'";
		mysql -u root -h ${MYSQL_IP} -e "CREATE USER 'opensips_pcscf'@'$PCSCF_IP' IDENTIFIED WITH mysql_native_password BY 'heslo'";
		mysql -u root -h ${MYSQL_IP} -e "GRANT ALL ON opensips_pcscf.* TO 'opensips_pcscf'@'%'";
		mysql -u root -h ${MYSQL_IP} -e "GRANT ALL ON opensips_pcscf.* TO 'opensips_pcscf'@'$PCSCF_IP'";
		mysql -u root -h ${MYSQL_IP} -e "FLUSH PRIVILEGES;"
	fi
else
	# 5G-MCPTT: persistent database (DB_PERSIST=1): the presence state of the previous run
	# (reg-event subscriptions, presentity) is no longer valid, the usrloc contacts are in memory
	mysql -u root -h ${MYSQL_IP} opensips_pcscf -e "DELETE FROM active_watchers; DELETE FROM watchers; DELETE FROM presentity; DELETE FROM pua;" 2>/dev/null || true
fi


sed -i 's|PCSCF_IP|'$PCSCF_IP'|g' /etc/opensips/opensips.cfg
sed -i 's|IMS_DOMAIN|'$IMS_DOMAIN'|g' /etc/opensips/opensips.cfg
sed -i 's|EPC_DOMAIN|'$EPC_DOMAIN'|g' /etc/opensips/opensips.cfg
sed -i 's|SCSCF_IP|'$SCSCF_IP'|g' /etc/opensips/opensips.cfg
sed -i 's|IBCF_IP|'$IBCF_IP'|g' /etc/opensips/opensips.cfg
sed -i -e 's|ATCF_IP|'$ATCF_IP'|g' -e 's|ECSCF_IP|'$ECSCF_IP'|g' -e "s/EMERGENCY_RE/${EMERGENCY_NUMBERS// /|}/g" \
	/etc/opensips/opensips.cfg
sed -i 's|RTPENGINE_IP|'$RTPENGINE_IP'|g' /etc/opensips/opensips.cfg
# 5G-MCPTT: SRTP between UE and RTPEngine in the MCPTT sessions towards the UE (shared.startup)
# with MCPTT_AS_MODE=split the MCPTT voice is encrypted end-to-end by the clients (PCK, GMK): no SDES
# offered by RTPEngine to the UEs in the MCPTT sessions, it remains only for the FreeSWITCH AS
media_srtp=${MCPTT_MEDIA_SRTP:-1}
[ "${MCPTT_AS_MODE:-split}" = "split" ] && media_srtp=0
sed -i 's|= "MCPTT_MEDIA_SRTP";|= "'$media_srtp'";|g' /etc/opensips/opensips.cfg
sed -i 's|MYSQL_IP|'$MYSQL_IP'|g' /etc/opensips/opensips.cfg
# 5G-MCPTT: PCF address (N5) and notifUri of the AppSessions, previously hard-coded or
# left as placeholders in the cfg. The OpenSIPS P-CSCF does not expose an HTTP server
# for the N5 notifications: the URI only serves to make the request valid.
sed -i 's|PCF_IP|'$PCF_IP'|g' /etc/opensips/opensips.cfg
# 5G-MCPTT: 5QI 69 for the signalling of the MCPTT sessions (see shared.startup)
sed -i 's|MCPTT_QOS_SIGNALLING|'${MCPTT_QOS_SIGNALLING:-0}'|g' /etc/opensips/opensips.cfg
sed -i 's|N5_BIND_IP|'$PCSCF_IP'|g' /etc/opensips/opensips.cfg
sed -i 's|N5_BIND_PORT|'${N5_BIND_PORT:-7777}'|g' /etc/opensips/opensips.cfg

sed -i 's|PCRF_BIND_PORT|'$PCRF_BIND_PORT'|g' /etc/opensips/freeDiameter.conf
sed -i 's|PCSCF_BIND_PORT|'$PCSCF_BIND_PORT'|g' /etc/opensips/freeDiameter.conf
sed -i 's|IMS_DOMAIN|'$IMS_DOMAIN'|g' /etc/opensips/freeDiameter.conf
sed -i 's|EPC_DOMAIN|'$EPC_DOMAIN'|g' /etc/opensips/freeDiameter.conf
sed -i 's|PCRF_IP|'$PCRF_IP'|g' /etc/opensips/freeDiameter.conf
sed -i 's|PCSCF_IP|'$PCSCF_IP'|g' /etc/opensips/freeDiameter.conf

# The UE pools (no NAT) are reached through the lab router, which sends them to the N6 address
# of the UPF (default route set by pcscf.startup): no static route to the UPF here

# Sync docker time
#ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone

# 5G-MCPTT: IPsec SAs and policies of a previous instance (OpenSIPS restart in the same
# device) no longer belong to any context: proto_ipsec would restart with a new list of
# SPIs and might reuse one still present in the kernel, with the old key
ip xfrm state flush
ip xfrm policy flush

exec opensips -f /etc/opensips/opensips.cfg -F "$@"
