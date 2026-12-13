#!/bin/sh
. scripts/registry.sh
sh scripts/engine.sh deploy-engine run --rm --pull never \
    --network stock-analytics-prod-app "$image" python -c '
import json
from urllib.request import urlopen

url = "http://app:8000/health"
with urlopen(url, timeout=5) as response:
    if response.status != 200 or response.url != url or json.load(response).get("status") != "ok":
        raise SystemExit("Unexpected health response")
print("GET /health: HTTP 200, status=ok")
'
