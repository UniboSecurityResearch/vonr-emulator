#!/usr/bin/env bash
# pull.sh: downloads the published images of the lab (images/push.sh), for the platform of this machine (amd64 or
# arm64), and names them as in lab/lab.conf (vonr/<name>:1.0), instead of building them.
#
#   images/pull.sh packages [image...]        from the Package Registry of the GitLab project (generic package
#                                             vonr-images): GITLAB_TOKEN, a token with the read_api scope
#   images/pull.sh registry REPO [image...]   from a container registry: REPO/<name>:<tag>
#                                             (e.g. ghcr.io/<organization>/vonr; docker login to it first)
#     -t, --tag TAG       tag of the images, version of the package (default: the tag of lab.conf)
#     --gitlab URL        GitLab server (default: that of the origin remote)
#     --project PATH      project, group/name (default: that of the origin remote)
#     --cacert FILE       CA certificate of the GitLab server
#     -k, --insecure      no verification of the certificate of the GitLab server
# No names: all the images.
set -euo pipefail
# shellcheck source=images/lib.sh
source "$(dirname "$0")/lib.sh"

mode=${1:-}
[[ $mode == registry || $mode == packages ]] || { sed -n '2,/^[^#]/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
shift
REPO=''
if [[ $mode == registry ]]; then
	REPO=${1:?REPO: the repository of the registry, e.g. ghcr.io/<organization>/vonr}
	REPO=${REPO%/}
	shift
fi
GITLAB='' PROJECT='' IMAGES=()
CURL=(curl -fSL --progress-bar)
while [[ $# -gt 0 ]]; do
	case $1 in
		-t | --tag) TAG=$2; shift 2 ;;
		--gitlab) GITLAB=${2%/}; shift 2 ;;
		--project) PROJECT=$2; shift 2 ;;
		--cacert) CURL+=(--cacert "$2"); shift 2 ;;
		-k | --insecure) CURL+=(--insecure); shift ;;
		-*) echo "unknown option $1" >&2; exit 2 ;;
		*) IMAGES+=("$1"); shift ;;
	esac
done
((${#IMAGES[@]})) || IMAGES=("${ALL[@]}")
check_images "${IMAGES[@]}"

if [[ $mode == registry ]]; then
	for img in "${IMAGES[@]}"; do
		echo "==> $REPO/$img:$TAG -> $(local_name "$img")"
		docker pull -q "$REPO/$img:$TAG"
		docker tag "$REPO/$img:$TAG" "$(local_name "$img")"
		docker rmi "$REPO/$img:$TAG" > /dev/null
	done
	exit 0
fi

gitlab_from_origin
: "${GITLAB_TOKEN:?GITLAB_TOKEN: a token of GitLab with the read_api scope}"
api=$(package_url)
arch=$(docker version -f '{{.Server.Arch}}')
for img in "${IMAGES[@]}"; do
	echo "==> $PROJECT: $PACKAGE $TAG $img-$arch.tar.gz -> $(local_name "$img")"
	"${CURL[@]}" -H "PRIVATE-TOKEN: $GITLAB_TOKEN" "$api/$img-$arch.tar.gz" | gunzip | docker load -q
done
