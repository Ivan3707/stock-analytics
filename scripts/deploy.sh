#!/bin/sh
. scripts/registry.sh
. scripts/release-image.sh
: "${POSTGRES_PASSWORD:?Missing permanent PostgreSQL password}"
prod() {
    sh scripts/engine.sh deploy-engine compose --env-file /dev/null \
        -p stock-analytics-prod -f docker-compose.prod.yml "$@"
}
prod config --quiet
login deploy-engine
prod pull
local_image
# Preserve the existing database container and its volume, including on rollback.
prod up -d --no-build --no-recreate --pull never --wait --wait-timeout 180 db
current=$(production_id)
recreate=
if [ -n "$current" ] && [ "$(engine inspect --format '{{.Image}}' "$current")" != "$expected" ]; then
    echo "Replacing production app for $image ID=$expected"
    recreate=--force-recreate
fi
prod up -d --no-build --no-deps --pull never --wait --wait-timeout 180 $recreate app
pulled=$expected
check_production
[ "$expected" = "$pulled" ] || refuse "local tag changed after pull ID=$pulled"
