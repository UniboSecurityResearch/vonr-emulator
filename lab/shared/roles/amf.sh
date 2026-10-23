# AMF (Open5GS) of the operator: N2 towards the gNB on the ran segment. It starts when the other NFs are
# registered in the NRF and the subscribers are in the UDR: before then the NG Setup fails and the gNB retries
lab_nf amf
lab_gw "$ROUTER_SBI_IP"
cd /open5gs || exit 1
export COMPONENT_NAME=amf
lab_start amf bash -c 'source /etc/lab-functions.sh
	echo "[amf] waiting for the core and the subscriber provisioning"
	lab_wait_core
	echo "[amf] core ready ($(date +%T)), starting"
	exec /open5gs_init.sh'
