# AUSF (Open5GS) of the operator
lab_nf ausf
lab_gw "$ROUTER_SBI_IP"
cd /open5gs || exit 1
export COMPONENT_NAME=ausf
lab_start ausf /open5gs_init.sh
