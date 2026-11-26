#!/usr/bin/env bash
# status.sh: state of the running lab - the processes of the network functions of every operator, the NG Setup of
# the gNBs and the IMS registrations of the UEs and of the roamers (last result of each client).
#   ./scripts/status.sh
source "$(dirname "$0")/lib.sh"

ops=$(sed -nE 's/^OPERATORS="?([^"]*)"?$/\1/p' "$LAB_DIR/shared/env/common.env")
n=$(running_devices | wc -l)
[[ $n -gt 0 ]] || die "the lab is not running (./vonr start)"
info "$n devices running"
rc=0
check() { # check <device> <description> <shell test>
	if ksh "$1" "$3" > /dev/null 2>&1; then ok "$1: $2"; else ko "$1: $2"; rc=1; fi
}
for op in $ops; do
	info "Operator ${op^^}"
	for nf in nrf scp ausf udm udr pcf bsf nssf smf amf upf sepp; do
		check "${op}_$nf" "open5gs-${nf}d" "pgrep -f open5gs-${nf}d"
	done
	check "${op}_gnb" "NG Setup" "grep -q 'NG Setup procedure is successful' /var/log/nr-gnb.log"
	for nf in pcscf icscf scscf; do check "${op}_$nf" "OpenSIPS" "pgrep -x opensips"; done
	check "${op}_rtpengine" "media watchdog" "pgrep -f '^python3 -u /opt/lab/py/nf/media_watchdog.py'"
	check "${op}_hss" "PyHSS" "pgrep -f hssService.py"
	for nf in mtas asli mrf gtw msc ibcf ecscf bccas atcf slevoosp lbimp svcp; do
		# SLEVOOSP, LBIMP and the service platforms only in the operators interconnected with other providers
		[ -f "$LAB_DIR/${op}_$nf.startup" ] || continue
		check "${op}_$nf" "$nf.py" "pgrep -f '^python3 -u /opt/lab/py/nf/$nf.py'"
	done
	for dev in "${op}_ue" "${op}_roam"; do
		running_devices | grep -qx "$dev" || continue
		res=$(ksh "$dev" "python3 - <<'PY'
import json
last = {}
for line in open('/var/log/$dev-events.jsonl'):
    e = json.loads(line)
    if e.get('kind') == 'register':
        last[e['ue']] = e.get('code')
print(sum(1 for c in last.values() if c == 200), len(last))
PY" 2>/dev/null)
		read -r good _ <<< "${res:-0 0}"
		# the clients the device must have (UE_COUNT, ROAM_COUNT), not only those that have tried to register:
		# ue-agent follows the plan of a run only when all its UEs have their ims session
		var=UE_COUNT
		[[ $dev == *_roam ]] && var=ROAM_COUNT
		total=$(sed -nE "s/^$var=\"?([0-9]+)\"?$/\1/p" "$LAB_DIR/shared/env/$op.env")
		if [[ ${total:-0} -gt 0 && $good == "$total" ]]; then ok "$dev: $good/$total IMS clients registered"
		else ko "$dev: $good/$total IMS clients registered"; rc=1; fi
	done
done
for nf in pstn osp provider; do
	check "$nf" "$nf.py" "pgrep -f '^python3 -u /opt/lab/py/nf/$nf.py'"
done
exit $rc
