#!/bin/bash
# Provisioning of the IMS subscribers in PyHSS through the REST API.
#
# Performs four calls for every UE of the operator (UE1..UE<UE_COUNT> of /etc/lab.env):
#   1. PUT /apn/            -> APNs "internet" and "ims" (AMBR 0: QoS left to the 5GC)
#   2. PUT /auc/            -> K/OPc/AMF/SQN keys of the subscriber
#   3. PUT /subscriber/     -> IMSI + auc_id + apn_list + MSISDN
#   4. PUT /ims_subscriber/ -> IMS profile with the serving S-CSCF
# Idempotent: objects that already exist are not created again.
#
# Manual use (inside the pyhss device):  bash /mnt/pyhss/provision.sh
set -u
# the parameters of the startup, or /etc/lab.env when run by hand
[ -n "${MCC:-}" ] || { set -a; . /etc/lab.env; set +a; }

[ ${#MNC} == 3 ] && IMS_DOMAIN="ims.mnc${MNC}.mcc${MCC}.3gppnetwork.org" || IMS_DOMAIN="ims.mnc0${MNC}.mcc${MCC}.3gppnetwork.org"
API=${PYHSS_API:-http://127.0.0.1:8080}

log() { echo "[pyhss-provision] $*" >&2; }

# PUT JSON and print the requested field of the response
put() { # put <path> <json> <field>
	curl -s -X PUT "$API$1" -H 'Content-Type: application/json' -d "$2" | jq -r ".$3"
}

log "waiting for the PyHSS REST API on $API ..."
until curl -sf "$API/apn/list" >/dev/null 2>&1; do sleep 3; done

apn_id() { # apn_id <name>: id of the APN, creating it if missing
	local id
	id=$(curl -s "$API/apn/list" | jq -r ".[] | select(.apn == \"$1\") | .apn_id" | head -n1)
	if [ -z "$id" ]; then
		id=$(put /apn/ "{\"apn\": \"$1\", \"apn_ambr_dl\": 0, \"apn_ambr_ul\": 0}" apn_id)
		log "created APN $1 (apn_id=$id)"
	fi
	echo "$id"
}

APN_INTERNET=$(apn_id internet)
APN_IMS=$(apn_id ims)

# the UEs of the operator and its subscribers roaming in other networks (HSS_SUB_COUNT)
for ((n = 1; n <= ${HSS_SUB_COUNT:-$UE_COUNT}; n++)); do
	UE=UE$n
	imsi_var=${UE}_IMSI; msisdn_var=${UE}_MSISDN; ki_var=${UE}_KI; op_var=${UE}_OPC; amf_var=${UE}_AMF
	IMSI=${!imsi_var}; MSISDN=${!msisdn_var}; KI=${!ki_var}; OPC=${!op_var}; AMF=${!amf_var}
	# iFC template of the user: default_ifc.xml (MMTel), bcc_ifc.xml for the members of the BCC group (UE<n>_IFC)
	ifc_var=${UE}_IFC; IFC=${!ifc_var:-default_ifc.xml}
	[ -n "$IMSI" ] || continue

	AUC_ID=$(curl -s "$API/auc/imsi/$IMSI" | jq -r '.auc_id // empty')
	if [ -z "$AUC_ID" ]; then
		AUC_ID=$(put /auc/ "{\"ki\": \"$KI\", \"opc\": \"$OPC\", \"amf\": \"$AMF\", \"sqn\": 0, \"imsi\": \"$IMSI\"}" auc_id)
		log "$IMSI: created AUC (auc_id=$AUC_ID)"
	else
		# persistent database (DB_PERSIST=1): keys realigned with /etc/lab.env, SQN unchanged
		curl -s -X PATCH "$API/auc/$AUC_ID" -H 'Content-Type: application/json' \
			-d "{\"ki\": \"$KI\", \"opc\": \"$OPC\", \"amf\": \"$AMF\", \"imsi\": \"$IMSI\"}" >/dev/null
		log "$IMSI: AUC already present (auc_id=$AUC_ID), keys updated"
	fi

	if ! curl -s "$API/subscriber/imsi/$IMSI" | jq -e '.subscriber_id' >/dev/null 2>&1; then
		SUB_ID=$(put /subscriber/ "{\"imsi\": \"$IMSI\", \"enabled\": true, \"auc_id\": $AUC_ID,
			\"default_apn\": $APN_INTERNET, \"apn_list\": \"$APN_INTERNET,$APN_IMS\",
			\"msisdn\": \"$MSISDN\", \"ue_ambr_dl\": 0, \"ue_ambr_ul\": 0}" subscriber_id)
		log "$IMSI: created SUBSCRIBER (subscriber_id=$SUB_ID, MSISDN $MSISDN)"
	fi

	if ! curl -s "$API/ims_subscriber/ims_subscriber_imsi/$IMSI" | jq -e '.ims_subscriber_id' >/dev/null 2>&1; then
		IMS_ID=$(put /ims_subscriber/ "{\"imsi\": \"$IMSI\", \"msisdn\": \"$MSISDN\", \"sh_profile\": \"string\",
			\"scscf_peer\": \"scscf.$IMS_DOMAIN\", \"msisdn_list\": \"[$MSISDN]\",
			\"ifc_path\": \"$IFC\", \"scscf\": \"sip:scscf.$IMS_DOMAIN:6060\",
			\"scscf_realm\": \"$IMS_DOMAIN\"}" ims_subscriber_id)
		log "$IMSI: created IMS_SUBSCRIBER (ims_subscriber_id=$IMS_ID)"
	else
		# persistent database: iFC template realigned with the configuration
		IMS_ID=$(curl -s "$API/ims_subscriber/ims_subscriber_imsi/$IMSI" | jq -r '.ims_subscriber_id')
		curl -s -X PATCH "$API/ims_subscriber/$IMS_ID" -H 'Content-Type: application/json' \
			-d "{\"imsi\": \"$IMSI\", \"ifc_path\": \"$IFC\"}" >/dev/null
	fi
done

log "provisioning completed"
