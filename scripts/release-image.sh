# Source after registry.sh. All lookups are local to the Deploy Engine.
engine() { sh scripts/engine.sh deploy-engine "$@"; }

refuse() {
    echo "Image check failed: $1" >&2
    echo "SHA=$IMAGE_TAG expected=${expected:-missing} production=${actual:-missing} load=${loaded:-not-created}" >&2
    exit 1
}

production_id() {
    engine ps -q --filter label=com.docker.compose.project=stock-analytics-prod \
        --filter label=com.docker.compose.service=app
}

local_image() {
    expected=$(engine image inspect --format '{{.Id}}' "$image") || refuse "missing local $image"
    [ -n "$expected" ] || refuse "empty ID for $image"
    if [ "${RELEASE_MODE:-}" = load ] || [ "${RELEASE_MODE:-}" = release ]; then
        [ "$IMAGE_TAG" = "${SOURCE_SHA:-}" ] || refuse 'SHA differs from checkout'
        record="${JENKINS_HOME:?Missing Jenkins home}/stock-releases/$IMAGE_TAG"
        [ -s "$record" ] || refuse 'missing Jenkins publication record'
        IFS= read -r approved < "$record" || refuse 'invalid publication record'
        [ "$approved" = "$expected" ] || refuse "published ID is $approved"
    fi
}

check_production() {
    loaded=
    if [ -n "${1:-}" ]; then
        loaded=$(engine inspect --format '{{.Image}}' "$1") || refuse 'cannot inspect load-app'
    fi
    prod_id=$(production_id) || refuse 'cannot query production app'
    [ -n "$prod_id" ] || refuse 'production app missing or stopped'
    actual=$(engine inspect --format '{{.Image}}' "$prod_id") || refuse 'cannot inspect production'
    local_image
    [ "$actual" = "$expected" ] || refuse 'production ID differs from local image'
    state=$(engine inspect --format '{{.State.Running}} {{.State.Health.Status}} {{.Config.Image}}' "$prod_id") ||
        refuse 'cannot verify production health and reference'
    [ "$state" = "true healthy $image" ] || refuse "expected healthy production running $image, got $state"
    if [ -n "${1:-}" ]; then
        [ "$loaded" = "$expected" ] || refuse 'load-app ID differs from production'
    fi
    echo "Verified $image ID=$expected production=$actual load=${loaded:-not-created}"
}
