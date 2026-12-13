#!/bin/sh
set -eu
unset DOCKER_CONTEXT DOCKER_HOST DOCKER_TLS DOCKER_TLS_VERIFY DOCKER_CERT_PATH
case "${1:-}" in
    build-engine)
        export DOCKER_HOST=tcp://docker:2376 DOCKER_TLS_VERIFY=1 DOCKER_CERT_PATH=/certs/client
        ;;
    deploy-engine)
        export DOCKER_HOST=unix:///var/run/docker.sock
        ;;
    *) echo 'Expected build-engine or deploy-engine' >&2; exit 2 ;;
esac
shift
exec docker "$@"
