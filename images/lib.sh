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

# the published images: the container registry of the GitHub repository, REGISTRY/<name>:<tag> with amd64 and arm64
# (.github/workflows/images.yml)
REGISTRY=ghcr.io/unibosecurityresearch/vonr-emulator
PLATFORMS=linux/amd64,linux/arm64

check_images() { # check_images <image>...: known names
	local img
	for img in "$@"; do
		[[ -f $DIR/$img/Dockerfile ]] || { echo "unknown image $img (images: ${ALL[*]})" >&2; exit 2; }
	done
}
