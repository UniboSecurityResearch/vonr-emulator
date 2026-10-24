# SCSCF (OpenSIPS) of the operator
lab_nf scscf
lab_gw "$ROUTER_IMS_IP"
lab_dns
export COMPONENT_NAME=scscf DEPLOY_MODE=5G
lab_start scscf /opensips_init.sh
