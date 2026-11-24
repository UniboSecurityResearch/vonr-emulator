#!/usr/bin/env bash
# build.sh: builds the Docker images of the lab from images/<name>/, with the names of lab/lab.conf
# (5g-sip/<name>:1.0, IMAGE of py/topology.py). It uses Docker or, without a Docker daemon (the jobs of the
# GitLab CI), Buildah.
#
#   images/build.sh [options] [image...]      no names: all of them, fastest first
#     --push REPO          also pushes them as REPO/<name>:<tag of lab.conf>, e.g. a Container Registry of GitLab
#     --push-tag TAG       one more tag of the pushed images (e.g. the commit); repeatable
#     --save DIR           also writes DIR/<name>.tar.gz (the image as `docker save` writes it, for `docker load`)
#     --no-cache           without the build cache
#     --pull               updated base images
#     -k, --keep-going     on an error, goes on with the next images
#     -l, --list           the images
#
#   BUILDER=docker|buildah             the tool (default: docker if its daemon answers, otherwise buildah)
#   REGISTRY_USER, REGISTRY_PASSWORD   login to the registry of --push before pushing
#   REGISTRY_CA_FILE                   CA certificate of that registry (Buildah; Docker reads
#                                      /etc/docker/certs.d/<registry>/ca.crt)
#   REGISTRY_TLS_VERIFY=false          Buildah without the verification of the certificate of the registry
# The log of each build is in images/logs/<name>.log.
set -euo pipefail
CALLER=$PWD
cd "$(dirname "$0")"

# fast images first, to find network or Docker problems at once
ALL=(mongo mysql dns idms rtpengine pyhss opensips open5gs ueransim)
# 5g-sip/{}:1.0: the names of lab.conf
FMT=$(sed -nE 's/^IMAGE = "([^"]+)"$/\1/p' ../py/topology.py)
[[ $FMT == *"{}"*:* ]] || { echo "IMAGE not found in py/topology.py" >&2; exit 1; }
TAG=${FMT##*:}
local_name() { echo "${FMT//\{\}/$1}"; }

PUSH='' SAVE='' KEEP_GOING=0
PUSH_TAGS=() EXTRA=() IMAGES=()
while [[ $# -gt 0 ]]; do
	case $1 in
		--push) PUSH=${2%/}; shift 2 ;;
		--push-tag) PUSH_TAGS+=("$2"); shift 2 ;;
		--save) SAVE=$2; [[ $SAVE == /* ]] || SAVE=$CALLER/$SAVE; shift 2 ;;
		--no-cache) EXTRA+=(--no-cache); shift ;;
		--pull) EXTRA+=(--pull); shift ;;
		-k | --keep-going) KEEP_GOING=1; shift ;;
		-l | --list) printf '%s\n' "${ALL[@]}"; exit 0 ;;
		-h | --help) sed -n '2,/^[^#]/s/^# \{0,1\}//p' "$0"; exit 0 ;;
		-*) echo "unknown option $1" >&2; exit 2 ;;
		*) IMAGES+=("$1"); shift ;;
	esac
done
((${#IMAGES[@]})) || IMAGES=("${ALL[@]}")
for img in "${IMAGES[@]}"; do
	[[ -f $img/Dockerfile ]] || { echo "unknown image $img (images: ${ALL[*]})" >&2; exit 2; }
done

if [[ -z ${BUILDER:-} ]]; then
	if command -v docker > /dev/null && docker info > /dev/null 2>&1; then BUILDER=docker
	elif command -v buildah > /dev/null; then BUILDER=buildah
	else echo "neither a Docker daemon nor Buildah (is the user in the docker group?)" >&2; exit 1
	fi
fi
echo "builder: $BUILDER"

# options of Buildah towards the registry: CA certificate, or no verification
TLS=()
if [[ $BUILDER == buildah && -n $PUSH ]]; then
	if [[ -n ${REGISTRY_CA_FILE:-} ]]; then
		certs=$(mktemp -d)
		trap 'rm -rf "$certs"' EXIT
		cp "$REGISTRY_CA_FILE" "$certs/ca.crt"
		TLS=(--cert-dir "$certs")
	elif [[ ${REGISTRY_TLS_VERIFY:-true} == false ]]; then
		TLS=(--tls-verify=false)
	fi
fi
if [[ -n $PUSH && -n ${REGISTRY_USER:-} ]]; then
	host=${PUSH%%/*}
	echo "login to $host"
	if [[ $BUILDER == docker ]]; then
		printf '%s' "${REGISTRY_PASSWORD:?}" | docker login -u "$REGISTRY_USER" --password-stdin "$host"
	else
		printf '%s' "${REGISTRY_PASSWORD:?}" | buildah login "${TLS[@]}" -u "$REGISTRY_USER" --password-stdin "$host"
	fi
fi

build() { # build <image> <local name>
	if [[ $BUILDER == docker ]]; then
		docker build "${EXTRA[@]}" -t "$2" "$1"
	else
		local opts=("${EXTRA[@]/#--pull/--pull=always}")
		buildah build --format docker "${opts[@]}" -t "$2" "$1"
	fi
}

push() { # push <local name> <remote name>
	echo "    push $2"
	if [[ $BUILDER == docker ]]; then
		docker tag "$1" "$2" && docker push -q "$2"
	else
		buildah push "${TLS[@]}" "$1" "docker://$2"
	fi
}

save() { # save <local name> <file .tar.gz>
	echo "    save $2"
	if [[ $BUILDER == docker ]]; then
		docker save "$1" | gzip > "$2"
	else
		rm -f "${2%.gz}"
		buildah push "$1" "docker-archive:${2%.gz}:$1" && gzip -f "${2%.gz}"
	fi
}

mkdir -p logs
[[ -z $SAVE ]] || mkdir -p "$SAVE"
declare -A RESULT DURATION
failed=0
for img in "${IMAGES[@]}"; do
	ref=$(local_name "$img")
	echo "==> build $ref (log: images/logs/$img.log)"
	start=$(date +%s)
	ok=1
	if build "$img" "$ref" > "logs/$img.log" 2>&1; then
		if [[ -n $PUSH ]]; then
			for t in "$TAG" "${PUSH_TAGS[@]}"; do push "$ref" "$PUSH/$img:$t" || ok=0; done
		fi
		if [[ -n $SAVE ]]; then save "$ref" "$SAVE/$img.tar.gz" || ok=0; fi
	else
		ok=0
		tail -n 30 "logs/$img.log" >&2
	fi
	DURATION[$img]=$(($(date +%s) - start))
	if ((ok)); then RESULT[$img]=ok; else
		RESULT[$img]=ERROR
		failed=1
		((KEEP_GOING)) || break
	fi
done

echo
printf '%-10s %-6s %s\n' image result duration
for img in "${IMAGES[@]}"; do
	[[ -n ${RESULT[$img]:-} ]] && printf '%-10s %-6s %ss\n' "$img" "${RESULT[$img]}" "${DURATION[$img]}"
done
exit $failed
