#!/usr/bin/env bash
# ci.sh <image>: a job of the GitLab CI (.gitlab-ci.yml). It builds an image of the lab (images/build.sh) and, on the
# default branch or with PUBLISH=true (never with PUBLISH=false), publishes it:
#   - in the Container Registry of the project, when it is enabled: $CI_REGISTRY_IMAGE/<image>:<tag of lab.conf>
#     and :<commit>;
#   - in the Package Registry of the project, when the Container Registry is disabled or with PUBLISH_PACKAGES=true:
#     generic package 5g-sip-images, version <tag of lab.conf>, file <image>.tar.gz (the image as docker save
#     writes it). Every upload adds a file; a download takes the last one.
# images/pull.sh downloads them from either. The certificate of the server: its CA from REGISTRY_CA_FILE (a CI/CD
# variable of type file) or CI_SERVER_TLS_CA_FILE (tls-ca-file of the runner); REGISTRY_TLS_VERIFY=false otherwise.
#   IMAGES="<image>..."   in a pipeline started by hand: only these images (the jobs of the others end at once)
set -euo pipefail
img=${1:?image}
cd "$(dirname "$0")/.."
if [[ -n ${IMAGES:-} && " $IMAGES " != *" $img "* ]]; then
	echo "image $img: not in IMAGES ($IMAGES)"
	exit 0
fi

publish=false
[[ ${CI_COMMIT_BRANCH:-} == "${CI_DEFAULT_BRANCH:-main}" ]] && publish=true
[[ -n ${PUBLISH:-} ]] && publish=$PUBLISH
registry=false packages=false
if [[ $publish == true ]]; then
	if [[ -n ${CI_REGISTRY_IMAGE:-} ]]; then registry=true; fi
	if [[ $registry == false || ${PUBLISH_PACKAGES:-false} == true ]]; then packages=true; fi
fi
echo "image $img: publish $publish (Container Registry $registry, Package Registry $packages)"

ca=${REGISTRY_CA_FILE:-${CI_SERVER_TLS_CA_FILE:-}}
[[ -z $ca ]] || export REGISTRY_CA_FILE=$ca
args=()
if [[ $registry == true ]]; then
	export REGISTRY_USER=$CI_REGISTRY_USER REGISTRY_PASSWORD=$CI_REGISTRY_PASSWORD
	args+=(--push "$CI_REGISTRY_IMAGE" --push-tag "$CI_COMMIT_SHORT_SHA")
fi
[[ $packages == false ]] || args+=(--save images/out)
images/build.sh "${args[@]}" "$img"

if [[ $packages == true ]]; then
	tag=$(sed -nE 's/^IMAGE = "[^"]*:([^":]+)"$/\1/p' py/topology.py)
	url="$CI_API_V4_URL/projects/$CI_PROJECT_ID/packages/generic/5g-sip-images/$tag/$img.tar.gz"
	tls=()
	if [[ -n $ca ]]; then tls=(--cacert "$ca"); elif [[ ${REGISTRY_TLS_VERIFY:-true} == false ]]; then tls=(--insecure); fi
	echo "upload $url ($(du -h "images/out/$img.tar.gz" | cut -f1))"
	curl -fsS "${tls[@]}" -H "JOB-TOKEN: $CI_JOB_TOKEN" --upload-file "images/out/$img.tar.gz" "$url"
	echo
	rm -f "images/out/$img.tar.gz"
fi
