#!/bin/sh
set -eu
archive=$(mktemp)
trap 'rm -f -- "$archive"' EXIT
trap 'exit 1' HUP INT TERM
sh scripts/engine.sh build-engine image save --output "$archive" "$1"
trivy image --input "$archive" --scanners vuln --severity CRITICAL --exit-code 1 \
    --timeout 12m --parallel 1 --format json --output "$2" --no-progress
