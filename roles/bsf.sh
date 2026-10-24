# BSF (Open5GS) of the operator, data on MongoDB
lab_nf bsf
lab_gw "$ROUTER_SBI_IP"
lab_wait_tcp "$MONGO_IP" 27017
cd /open5gs || exit 1
export COMPONENT_NAME=bsf
lab_start bsf /open5gs_init.sh
