#!/usr/bin/env bash
# capture.sh: captures of the SIP signalling of the IMS network functions of every operator, as the passive
# probes of an operator's core see it.
#
#   ./scripts/capture.sh start <run>   tcpdump on every IMS network function (P/I/S-CSCF, application servers,
#                                      gateways, MSC server, IBCF, SLEVOOSP, LBIMP):
#                                      lab/shared/runs/<run>/pcap/<device>.pcap
#   ./scripts/capture.sh stop <run>    stops the captures (files left to the owner of the lab folder)
#
# Every device captures only what it sends (-Q out) on all its interfaces: each message of the core is in the
# captures once, at its sender, also when the network loses it afterwards; the messages of the UEs, of the
# PSTN emulator and of the other operators towards this network are in the captures of their receivers' replies
# only (they are not network functions of the dataset). SIP over UDP and TCP on 5060 (P-CSCF, application
# servers, IBCF), 5070 (conference focus), 4060 (I-CSCF) and 6060 (S-CSCF), with the IP fragments of the large messages.
source "$(dirname "$0")/lib.sh"

ROLES="pcscf icscf scscf mtas asli mrf gtw msc ibcf ecscf bccas atcf slevoosp lbimp"
FILTER='((udp or tcp) and (port 5060 or port 5070 or port 4060 or port 6060)) or (ip[6:2] & 0x1fff != 0)'

devices() {
	local op r
	for op in $(sed -nE 's/^OPERATORS="?([^"]*)"?$/\1/p' "$LAB_DIR/shared/env/common.env"); do
		# the devices of the lab (SLEVOOSP and LBIMP only in the operators interconnected with other providers)
		for r in $ROLES; do [ -f "$LAB_DIR/${op}_$r.startup" ] && echo "${op}_$r"; done
	done
}

case "${1:-}" in
	start)
		run=${2:?run}
		# the folders of the run belong to the user of the lab folder (the devices write in them as root)
		mkdir -p "$LAB_DIR/shared/runs/$run/"{pcap,events,plan}
		for d in $(devices); do
			ksh "$d" "nohup tcpdump -i any -Q out -U -s 0 -w /shared/runs/$run/pcap/$d.pcap \
				'$FILTER' > /var/log/capture.log 2>&1 & echo \$! > /run/capture.pid" || warn "no capture on $d"
		done
		# tcpdump opens the file and starts within a fraction of a second
		for d in $(devices); do
			for _ in 1 2 3 4 5 6 7 8 9 10; do
				[[ -s "$LAB_DIR/shared/runs/$run/pcap/$d.pcap" ]] && break
				sleep 0.2
			done
		done
		ok "captures of run $run started on $(devices | wc -l) network functions"
		;;
	stop)
		run=${2:?run}
		for d in $(devices); do
			ksh "$d" '[ -f /run/capture.pid ] && kill -INT "$(cat /run/capture.pid)" 2>/dev/null; rm -f /run/capture.pid' || true
		done
		sleep 1
		owner=$(stat -c '%u:%g' "$LAB_DIR/shared")
		ksh "$(devices | head -n1)" "chown -R $owner /shared/runs/$run" 2>/dev/null || true
		ok "captures of run $run stopped: lab/shared/runs/$run/pcap/"
		;;
	*)
		sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'
		exit 2
		;;
esac
