# UDM (Open5GS) of the operator
lab_nf udm
lab_gw "$ROUTER_SBI_IP"
cd /open5gs || exit 1
export COMPONENT_NAME=udm
lab_start udm /open5gs_init.sh
