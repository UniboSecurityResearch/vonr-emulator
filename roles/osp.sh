# OSP clearinghouse on the inter-operator network: authorisation and usage of the calls between the providers
# (/opt/lab/py/nf/osp.py); it answers the SLEVOOSPs of the operators through their routers
for o in $OPERATORS; do
	ip route replace "$(lab_op_var "$o" IMS_NET)" via "$(lab_op_var "$o" ROUTER_IPX_IP)"
done
lab_start osp lab_supervise python3 -u /opt/lab/py/nf/osp.py
