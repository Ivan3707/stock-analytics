#!/bin/sh
. scripts/registry.sh
. scripts/release-image.sh
check_production
sh scripts/engine.sh deploy-engine run --rm --pull never \
    --network stock-analytics-prod-app "$expected" python -c '
import json
from urllib.request import urlopen

url = "http://app:8000/health"
with urlopen(url, timeout=5) as response:
    if response.status != 200 or response.url != url or json.load(response).get("status") != "ok":
        raise SystemExit("Unexpected health response")
print("GET /health: HTTP 200, status=ok")
'
