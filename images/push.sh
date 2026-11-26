#!/usr/bin/env bash
# push.sh: publishes the images of the lab built on this machine, for amd64 and arm64, so that the others download
# them (images/pull.sh) instead of building them. First:
#   images/build.sh --platform linux/amd64,linux/arm64 [image...]
#
#   images/push.sh registry REPO [image...]   to a container registry, as REPO/<name>:<tag> with both platforms
#                                             (e.g. ghcr.io/<organization>/vonr; docker login to it first)
#   images/push.sh packages [image...]        to the Package Registry of the GitLab project: generic package
#                                             vonr-images, version <tag>, files <name>-<arch>.tar.gz;
#                                             GITLAB_TOKEN, a token with the api scope
#   images/push.sh packages --check           checks the token, the role on the project (at least Developer) and the
#                                             Package Registry with a test upload, without publishing the images
#     -t, --tag TAG       tag of the images, version of the package (default: the tag of lab.conf)
#     --platform LIST     the platforms (default: linux/amd64,linux/arm64)
#     --gitlab URL        GitLab server (default: that of the origin remote)
#     --project PATH      project, group/name (default: that of the origin remote)
#     --cacert FILE       CA certificate of the GitLab server
#     -k, --insecure      no verification of the certificate of the GitLab server
# No names: all the images. Every upload of a file to the package adds one more (a download takes the last one).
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
GITLAB='' PROJECT='' IMAGES=() CHECK=0
CURL=(curl -fsS)
while [[ $# -gt 0 ]]; do
	case $1 in
		--check) CHECK=1; shift ;;
		-t | --tag) TAG=$2; shift 2 ;;
		--platform) PLATFORMS=$2; shift 2 ;;
		--gitlab) GITLAB=${2%/}; shift 2 ;;
		--project) PROJECT=$2; shift 2 ;;
		--cacert) CURL+=(--cacert "$2"); shift 2 ;;
		-k | --insecure) CURL+=(--insecure); shift ;;
		-*) echo "unknown option $1" >&2; exit 2 ;;
		*) IMAGES+=("$1"); shift ;;
	esac
done

check_gitlab() { # the token, the role on the project, the Package Registry and an upload, without the images
	local base=$GITLAB/api/v4 pid=${PROJECT//\//%2F} out level id
	local auth=(-H "PRIVATE-TOKEN: $GITLAB_TOKEN")
	out=$("${CURL[@]}" "${auth[@]}" "$base/user") || { echo "[KO] token: refused by $GITLAB"; return 1; }
	echo "[OK] token of $(json "$out" 'd["username"]')"
	out=$("${CURL[@]}" "${auth[@]}" "$base/projects/$pid") || { echo "[KO] project $PROJECT: not visible with this token"; return 1; }
	level=$(json "$out" 'max((x or {}).get("access_level", 0) for x in d["permissions"].values())')
	((level >= 30)) || { echo "[KO] role on $PROJECT: access level $level, at least Developer (30) to publish"; return 1; }
	echo "[OK] role on $PROJECT: access level $level (30 Developer, 40 Maintainer, 50 Owner)"
	"${CURL[@]}" "${auth[@]}" "$base/projects/$pid/packages" > /dev/null || { echo "[KO] Package Registry of $PROJECT: disabled"; return 1; }
	echo "[OK] Package Registry"
	printf 'check\n' > "$tmp/check.txt"
	"${CURL[@]}" "${auth[@]}" --upload-file "$tmp/check.txt" "$base/projects/$pid/packages/generic/vonr-check/0.0.1/check.txt" > /dev/null ||
		{ echo "[KO] upload to the Package Registry"; return 1; }
	echo "[OK] upload of a test file (package vonr-check)"
	out=$("${CURL[@]}" "${auth[@]}" "$base/projects/$pid/packages?package_name=vonr-check&package_type=generic")
	id=$(json "$out" 'd[0]["id"] if d else ""') || id=''
	if [[ -n $id ]] && "${CURL[@]}" "${auth[@]}" -X DELETE "$base/projects/$pid/packages/$id" > /dev/null 2>&1; then
		echo "[OK] test package deleted"
	else
		echo "[--] test package not deleted (Maintainer only): delete vonr-check in Deploy > Package Registry"
	fi
}
json() { python3 -c 'import json, sys; d = json.loads(sys.argv[1]); print('"$2"')' "$1"; }
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

if ((CHECK)); then
	[[ $mode == packages ]] || { echo "--check: only with packages" >&2; exit 2; }
	gitlab_from_origin
	: "${GITLAB_TOKEN:?GITLAB_TOKEN: a token of GitLab with the api scope}"
	check_gitlab
	exit
fi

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

if [[ $mode == registry ]]; then
	for img in "${IMAGES[@]}"; do
		echo "==> $(local_name "$img") -> $REPO/$img:$TAG ($PLATFORMS)"
		docker tag "$(local_name "$img")" "$REPO/$img:$TAG"
		docker push -q "$REPO/$img:$TAG"
		docker rmi "$REPO/$img:$TAG" > /dev/null
	done
	exit 0
fi

gitlab_from_origin
: "${GITLAB_TOKEN:?GITLAB_TOKEN: a token of GitLab with the api scope}"
api=$(package_url)
for img in "${IMAGES[@]}"; do
	for p in "${platforms[@]}"; do
		arch=${p#*/}
		file=$img-${arch%%/*}.tar.gz
		docker save --platform "$p" "$(local_name "$img")" | gzip > "$tmp/$file"
		echo "==> $PROJECT: $PACKAGE $TAG $file ($(du -h "$tmp/$file" | cut -f1))"
		"${CURL[@]}" -H "PRIVATE-TOKEN: $GITLAB_TOKEN" --upload-file "$tmp/$file" "$api/$file" > /dev/null
		rm -f "$tmp/$file"
	done
done
