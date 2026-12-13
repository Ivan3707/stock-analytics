import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Barrier, Event

import httpx
import pytest

from app.core.config import Settings
from app.core.exceptions import ApiError
from app.integrations.moex import client, rate_limiter
from app.integrations.moex.parser import daily_candle

DAY = date(2025, 1, 3)


def table(name, columns, rows, **other):
    return httpx.Response(200, json={name: {"columns": columns, "data": rows}, **other})


@pytest.fixture
def moex_factory():
    clients = []

    def make(handler, *, live=False, **options):
        mode = "live" if live else "mock"
        url = "https://iss.moex.com/iss" if live else "http://127.0.0.1:8080/iss"
        settings = Settings(_env_file=None, moex_mode=mode, moex_base_url=url, **options)
        moex = client.MoexClient(settings, httpx.MockTransport(handler))
        clients.append(moex)
        return moex

    yield make
    for moex in clients:
        moex.close()


@pytest.fixture
def clock(monkeypatch):
    now = [0.0]

    def advance(seconds):
        now[0] += seconds

    for module in (client, rate_limiter):
        monkeypatch.setattr(module, "sleep", advance)
        monkeypatch.setattr(module, "monotonic", lambda: now[0])
    monkeypatch.setattr(client, "uniform", lambda *_: 0.125)
    return now


def test_catalog_filters_normalizes_and_caches(moex_factory, iss):
    calls = []

    def handler(request):
        calls.append(request)
        assert request.url.params["iss.only"] == "securities"
        assert request.url.path.endswith("/boards/TQBR/securities.json")
        return table("securities", iss.securities, iss.catalog)

    moex = moex_factory(handler)
    result = moex.catalog(moex.deadline())
    assert [(item.ticker, item.currency) for item in result] == [("SBER", "RUB"), ("SBERP", "RUB")]
    assert moex.catalog(moex.deadline()) == result
    assert len(calls) == 1


def test_catalog_enriches_only_matching_board_from_metadata(moex_factory, iss):
    def handler(request):
        if "/boards/" in request.url.path:
            return table("securities", iss.securities[:3], [["SBER", "Сбер", "TQBR"]])
        assert request.url.path.endswith("/shares/securities.json")
        return table("securities", iss.securities, iss.catalog)

    moex = moex_factory(handler)
    (item,) = moex.catalog(moex.deadline())
    assert (item.ticker, item.name, item.currency) == ("SBER", "Сбер", "RUB")


def test_catalog_single_fetch_across_threads(moex_factory, iss):
    calls = []
    barrier = Barrier(3)
    release = Event()

    def handler(request):
        calls.append(request)
        assert release.wait(5)
        return table("securities", iss.securities, iss.catalog)

    def fetch():
        barrier.wait(5)
        return moex.catalog(moex.deadline())

    moex = moex_factory(handler)
    with ThreadPoolExecutor(2) as pool:
        first, second = pool.submit(fetch), pool.submit(fetch)
        barrier.wait(5)
        release.set()
        assert first.result(5) == second.result(5)
    assert len(calls) == 1


def test_catalog_cursor(moex_factory, iss):
    def handler(request):
        start = int(request.url.params["start"])
        return table(
            "securities",
            iss.securities,
            [iss.catalog[start]],
            **{
                "securities.cursor": {
                    "columns": ["INDEX", "TOTAL", "PAGESIZE"],
                    "data": [[start, 2, 1]],
                }
            },
        )

    moex = moex_factory(handler)
    assert [item.ticker for item in moex.catalog(moex.deadline())] == ["SBER", "SBERP"]


