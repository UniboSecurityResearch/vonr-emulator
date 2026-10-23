# SCP (Open5GS) of the operator
lab_nf scp
lab_gw "$ROUTER_SBI_IP"
cd /open5gs || exit 1
export COMPONENT_NAME=scp
lab_start scp /open5gs_init.sh
