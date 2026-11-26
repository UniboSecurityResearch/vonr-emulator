# UEs of the subscribers of other operators roaming in this network: UERANSIM with the USIM of their home operator (5G
# roaming: the AMF of this network has them authenticated by their home network through the SEPPs, and this network
# serves their ims PDU session, local breakout), one process per home operator (ROAM_GROUPS, consecutive IMSIs), and
# their IMS clients (ue-agent --roamers), which register to their home IMS through the P-CSCF of this network and the
# IBCFs (IMS roaming, local breakout)
lab_nf ue ueransim
lab_tun
export COMPONENT_NAME=ueransim-ue
for g in $ROAM_GROUPS; do
	m=${g%%:*} n=${g#*:}
	ips=""
	for ((k = m; k < m + n; k++)); do
		v=ROAM${k}_IPV4_IMS
		ips+="${ips:+|}${!v//./\\.}"
	done
	(
		for f in IMSI KI OPC IMEI IMEISV; do v=ROAM${m}_$f; export "UE1_$f=${!v}"; done
		export UE1_AMF=8000 UE_CONFIG=ueransim-ue-$m
		v=ROAM${m}_MCC; export MCC=${!v}
		v=ROAM${m}_MNC; export MNC=${!v}
		lab_start "nr-ue-$m" lab_nr_ue "$n" "$ips"
	)
done
lab_start ue-agent lab_supervise python3 -u /opt/lab/py/nf/ue_agent.py --roamers
