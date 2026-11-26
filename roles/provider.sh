# Another service provider on the inter-operator network: its subscribers, reached through the SLEVOOSPs of the
# operators, whose IMS segments it reaches through their routers (/opt/lab/py/nf/provider.py)
for o in $OPERATORS; do
	ip route replace "$(lab_op_var "$o" IMS_NET)" via "$(lab_op_var "$o" ROUTER_IPX_IP)"
done
lab_start provider lab_supervise python3 -u /opt/lab/py/nf/provider.py
