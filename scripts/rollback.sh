#!/bin/sh
set +x
set -eu
export IMAGE_TAG="${1:?Specify previous Git SHA}"
sh scripts/deploy.sh
unset POSTGRES_PASSWORD GHCR_TOKEN
sh scripts/smoke_test.sh
