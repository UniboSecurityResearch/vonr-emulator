# NRF (Open5GS) of the operator
lab_nf nrf
lab_gw "$ROUTER_SBI_IP"
cd /open5gs || exit 1
export COMPONENT_NAME=nrf
lab_start nrf /open5gs_init.sh
