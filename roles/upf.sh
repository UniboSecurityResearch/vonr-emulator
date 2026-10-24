# UPF (Open5GS) of the operator: N3 towards the gNB, N4, N6 towards the router (UE pool <-> IMS)
lab_nf upf
lab_gw "$ROUTER_N6_IP"
lab_tun
cd /open5gs || exit 1
export COMPONENT_NAME=upf
lab_start upf /open5gs_init.sh
