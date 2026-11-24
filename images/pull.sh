#!/usr/bin/env bash
# pull.sh: the images of the lab built by the GitLab CI (.gitlab-ci.yml, images/ci.sh), downloaded and named as in
# lab/lab.conf (5g-sip/<name>:1.0), instead of building them.
#
#   images/pull.sh registry REPO [image...]   from the Container Registry of the project: REPO/<name>:<tag>
#                                             (REPO as in Deploy > Container Registry, e.g. host:5050/group/project;
#                                             docker login to the registry first)
#   images/pull.sh packages [image...]        from the Package Registry of the project (generic package
#                                             5g-sip-images): GITLAB_TOKEN, a token with the read_api scope
#     -t, --tag TAG       tag of the images, version of the package (default: the tag of lab.conf)
#     --gitlab URL        GitLab server (default: that of the origin remote)
#     --project PATH      project, group/name (default: that of the origin remote)
#     --cacert FILE       CA certificate of the GitLab server (packages)
#     -k, --insecure      no verification of the certificate of the GitLab server (packages)
# No names: all the images of images/build.sh.
set -euo pipefail
DIR=$(cd "$(dirname "$0")" && pwd)

FMT=$(sed -nE 's/^IMAGE = "([^"]+)"$/\1/p' "$DIR/../py/topology.py")
[[ $FMT == *"{}"*:* ]] || { echo "IMAGE not found in py/topology.py" >&2; exit 1; }
local_name() { echo "${FMT//\{\}/$1}"; }
PACKAGE=5g-sip-images

mode=${1:-}
[[ $mode == registry || $mode == packages ]] || { sed -n '2,/^[^#]/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
shift
REPO=''
if [[ $mode == registry ]]; then
	REPO=${1:?REPO: the address of the Container Registry of the project}
	REPO=${REPO%/}
	shift
fi
TAG=${FMT##*:} GITLAB='' PROJECT=''
CURL=(curl -fSL --progress-bar)
IMAGES=()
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
((${#IMAGES[@]})) || mapfile -t IMAGES < <("$DIR/build.sh" --list)

if [[ $mode == registry ]]; then
	for img in "${IMAGES[@]}"; do
		echo "==> $REPO/$img:$TAG -> $(local_name "$img")"
		docker pull -q "$REPO/$img:$TAG"
		docker tag "$REPO/$img:$TAG" "$(local_name "$img")"
	done
	exit 0
fi

# packages: server and project from the origin remote (https://host/group/name.git or git@host:group/name.git)
if [[ -z $GITLAB || -z $PROJECT ]]; then
	origin=$(git -C "$DIR" remote get-url origin 2> /dev/null || true)
	origin=${origin%.git}
	case $origin in
		http://* | https://*) host=${origin#*://}; scheme=${origin%%://*}; path=${host#*/}; host=${host%%/*}; host=${host#*@} ;;
		*@*:*) host=${origin#*@}; path=${host#*:}; host=${host%%:*}; scheme=https ;;
		*) echo "no origin remote: --gitlab URL --project PATH" >&2; exit 2 ;;
	esac
	GITLAB=${GITLAB:-$scheme://$host}
	PROJECT=${PROJECT:-$path}
fi
: "${GITLAB_TOKEN:?GITLAB_TOKEN: a token of GitLab with the read_api scope}"
api="$GITLAB/api/v4/projects/${PROJECT//\//%2F}/packages/generic/$PACKAGE/$TAG"
for img in "${IMAGES[@]}"; do
	echo "==> $PROJECT: $PACKAGE $TAG $img.tar.gz -> $(local_name "$img")"
	loaded=$("${CURL[@]}" -H "PRIVATE-TOKEN: $GITLAB_TOKEN" "$api/$img.tar.gz" | gunzip | docker load)
	echo "$loaded"
	# an archive written by Buildah also names the image localhost/<name>: only the name of lab.conf stays
	sed -n 's/^Loaded image: //p' <<< "$loaded" | while read -r name; do
		[[ $name == "$(local_name "$img")" ]] || docker rmi "$name" > /dev/null
	done
done