def test_candles_follow_offsets_and_require_end(moex_factory, iss):
    offsets = []
    previous = ["2025-01-02", *iss.candle[1:]]

    def handler(request):
        params = request.url.params
        offsets.append(int(params["start"]))
        assert params["interval"] == "24"
        assert params["from"] == "2025-01-02"
        assert params["till"] == DAY.isoformat()
        assert request.url.path.endswith("/TQBR/securities/SBER/candles.json")
        rows = {0: [iss.candle, previous], 2: []}[offsets[-1]]
        return table("candles", iss.candles[::-1], [row[::-1] for row in rows])

    moex = moex_factory(handler)
    result = moex.candles("SBER", date(2025, 1, 2), DAY, moex.deadline())
    assert offsets == [0, 2]
    assert [item.date.day for item in result] == [2, 3]
    assert result[1].close == Decimal("11")


def test_page_cap_returns_error(moex_factory, iss):
    moex = moex_factory(
        lambda _: table("candles", iss.candles, [iss.candle]),
        moex_max_pages=1,
    )
    with pytest.raises(ApiError, match="Пагинация") as exc:
        moex.candles("SBER", DAY, DAY, moex.deadline())
    assert exc.value.status == 502


@pytest.mark.parametrize(
    "index,value",
    [
        (0, "2025-01-04"),
        (1, 0),
        (2, 8),
        (3, 10.1),
        (4, "0.000000001"),
        (4, "NaN"),
        (4, "1_1"),
        (5, "4_2"),
        (5, -1),
        (5, 2**63),
        (5, 0.5),
    ],
)
def test_invalid_candle(moex_factory, iss, index, value):
    iss.candle[index] = value

    def handler(request):
        rows = [iss.candle] if request.url.params["start"] == "0" else []
        return table("candles", iss.candles, rows)

    moex = moex_factory(handler)
    with pytest.raises(ApiError) as exc:
        moex.candles("SBER", DAY, DAY, moex.deadline())
    assert exc.value.status == 502


def test_price_keeps_exact_decimal():
    row = dict(
        begin="2025-01-03",
        open="999999999999.10000001",
        high="999999999999.20000002",
        low="999999999999.00000001",
        close="999999999999.15000001",
        volume=0,
    )
    assert daily_candle(row, DAY, DAY).close == Decimal("999999999999.15000001")


def test_duplicates_across_pages_fail(moex_factory, iss):
    moex = moex_factory(lambda _: table("candles", iss.candles, [iss.candle]))
    with pytest.raises(ApiError) as exc:
        moex.candles("SBER", DAY, DAY, moex.deadline())
    assert exc.value.status == 502


@pytest.mark.parametrize("status", [302, 400, 404])
def test_non_retryable_responses_never_follow_redirects(moex_factory, status):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(status, headers={"Location": "https://iss.moex.com/iss"})

    moex = moex_factory(handler)
    for _ in range(2):
        with pytest.raises(ApiError) as exc:
            moex.catalog(moex.deadline())
        assert exc.value.status == 502
    assert len(calls) == 2


def test_invalid_json_and_table_are_not_cached(moex_factory, iss):
    responses = iter(
        [
            httpx.Response(200, text="invalid JSON"),
            table("securities", ["secid"], []),
            table("securities", iss.securities, iss.catalog),
        ]
    )
    moex = moex_factory(lambda _: next(responses))
    for _ in range(2):
        with pytest.raises(ApiError) as exc:
            moex.catalog(moex.deadline())
        assert exc.value.status == 502
    assert moex.catalog(moex.deadline())


@pytest.mark.parametrize("name", ["Сбер\x00банк", "\ud800"])
def test_catalog_rejects_names_unusable_in_postgres_or_json(moex_factory, iss, name):
    iss.catalog[0][1] = name
    body = json.dumps({"securities": {"columns": iss.securities, "data": iss.catalog}})
    moex = moex_factory(lambda _: httpx.Response(200, text=body))
    with pytest.raises(ApiError) as error:
        moex.catalog(moex.deadline())
    assert error.value.status == 502


