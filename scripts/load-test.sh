#!/bin/sh
set +x
set -eu

. scripts/registry.sh
. scripts/release-image.sh
load() {
    engine compose --env-file /dev/null -p stock-analytics-load -f docker-compose.load.yml "$@"
}
network=stock-analytics-load-internal
output=load-testing/results
# Compose parses the file even for ps/down. Only 'run' creates containers.
export LOAD_DB_PASSWORD=unused
check_network() {
    [ "$(engine network inspect --format '{{.Internal}} {{.Driver}}' "$network")" = 'true bridge' ] ||
        { echo "Expected internal bridge $network" >&2; exit 1; }
}

inspect_services() {
    check_network
    for service in load-app load-db wiremock jmeter; do
        id=$(load ps -q "$service")
        [ -n "$id" ] || refuse "missing load service $service"
        actual=$(engine inspect --format '{{range $name, $_ := .NetworkSettings.Networks}}{{$name}} {{end}}{{.State.Health.Status}}' "$id")
        [ "$actual" = "$network healthy" ] || { echo "Invalid network/health: $service"; exit 1; }
        mounts=$(engine inspect --format '{{range .Mounts}}{{.Type}} {{.Destination}} {{end}}' "$id")
        case "$mounts" in *bind*|*docker.sock*) echo "Unexpected mount: $service"; exit 1 ;; esac
        echo "$service: $actual"
    done
}

verify_data() {
    load exec -T load-app python - "$1" < load-testing/verify_data.py > "$output/db-$1.txt" ||
        return 1
    cat "$output/db-$1.txt"
}

collect() {
    mkdir -p "$output"
    status=0
    id=$(load ps -aq jmeter) || status=1
    if [ -n "$id" ]; then
        engine cp "$id:/work/results/." "$output/" || status=1
    fi
    load logs --no-color --tail 100 wiremock > "$output/wiremock.log" 2>&1 || status=1
    load ps -a > "$output/services.txt" || status=1
    return "$status"
}

case "${1:-}" in
    run)
        case "${LOAD_PROFILE:-}" in CI|Stress) ;; *) echo "Expected LOAD_PROFILE CI or Stress" >&2; exit 2 ;; esac
        case "${LOAD_DEMO:-}" in yes|no) ;; *) echo "Expected LOAD_DEMO yes or no" >&2; exit 2 ;; esac
        mkdir -p "$output"
        trap 'echo "Load interrupted" >&2; exit 1' HUP INT TERM
        LOAD_DB_PASSWORD=$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')
        [ "${#LOAD_DB_PASSWORD}" -eq 48 ] || refuse "cannot generate temporary database password"
        check_production
        pinned=$expected
        load config --quiet
        load down --volumes
        if ! engine network inspect "$network" >/dev/null 2>&1; then
            engine network create --driver bridge --internal "$network"
        fi
        check_network
        engine image inspect postgres:17-bookworm >/dev/null || refuse 'missing local postgres:17-bookworm'
        load build jmeter wiremock
        load up -d --wait --wait-timeout 150 --pull never --no-build
        inspect_services
        app_id=$(load ps -q load-app)
        [ -n "$app_id" ] || refuse 'missing load-app'
        check_production "$app_id"
        [ "$expected" = "$pinned" ] || refuse "local tag changed during startup ID=$pinned"
        verify_data seed
        status=0
        load exec -T jmeter python3 run_profile.py "$LOAD_PROFILE" "$IMAGE_TAG" "$LOAD_DEMO" || status=1
        verify_data after || status=1
        load exec -T jmeter python3 check_thresholds.py || status=1
        inspect_services
        exit "$status"
        ;;
    collect) collect ;;
    cleanup)
        status=0
        load down --volumes --timeout 15 || status=1
        sh scripts/smoke_test.sh || status=1
        exit "$status"
        ;;
    *) echo "Expected run, collect or cleanup" >&2; exit 2 ;;
esac
