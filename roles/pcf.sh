# PCF (Open5GS) of the operator, data on MongoDB
lab_nf pcf
lab_gw "$ROUTER_SBI_IP"
lab_wait_tcp "$MONGO_IP" 27017
cd /open5gs || exit 1
export COMPONENT_NAME=pcf
lab_start pcf /open5gs_init.sh
