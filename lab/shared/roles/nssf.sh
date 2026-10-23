# NSSF (Open5GS) of the operator
lab_nf nssf
lab_gw "$ROUTER_SBI_IP"
cd /open5gs || exit 1
export COMPONENT_NAME=nssf
lab_start nssf /open5gs_init.sh