def test_unrepresentable_json_decimal_is_an_upstream_error(moex_factory):
    moex = moex_factory(lambda _: httpx.Response(200, text='{"n":1e9999999999999999999}'))
    with pytest.raises(ApiError) as error:
        moex.catalog(moex.deadline())
    assert error.value.status == 502


def test_late_rate_limit_response_still_blocks_next_request(moex_factory, clock):
    calls = []

    def handler(request):
        calls.append(request)
        clock[0] += 2
        return httpx.Response(429, headers={"Retry-After": "30"})

    moex = moex_factory(handler, live=True, moex_operation_timeout=1)
    with pytest.raises(ApiError) as first:
        moex.catalog(moex.deadline())
    assert first.value.status == 504
    with pytest.raises(ApiError) as second:
        moex.catalog(moex.deadline())
    assert second.value.status == 503
    assert second.value.headers == {"Retry-After": "30"}
    assert len(calls) == 1


def test_retry_schedule_and_shared_start_interval(moex_factory, iss, clock):
    starts = []

    def handler(request):
        starts.append(clock[0])
        if len(starts) == 1:
            raise httpx.ConnectError("unavailable")
        if len(starts) == 2:
            return httpx.Response(502)
        if request.url.path.endswith("/candles.json"):
            return table("candles", iss.candles, [])
        return table("securities", iss.securities, iss.catalog)

    moex = moex_factory(handler, live=True)
    moex.catalog(moex.deadline())
    assert moex.candles("SBER", DAY, DAY, moex.deadline()) == []
    assert starts == [0, 2.125, 6.25, 7.25]
    sample = moex.metrics.registry.get_sample_value
    catalog = {"operation": "catalog"}
    assert sample("moex_requests_total", catalog | {"result": "error"}) == 2
    assert sample("moex_requests_total", catalog | {"result": "success"}) == 1
    assert sample("moex_retries_total", catalog) == 2
    assert sample("moex_request_duration_seconds_count", catalog) == 3
    assert sample("moex_request_duration_seconds_count", {"operation": "candles"}) == 1
    moex.catalog(moex.deadline())
    assert sample("moex_cache_hits_total", {"cache": "catalog"}) == 1
    assert sample("moex_cache_misses_total", {"cache": "catalog"}) == 1


@pytest.mark.parametrize(
    ("status", "header", "cooldown"),
    [
        (401, None, 900),
        (403, None, 900),
        (429, "5", 5),
        (429, "invalid", 60),
        (429, "Wed, 01 Jan 2025 00:01:00 GMT", 60),
        (503, None, 60),
    ],
)
def test_cooldown_shared_between_operations(
    moex_factory, monkeypatch, clock, status, header, cooldown
):
    from datetime import UTC, datetime

    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2025, 1, 1, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(client, "datetime", FixedDateTime)
    calls = []

    def handler(request):
        calls.append(request)
        headers = {"Retry-After": header} if header else {}
        return httpx.Response(status, headers=headers)

    moex = moex_factory(handler, live=True)
    with pytest.raises(ApiError) as first:
        moex.catalog(moex.deadline())
    clock[0] += 1
    with pytest.raises(ApiError) as second:
        moex.candles("SBER", DAY, DAY, moex.deadline())
    assert first.value.status == second.value.status == 503
    assert first.value.headers == {"Retry-After": str(cooldown)}
    assert second.value.headers == {"Retry-After": str(cooldown - 1)}
    assert len(calls) == (3 if status == 503 else 1)


def test_operation_budget_prevents_retry(moex_factory, clock):
    calls = []

    def handler(request):
        calls.append(request)
        assert request.extensions["timeout"] == dict(connect=1, read=1, write=1, pool=1)
        raise httpx.ReadTimeout("too slow")

    moex = moex_factory(handler, live=True, moex_operation_timeout=1)
    with pytest.raises(ApiError) as exc:
        moex.catalog(moex.deadline())
    assert exc.value.status == 504
    assert len(calls) == 1
    assert clock[0] == 0
