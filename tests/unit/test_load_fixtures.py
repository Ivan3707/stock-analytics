import json
from datetime import date, timedelta
from pathlib import Path
from xml.etree import ElementTree

import httpx

from app.core.config import Settings
from app.integrations.moex.client import MoexClient

ROOT = Path(__file__).parents[2]
WIRE = ROOT / "infrastructure/wiremock"


def test_wiremock_fixtures_match_real_client_and_jmx():
    mappings = {}
    for file in (WIRE / "mappings").glob("*.json"):
        mapping = json.loads(file.read_text(encoding="utf-8"))
        request = mapping["request"]
        assert request["method"] == "GET"
        assert set(mapping["response"]) == {"status", "headers", "bodyFileName"}
        params = {k: v["equalTo"] for k, v in request["queryParameters"].items()}
        key = (request["urlPath"], tuple(sorted(params.items())))
        assert key not in mappings
        mappings[key] = (WIRE / "__files" / mapping["response"]["bodyFileName"]).read_bytes()

    def serve(request):
        assert request.url.host == "wiremock"
        key = request.url.path, tuple(sorted(request.url.params.items()))
        return httpx.Response(200, content=mappings.pop(key))

    settings = Settings(_env_file=None, moex_mode="mock", moex_base_url="http://wiremock:8080/iss")
    client = MoexClient(settings, httpx.MockTransport(serve))
    first, last = date(2025, 1, 6), date(2025, 4, 25)
    dates = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    working = [d for d in dates if d.weekday() < 5]
    assert len(working) == 80
    series = set()
    try:
        catalog = client.catalog(client.deadline())
        assert [item.ticker for item in catalog] == ["TESTA", "TESTB", "TESTC", "TESTD"]
        for item in catalog:
            candles = client.candles(item.ticker, first, last, client.deadline())
            assert [c.date for c in candles] == working
            series.add(tuple(c.close for c in candles))
    finally:
        client.close()
    assert len(series) == 4 and not mappings

    jmx = (ROOT / "load-testing/stock-analytics.jmx").read_text(encoding="utf-8")
    tree = ElementTree.fromstring(jmx)
    assert [s.get("testname") for s in tree.iter("HTTPSamplerProxy")] == [
        "Sync",
        "Candles",
        "Indicators",
        "Analysis",
    ]
    assert jmx.count("__P(date_from,2025-01-06)") >= 4
    assert jmx.count("__P(date_to,2025-04-25)") >= 4
    assert all(item.ticker in jmx for item in catalog)
    for parent in tree.iter("hashTree"):
        for i, child in enumerate(parent):
            if child.tag == "HTTPSamplerProxy":
                assert parent[i + 1].find("ResponseAssertion") is not None
                assert parent[i + 1].find("JSONPathAssertion") is not None
                assert parent[i + 1].find("JSR223Assertion") is not None
