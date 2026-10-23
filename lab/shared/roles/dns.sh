# DNS of the IMS domain of the operator; the IMS domains of the other operators resolve to its IBCF
lab_nf dns
lab_gw "$ROUTER_IMS_IP"
SIP_ZONES=""
for o in $OPERATORS; do
	[ "$o" = "$OP" ] || SIP_ZONES="$SIP_ZONES $(lab_op_var "$o" IMS_DOMAIN)=$IBCF_IP:5060"
done
export SIP_ZONES
lab_start dns bash /mnt/dns/dns_init.sh
