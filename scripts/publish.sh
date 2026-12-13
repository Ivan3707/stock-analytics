#!/bin/sh
. scripts/registry.sh
case "${1:-push}" in
    check) exec python3 scripts/ghcr.py ;;
    push) ;;
    *) echo 'Expected check or push' >&2; exit 2 ;;
esac
: "${JENKINS_HOME:?Missing Jenkins home}"
built=$(sh scripts/engine.sh build-engine image inspect --format '{{.Id}}' "$image")
[ -n "$built" ] || { echo "Missing built image $image" >&2; exit 1; }
# login clears GHCR_TOKEN, so run the final guard while credentials are available.
python3 scripts/ghcr.py
login build-engine
mkdir -p "$JENKINS_HOME/stock-releases"
sh scripts/engine.sh build-engine push "$image"
printf '%s\n' "$built" > "$JENKINS_HOME/stock-releases/$IMAGE_TAG"
