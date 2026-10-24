# UEs of the operator: UERANSIM with UE_COUNT UEs in one process (IMSIs from UE1_IMSI on, one ims PDU session
# each on uesimtun0, uesimtun1...), restarted if it exits, and their IMS clients (ue-agent)
lab_nf ue ueransim
lab_tun
export COMPONENT_NAME=ueransim-ue
lab_start nr-ue bash -c 'while true; do /mnt/ueransim/ueransim-ue_init.sh -n "$UE_COUNT"; echo "[nr-ue] exited, restarting"; sleep 5; done'
lab_start ue-agent lab_supervise python3 -u /opt/lab/py/nf/ue_agent.py
