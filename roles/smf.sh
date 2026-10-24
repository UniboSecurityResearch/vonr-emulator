# SMF (Open5GS) of the operator, 5G SA: the ims DNN with its P-CSCF
lab_nf smf
lab_gw "$ROUTER_SBI_IP"
cd /open5gs || exit 1
export COMPONENT_NAME=smf DEPLOY_MODE=5G
lab_start smf /open5gs_init.sh
