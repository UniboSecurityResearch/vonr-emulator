#!/usr/bin/env bash
# build.sh: builds the Docker images of the lab from the Dockerfiles of images/, with the names of lab/lab.conf
# (vonr/<name>:1.0).
#
#   images/build.sh [options] [image...]      no names: all nine, the fastest first
#     --platform LIST      the platforms, e.g. linux/amd64,linux/arm64 (default: that of this machine). The images to
#                          publish have both (images/push.sh); a platform other than that of the machine is
#                          built with QEMU emulation, many times slower
#     --no-cache           without the build cache
#     --pull               updated base images
#     -k, --keep-going     on an error, goes on with the next images
#     -l, --list           the images
# The log of each build is in images/logs/<name>.log.
set -euo pipefail
# shellcheck source=images/lib.sh
source "$(dirname "$0")/lib.sh"
cd "$DIR"

EXTRA=() IMAGES=() KEEP_GOING=0 PLATFORM=''
while [[ $# -gt 0 ]]; do
	case $1 in
		--platform) PLATFORM=$2; shift 2 ;;
		--no-cache | --pull) EXTRA+=("$1"); shift ;;
		-k | --keep-going) KEEP_GOING=1; shift ;;
		-l | --list) printf '%s\n' "${ALL[@]}"; exit 0 ;;
		-h | --help) sed -n '2,/^[^#]/s/^# \{0,1\}//p' "$0"; exit 0 ;;
		-*) echo "unknown option $1" >&2; exit 2 ;;
		*) IMAGES+=("$1"); shift ;;
	esac
done
((${#IMAGES[@]})) || IMAGES=("${ALL[@]}")
check_images "${IMAGES[@]}"

docker info > /dev/null 2>&1 || { echo "no answer from the Docker daemon (is the user in the docker group?)" >&2; exit 1; }
if [[ -n $PLATFORM ]]; then
	# an image with several platforms needs the containerd image store of Docker
	if [[ $PLATFORM == *,* ]] && ! docker info -f '{{.DriverStatus}}' | grep -q containerd.snapshotter; then
		echo "--platform $PLATFORM: Docker needs the containerd image store (docs/images.md)" >&2
		exit 1
	fi
	EXTRA+=(--platform "$PLATFORM")
fi

mkdir -p logs
declare -A RESULT DURATION
failed=0
for img in "${IMAGES[@]}"; do
	ref=$(local_name "$img")
	echo "==> build $ref${PLATFORM:+ ($PLATFORM)} (log: images/logs/$img.log)"
	start=$(date +%s)
	if docker build "${EXTRA[@]}" -t "$ref" "$img" > "logs/$img.log" 2>&1; then
		RESULT[$img]=ok
	else
		RESULT[$img]=ERROR
		failed=1
		tail -n 30 "logs/$img.log" >&2
	fi
	DURATION[$img]=$(($(date +%s) - start))
	((failed == 0 || KEEP_GOING)) || break
done

echo
printf '%-10s %-6s %s\n' image result duration
for img in "${IMAGES[@]}"; do
	[[ -n ${RESULT[$img]:-} ]] && printf '%-10s %-6s %ss\n' "$img" "${RESULT[$img]}" "${DURATION[$img]}"
done
exit $failed
