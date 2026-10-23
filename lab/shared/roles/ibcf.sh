# IBCF of the operator: on its IMS segment and on the inter-operator network, where it meets the IBCFs of the
# other operators (/shared/py/nf/ibcf.py)
lab_gw "$ROUTER_IMS_IP"
lab_dns
lab_start ibcf lab_supervise python3 -u /shared/py/nf/ibcf.py
