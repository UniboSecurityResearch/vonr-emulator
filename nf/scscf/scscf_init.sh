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

[ ${#MNC} == 3 ] && IMS_DOMAIN="ims.mnc${MNC}.mcc${MCC}.3gppnetwork.org" || IMS_DOMAIN="ims.mnc0${MNC}.mcc${MCC}.3gppnetwork.org"

mkdir -p /etc/opensips
cp /mnt/scscf/freeDiameter.conf /etc/opensips
cp /mnt/scscf/scscf.dictionary /etc/opensips
# IMS-AKA (AKAv1-MD5) with the vectors of PyHSS (MAR/MAA), 3GPP TS 33.203
cp /mnt/scscf/opensips.cfg /etc/opensips/opensips.cfg
cp /mnt/scscf/ifc.cfg /etc/opensips/ifc.cfg

# For mi_fifo module.
mkdir -p /var/run/opensips

while ! mysqladmin ping -h ${MYSQL_IP} --silent; do
	sleep 5;
done

# Sleep until permissions are set
sleep 10;

# Create SCSCF database, populate tables and grant privileges
if [[ -z "`mysql -u root -h ${MYSQL_IP} -qfsBe "SELECT SCHEMA_NAME FROM INFORMATION_SCHEMA.SCHEMATA WHERE SCHEMA_NAME='opensips_scscf'" 2>&1`" ]];
then
	mysql -u root -h ${MYSQL_IP} -e "create database opensips_scscf;"
	mysql -u root -h ${MYSQL_IP} opensips_scscf < /usr/local/share/opensips/mysql/standard-create.sql
	mysql -u root -h ${MYSQL_IP} opensips_scscf < /usr/local/share/opensips/mysql/dialplan-create.sql
	SCSCF_USER_EXISTS=`mysql -u root -h ${MYSQL_IP} -s -N -e "SELECT EXISTS(SELECT 1 FROM mysql.user WHERE User = 'opensips_scscf' AND Host = '%')"`
	if [[ "$SCSCF_USER_EXISTS" == 0 ]]
	then
		mysql -u root -h ${MYSQL_IP} -e "CREATE USER 'opensips_scscf'@'%' IDENTIFIED WITH mysql_native_password BY 'heslo'";
		mysql -u root -h ${MYSQL_IP} -e "CREATE USER 'opensips_scscf'@'$SCSCF_IP' IDENTIFIED WITH mysql_native_password BY 'heslo'";
		mysql -u root -h ${MYSQL_IP} -e "GRANT ALL ON opensips_scscf.* TO 'opensips_scscf'@'%'";
		mysql -u root -h ${MYSQL_IP} -e "GRANT ALL ON opensips_scscf.* TO 'opensips_scscf'@'$SCSCF_IP'";
		mysql -u root -h ${MYSQL_IP} -e "FLUSH PRIVILEGES;"
	fi
fi

sed -i 's|SCSCF_IP|'$SCSCF_IP'|g' /etc/opensips/freeDiameter.conf
sed -i 's|PYHSS_IP|'$PYHSS_IP'|g' /etc/opensips/freeDiameter.conf
sed -i 's|IMS_DOMAIN|'$IMS_DOMAIN'|g' /etc/opensips/freeDiameter.conf
sed -i 's|PYHSS_BIND_PORT|'$PYHSS_BIND_PORT'|g' /etc/opensips/freeDiameter.conf
sed -i 's|SCSCF_BIND_PORT|'$SCSCF_BIND_PORT'|g' /etc/opensips/freeDiameter.conf

sed -i 's|SCSCF_IP|'$SCSCF_IP'|g' /etc/opensips/opensips.cfg
sed -i 's|IMS_DOMAIN|'$IMS_DOMAIN'|g' /etc/opensips/opensips.cfg
sed -i 's|MYSQL_IP|'$MYSQL_IP'|g' /etc/opensips/opensips.cfg
sed -i 's|IMS_DOMAIN|'$IMS_DOMAIN'|g' /etc/opensips/ifc.cfg
for v in ICSCF_IP MSC_IP GTW_IP SLEVOOSP_IP LBIMP_IP; do [ -n "${!v}" ] && sed -i "s|$v|${!v}|g" /etc/opensips/opensips.cfg; done
# VoNR Emulator: number analysis of the lab (route[number_analysis], included by opensips.cfg): MSISDNs of this
# operator (IMS) and of its CS subscribers, those of the other operators (towards their IMS domain) and the PSTN
{
	echo "# number analysis of the S-CSCF of $OP_NAME (written by scscf_init.sh from /etc/lab.env)"
	echo "route[number_analysis] {"
	echo "	if (\$var(num) =~ \"^${MSISDN_PREFIX}[0-9]{2}\$\") { \$var(dest) = \"ims\"; return; }"
	echo "	if (\$var(num) =~ \"^${CS_MSISDN_PREFIX}[0-9]{2}\$\") { \$var(dest) = \"cs\"; return; }"
	for o in $OPERATORS; do
		[ "$o" = "$OP" ] && continue
		v=${o^^}_IMS_DOMAIN; dom=${!v}
		v1=${o^^}_MSISDN_PREFIX; v2=${o^^}_CS_MSISDN_PREFIX
		for pre in "${!v1}" "${!v2}"; do
			echo "	if (\$var(num) =~ \"^${pre}[0-9]{2}\$\") { \$var(dest) = \"operator\"; \$var(dest_domain) = \"$dom\"; return; }"
		done
	done
	echo "	if (\$var(num) =~ \"^${PSTN_PREFIX}[0-9]{2}\$\") { \$var(dest) = \"pstn\"; return; }"
	# the interconnection with the other service providers: their numbers and the service numbers of this operator
	if [ -n "$SLEVOOSP_IP" ]; then
		echo "	if (\$var(num) =~ \"^${SVC_PREFIX}[0-9]{2}\$\") { \$var(dest) = \"service\"; return; }"
		echo "	if (\$var(num) =~ \"^${PROVIDER_PREFIX}[0-9]{2}\$\") { \$var(dest) = \"provider\"; return; }"
	fi
	# any other national fixed-line number (e.g. incomplete) to the BGCF: the PSTN tells what is wrong with it
	echo "	if (\$var(num) =~ \"^${PSTN_PREFIX:0:4}[0-9]+\$\") { \$var(dest) = \"pstn\"; return; }"
	echo "}"
} > /etc/opensips/numbering.cfg
# VoNR Emulator: the SIP digest passwords of the subscribers whose originating requests are authenticated
# (route[digest_user]:
# true for them, with their password in $avp(password))
{
	echo "# subscribers authenticated with SIP digest (written by scscf_init.sh from DIGEST_USERS of /etc/lab.env)"
	echo "route[digest_user] {"
	for e in $DIGEST_USERS; do
		echo "	if (\$var(user) == \"${e%%:*}\") { \$avp(password) = \"${e#*:}\"; return(1); }"
	done
	echo "	return(-1);"
	echo "}"
} > /etc/opensips/digest.cfg
exec opensips -f /etc/opensips/opensips.cfg -F "$@"
