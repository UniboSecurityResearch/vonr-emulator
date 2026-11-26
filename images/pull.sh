#!/usr/bin/env bash
# pull.sh: downloads the published images of the lab, for the platform of this machine (amd64 or arm64), and names
# them as in lab/lab.conf (vonr/<name>:1.0), instead of building them. They are in the container registry of the
# GitHub repository, ghcr.io/unibosecurityresearch/vonr-emulator/<name>:<tag>, where .github/workflows/images.yml
# publishes them; public, no login needed.
#
#   images/pull.sh [options] [image...]      no names: all nine
#     -t, --tag TAG       tag of the images (default: the tag of lab.conf)
#     --repo REPO         another registry: REPO/<name>:<tag> (docker login to it first if it is private)
set -euo pipefail
# shellcheck source=images/lib.sh
source "$(dirname "$0")/lib.sh"

REPO=$REGISTRY IMAGES=()
while [[ $# -gt 0 ]]; do
	case $1 in
		-t | --tag) TAG=$2; shift 2 ;;
		--repo) REPO=${2%/}; shift 2 ;;
		-h | --help) sed -n '2,/^[^#]/s/^# \{0,1\}//p' "$0"; exit 0 ;;
		-*) echo "unknown option $1" >&2; exit 2 ;;
		*) IMAGES+=("$1"); shift ;;
	esac
done
((${#IMAGES[@]})) || IMAGES=("${ALL[@]}")
check_images "${IMAGES[@]}"

for img in "${IMAGES[@]}"; do
	echo "==> $REPO/$img:$TAG -> $(local_name "$img")"
	docker pull -q "$REPO/$img:$TAG"
	docker tag "$REPO/$img:$TAG" "$(local_name "$img")"
	docker rmi "$REPO/$img:$TAG" > /dev/null
done
