# Sourced by publish and deploy. Run from the repository root.
set +x
set -eu
: "${IMAGE_TAG:?Missing Git SHA}"
case "$IMAGE_TAG" in
    *[!0-9a-f]*) echo 'Invalid Git SHA' >&2; exit 2 ;;
esac
[ "${#IMAGE_TAG}" -eq 40 ] || { echo 'Expected 40 hex digits' >&2; exit 2; }
image="ghcr.io/ivan3707/stock-analytics:$IMAGE_TAG"

login() {
    : "${GHCR_USER:?Missing GHCR username}" "${GHCR_TOKEN:?Missing GHCR token}"
    umask 077
    DOCKER_CONFIG=$(mktemp -d)
    export DOCKER_CONFIG
    trap 'rm -rf -- "$DOCKER_CONFIG"' EXIT
    trap 'exit 1' HUP INT TERM
    printf '%s' "$GHCR_TOKEN" | sh scripts/engine.sh "$1" login ghcr.io \
        --username "$GHCR_USER" --password-stdin
    unset GHCR_TOKEN
}
