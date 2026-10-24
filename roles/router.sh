# Core router of the operator: sbi, n6 (the UE pool behind the UPF), ims and the inter-operator network.
# Across ipx it reaches only the IMS segments of the other operators (media between their RTPEngines and
# the gateways) and the PSTN emulator: the 5G cores and the UE pools stay private to each operator
ip route replace "$UE_IPV4_IMS" via "$UPF_N6_IP"
ip route replace "$UE_IPV4_INTERNET" via "$UPF_N6_IP"
for o in $OPERATORS; do
	[ "$o" = "$OP" ] && continue
	ip route replace "$(lab_op_var "$o" IMS_NET)" via "$(lab_op_var "$o" ROUTER_IPX_IP)"
done
