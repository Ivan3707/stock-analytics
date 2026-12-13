#!/bin/sh
set -eu
tests() {
    sh scripts/engine.sh build-engine compose --env-file /dev/null \
        -p stock-analytics-ci-test -f docker-compose.ci-test.yml "$@"
}
runner() {
    tests exec -T runner "$@"
}
case "$1" in
    prepare)
        tests down --remove-orphans
        sh scripts/engine.sh build-engine build --load -f Dockerfile.test -t stock-analytics-tests:ci .
        set +x
        POSTGRES_PASSWORD=$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')
        [ "${#POSTGRES_PASSWORD}" -eq 48 ]
        export POSTGRES_PASSWORD
        export TEST_DATABASE_URL="postgresql+psycopg://stock_analytics_test:$POSTGRES_PASSWORD@db:5432/stock_analytics_test"
        tests up --no-build --wait --wait-timeout 90
        ;;
    lint)
        runner ruff check
        runner ruff format --check
        ;;
    unit) runner python -m pytest -q -p no:cacheprovider tests/unit ;;
    integration) runner python -m pytest -q -p no:cacheprovider -m integration tests/integration ;;
    cleanup) tests down --remove-orphans ;;
    *) exit 2 ;;
esac
