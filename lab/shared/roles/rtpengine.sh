# RTPEngine of the operator: media of the UEs anchored by the P-CSCF (userspace forwarding, ports 49000-50000)
lab_nf rtpengine
lab_gw "$ROUTER_IMS_IP"
export TABLE=-1 INTERFACE="$RTPENGINE_IP" LISTEN_NG="$RTPENGINE_IP:2223" \
	PIDFILE=/run/ngcp-rtpengine-daemon.pid PORT_MAX=50000 PORT_MIN=49000 NO_FALLBACK=no TOS=184
lab_start rtpengine bash /mnt/rtpengine/rtpengine_init.sh
