# PCSCF (OpenSIPS) of the operator
lab_nf pcscf
lab_gw "$ROUTER_IMS_IP"
lab_dns
export COMPONENT_NAME=pcscf DEPLOY_MODE=5G
lab_start pcscf /opensips_init.sh
