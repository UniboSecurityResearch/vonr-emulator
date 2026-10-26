#!/usr/bin/env bash
# restart-nf.sh: restarts network functions of the lab after a change of their code or configuration (development)
#   ./scripts/restart-nf.sh [role...]   Python: ue roam mtas asli mrf gtw msc ibcf ecscf bccas atcf pstn, rtpengine
#                                      (its media watchdog) (default: all of them);
#                                      OpenSIPS: pcscf icscf scscf (a restarted S-CSCF or P-CSCF forgets the
#                                      registrations: restart ue and roam as well)
# The folders of the devices are written again from nf/ and py/ (scripts/genlab.py --devices) and copied into the
# running devices before the restart, as Kathara does when a device starts.
source "$(dirname "$0")/lib.sh"
roles=("$@")
((${#roles[@]})) || roles=(ue roam mtas asli mrf gtw msc ibcf ecscf bccas atcf pstn rtpengine)
python3 "$ROOT_DIR/scripts/genlab.py" --devices > /dev/null || die "genlab.py --devices failed"
# push <device>: lab/<device>/ into / of the running device
push() {
	local id
	id=$(kcontainer "$1")
	[[ -n $id ]] || { ko "$1 is not running"; return 1; }
	tar -C "$LAB_DIR/$1" -cf - . | docker exec -i "$id" tar -C / -xf -
}
ops=$(sed -nE 's/^OPERATORS="?([^"]*)"?$/\1/p' "$LAB_DIR/shared/env/common.env")
for r in "${roles[@]}"; do
	prog=$r
	[[ $r == ue || $r == roam ]] && prog=ue_agent
	[[ $r == rtpengine ]] && prog=media_watchdog
	# the devices of the role that the lab has (e.g. <op>_roam only in the networks visited by roamers)
	devs=$([[ $r == pstn ]] && echo pstn || for o in $ops; do
		grep -q "^${o}_$r\[" "$LAB_DIR/lab.conf" && echo "${o}_$r"
	done)
	for d in $devs; do
		push "$d" || continue
		case $r in
			pcscf | icscf | scscf)
				ksh "$d" "pkill -x opensips; sleep 1; source /etc/lab-functions.sh; lab_nf $r; \
					COMPONENT_NAME=$r DEPLOY_MODE=5G lab_start $r /opensips_init.sh"
				# the init waits for MySQL and 10 s more; then OpenSIPS must be running
				for _ in $(seq 1 30); do
					sleep 1
					ksh "$d" "pgrep -x opensips > /dev/null" && break
				done
				if ksh "$d" "sleep 2; pgrep -x opensips > /dev/null"; then
					ok "$d: OpenSIPS restarted"
				else
					ko "$d: OpenSIPS not running"
					ksh "$d" "grep -E 'CRITICAL|ERROR' /var/log/$r.log | tail -5"
				fi ;;
			*)
				# the supervisor of the device (lab_supervise) starts it again
				# the BCCAS device runs the conference focus too
				[[ $r == bccas ]] && ksh "$d" "pkill -f '^python3 -u /opt/lab/py/nf/bccas_focus.py'"
				ksh "$d" "pkill -f '^python3 -u /opt/lab/py/nf/$prog.py'" && ok "$d: $prog restarted" ;;
		esac
	done
done
