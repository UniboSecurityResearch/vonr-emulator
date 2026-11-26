#!/usr/bin/env bash
# push.sh: publishes the images of the lab built on this machine, for amd64 and arm64, as REPO/<name>:<tag> with
# both platforms. The images of the repository are built and published by .github/workflows/images.yml on GitHub
# (ghcr.io/unibosecurityresearch/vonr-emulator); this script publishes them from a machine instead (docker login to
# the registry first; for ghcr.io, a token with the write:packages scope). First:
#   images/build.sh --platform linux/amd64,linux/arm64 [image...]
#
#   images/push.sh [options] [image...]      no names: all nine
#     -t, --tag TAG       tag of the images (default: the tag of lab.conf)
#     --repo REPO         the registry (default: ghcr.io/unibosecurityresearch/vonr-emulator)
#     --platform LIST     the platforms (default: linux/amd64,linux/arm64)
set -euo pipefail
# shellcheck source=images/lib.sh
source "$(dirname "$0")/lib.sh"

REPO=$REGISTRY IMAGES=()
while [[ $# -gt 0 ]]; do
	case $1 in
		-t | --tag) TAG=$2; shift 2 ;;
		--repo) REPO=${2%/}; shift 2 ;;
		--platform) PLATFORMS=$2; shift 2 ;;
		-h | --help) sed -n '2,/^[^#]/s/^# \{0,1\}//p' "$0"; exit 0 ;;
		-*) echo "unknown option $1" >&2; exit 2 ;;
		*) IMAGES+=("$1"); shift ;;
	esac
done
((${#IMAGES[@]})) || IMAGES=("${ALL[@]}")
check_images "${IMAGES[@]}"
IFS=, read -ra platforms <<< "$PLATFORMS"

# every image with every platform, before publishing any
for img in "${IMAGES[@]}"; do
	for p in "${platforms[@]}"; do
		docker image inspect --platform "$p" "$(local_name "$img")" > /dev/null 2>&1 ||
			{ echo "$(local_name "$img") without $p: images/build.sh --platform $PLATFORMS $img" >&2; exit 1; }
	done
done

for img in "${IMAGES[@]}"; do
	echo "==> $(local_name "$img") -> $REPO/$img:$TAG ($PLATFORMS)"
	docker tag "$(local_name "$img")" "$REPO/$img:$TAG"
	docker push -q "$REPO/$img:$TAG"
	docker rmi "$REPO/$img:$TAG" > /dev/null
done
