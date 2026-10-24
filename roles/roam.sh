# UEs of the subscribers of other operators roaming in this network: UERANSIM with their access subscriptions of this
# network (ACC1..ACC<ROAM_COUNT>, one process, IMSIs from ACC1_IMSI on) and their IMS clients (ue-agent --roamers),
# which register to their home IMS through the P-CSCF of this network and the IBCFs (IMS roaming, local breakout)
lab_nf ue ueransim
lab_tun
export COMPONENT_NAME=ueransim-ue
export UE1_IMSI=$ACC1_IMSI UE1_KI=$ACC1_KI UE1_OPC=$ACC1_OPC UE1_AMF=$ACC1_AMF UE1_IMEI=$ACC1_IMEI UE1_IMEISV=$ACC1_IMEISV
lab_start nr-ue bash -c 'while true; do /mnt/ueransim/ueransim-ue_init.sh -n "$ROAM_COUNT"; echo "[nr-ue] exited, restarting"; sleep 5; done'
lab_start ue-agent lab_supervise python3 -u /opt/lab/py/nf/ue_agent.py --roamers
