# Image of the development checks (make check): shellcheck, ruff, pytest and cryptography for the tests. A tool of
# the developers, not a device of the lab; the GitLab CI installs the same tools in python:3.12-slim.
#
#   make devtools     (docker build -t 5g-sip/devtools tools/devtools)
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends shellcheck && rm -rf /var/lib/apt/lists/* && \
    pip install --no-cache-dir --root-user-action=ignore ruff pytest cryptography

CMD ["/bin/bash"]
