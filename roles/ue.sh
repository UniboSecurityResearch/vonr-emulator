# UEs of the operator: UERANSIM with UE_COUNT UEs in one process (IMSIs from UE1_IMSI on, one ims PDU session
# each on uesimtun0, uesimtun1...), restarted if it exits or if a UE has no session (lab_nr_ue), and their IMS
# clients (ue-agent)
lab_nf ue ueransim
lab_tun
export COMPONENT_NAME=ueransim-ue
lab_start nr-ue lab_nr_ue "$UE_COUNT"
lab_start ue-agent lab_supervise python3 -u /opt/lab/py/nf/ue_agent.py
