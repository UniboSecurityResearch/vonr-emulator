# Development tasks of the repository. The checks run in the devtools image of the 5G-MCPTT repository (shellcheck,
# ruff, pytest), so they need only Docker on the host and give the same results as the CI.
#
#   make check      every check (CHECKS="shell python" for some of them)
#   make lab        lab/lab.conf, the startups, the device folders and the diagrams of docs/ again from py/topology.py
#   make shell      shell in the devtools image, with the repository mounted on /src

DEVTOOLS ?= 5g-mcptt/devtools:latest
CHECKS ?=
DOCKER_RUN = docker run --rm --network none -e HOME=/tmp -u $(shell id -u):$(shell id -g)

.PHONY: help check lab shell

help:
	@sed -n 's/^#   //p' $(firstword $(MAKEFILE_LIST))

check:
	$(DOCKER_RUN) -v "$(CURDIR)":/src:ro -w /src $(DEVTOOLS) tools/check.sh $(CHECKS)

lab:
	python3 scripts/genlab.py
	python3 docs/diagrams.py

shell:
	$(DOCKER_RUN) -it -v "$(CURDIR)":/src -w /src $(DEVTOOLS) bash
