# SEPP (Open5GS) of the operator: on the sbi segment for the NFs of the operator, and on the inter-operator network
# for the N32 with the SEPPs of the other operators (5G roaming). It starts when the SCP of the operator answers, and
# again if it exits: a handshake of a peer SEPP that arrives while it is starting can stop it (an assertion of the
# SEPP state machine of Open5GS v2.8)
lab_nf sepp
lab_gw "$ROUTER_SBI_IP"
lab_start sepp bash -c 'source /etc/lab-functions.sh
	lab_wait_tcp "$SCP_IP" 7777
	exec lab_supervise /mnt/sepp/sepp_init.sh'
