# ICSCF (OpenSIPS) of the operator
lab_nf icscf
lab_gw "$ROUTER_IMS_IP"
lab_dns
export COMPONENT_NAME=icscf DEPLOY_MODE=5G
lab_start icscf /opensips_init.sh
