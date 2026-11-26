# Development tasks of the repository. The checks run in the devtools image (tools/devtools: shellcheck, ruff,
# pytest), so they need only Docker on the host and give the same results on every machine.
#
#   make devtools   the devtools image (make check builds it when it is missing)
#   make check      every check (CHECKS="shell python" for some of them)
#   make lab        lab/lab.conf, the startups, the device folders and the diagrams of docs/ again from py/topology.py
#   make shell      shell in the devtools image, with the repository mounted on /src

DEVTOOLS ?= vonr/devtools:latest
CHECKS ?=
DOCKER_RUN = docker run --rm --network none -e HOME=/tmp -u $(shell id -u):$(shell id -g)

.PHONY: help devtools check lab shell

help:
	@sed -n 's/^#   //p' $(firstword $(MAKEFILE_LIST))

devtools:
	docker build -t $(DEVTOOLS) tools/devtools

check:
	@docker image inspect $(DEVTOOLS) > /dev/null 2>&1 || $(MAKE) devtools
	$(DOCKER_RUN) -v "$(CURDIR)":/src:ro -w /src $(DEVTOOLS) tools/check.sh $(CHECKS)

lab:
	python3 scripts/genlab.py
	python3 docs/diagrams.py

shell:
	@docker image inspect $(DEVTOOLS) > /dev/null 2>&1 || $(MAKE) devtools
	$(DOCKER_RUN) -it -v "$(CURDIR)":/src -w /src $(DEVTOOLS) bash
