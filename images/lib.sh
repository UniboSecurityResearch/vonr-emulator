# lib.sh: what build.sh, push.sh and pull.sh share (sourced, not run).
# shellcheck shell=bash disable=SC2034  # the variables are for the scripts that source this file

DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

# the images, the fastest to build first (to find network or Docker problems at once)
ALL=(mongo mysql dns idms rtpengine pyhss opensips open5gs ueransim)

# the names of lab/lab.conf: IMAGE of py/topology.py, e.g. vonr/{}:1.0
FMT=$(sed -nE 's/^IMAGE = "([^"]+)"$/\1/p' "$DIR/../py/topology.py")
[[ $FMT == *"{}"*:* ]] || { echo "IMAGE not found in py/topology.py" >&2; exit 1; }
TAG=${FMT##*:}
local_name() { echo "${FMT//\{\}/$1}"; }

# the generic package of the GitLab project with the images: files <image>-<arch>.tar.gz
PACKAGE=vonr-images
PLATFORMS=linux/amd64,linux/arm64

check_images() { # check_images <image>...: known names
	local img
	for img in "$@"; do
		[[ -f $DIR/$img/Dockerfile ]] || { echo "unknown image $img (images: ${ALL[*]})" >&2; exit 2; }
	done
}

gitlab_from_origin() { # sets GITLAB (https://host) and PROJECT (group/name) from the origin remote, if not set
	[[ -n ${GITLAB:-} && -n ${PROJECT:-} ]] && return
	local origin host path scheme
	origin=$(git -C "$DIR" remote get-url origin 2> /dev/null || true)
	origin=${origin%.git}
	case $origin in
		http://* | https://*) host=${origin#*://}; scheme=${origin%%://*}; path=${host#*/}; host=${host%%/*}; host=${host#*@} ;;
		*@*:*) host=${origin#*@}; path=${host#*:}; host=${host%%:*}; scheme=https ;;
		*) echo "no origin remote: --gitlab URL --project PATH" >&2; exit 2 ;;
	esac
	GITLAB=${GITLAB:-$scheme://$host}
	PROJECT=${PROJECT:-$path}
}

package_url() { # package_url: the URL of the package of the images in the GitLab project
	echo "$GITLAB/api/v4/projects/${PROJECT//\//%2F}/packages/generic/$PACKAGE/$TAG"
}
