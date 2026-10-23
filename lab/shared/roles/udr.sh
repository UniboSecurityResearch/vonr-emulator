# UDR (Open5GS) of the operator, data on MongoDB
lab_nf udr
lab_gw "$ROUTER_SBI_IP"
lab_wait_tcp "$MONGO_IP" 27017
cd /open5gs || exit 1
export COMPONENT_NAME=udr
lab_start udr /open5gs_init.sh
