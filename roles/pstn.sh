# PSTN emulator on the inter-operator network: fixed-line subscribers reached through the gateways (MGCF) of the
# operators, whose IMS segments it reaches through their routers (/opt/lab/py/nf/pstn.py)
for o in $OPERATORS; do
	ip route replace "$(lab_op_var "$o" IMS_NET)" via "$(lab_op_var "$o" ROUTER_IPX_IP)"
done
lab_start pstn lab_supervise python3 -u /opt/lab/py/nf/pstn.py
