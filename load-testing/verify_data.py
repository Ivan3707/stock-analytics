"""Run via stdin in load-app, using that container's isolated database settings."""

import json
import os
import sys
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import psycopg

TICKERS = ["TESTA", "TESTB", "TESTC", "TESTD"]
DATES = {"date_from": "2025-01-06", "date_to": "2025-04-25"}
API = "http://127.0.0.1:8000"
ISS = "http://wiremock:8080/iss"
BOARD = ISS + "/engines/stock/markets/shares/boards/TQBR/securities"


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def get(url, body=None):
    data = json.dumps(body).encode() if body else None
    request = Request(url, data, headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=10) as response:
        require(response.status == 200 and response.url == url, "Unexpected HTTP response")
        return json.load(response)


def seed():
    require(get(API + "/health")["status"] == "ok", "Health failed")
    params = {"iss.meta": "off", "iss.only": "securities", "start": 0}
    catalog = get(BOARD + ".json?" + urlencode(params))["securities"]
    require(
        [r[catalog["columns"].index("SECID")] for r in catalog["data"]] == TICKERS,
        "Unexpected WireMock catalog",
    )
    params.update(
        {
            "iss.only": "candles",
            "interval": 24,
            "from": DATES["date_from"],
            "till": DATES["date_to"],
            "candles.columns": "begin,open,high,low,close,volume",
        }
    )
    for ticker in TICKERS:
        for start, count in ((0, 80), (80, 0)):
            params["start"] = start
            page = get(f"{BOARD}/{ticker}/candles.json?" + urlencode(params))
            require(len(page["candles"]["data"]) == count, "Unexpected WireMock page")
        result = get(f"{API}/api/v1/instruments/{ticker}/sync", DATES)
        require(
            result["ticker"] == ticker
            and result["cached"] is False
            and result["candles_upserted"] == result["candles_received"] == 80
            and result["synced_at"],
            "Seed sync failed",
        )
        print(f"{ticker}: WireMock pages 80 + 0, committed 80")


def verify(after):
    with psycopg.connect(
        host="load-db",
        dbname="stock_analytics_load_test",
        user="stock_load",
        password=os.environ["POSTGRES_PASSWORD"],
        connect_timeout=4,
        autocommit=True,
    ) as db:
        rows = db.execute(
            "SELECT ticker, count(c.id), count(DISTINCT c.date) FROM instruments i "
            "LEFT JOIN candles c ON c.instrument_id=i.id GROUP BY i.id ORDER BY ticker"
        )
        require(rows.fetchall() == [(t, 80, 80) for t in TICKERS], "Unexpected rows or duplicates")
        print("PostgreSQL: 4 instruments, 320 unique candles")
        if after:
            for _ in range(6):
                updated = db.execute(
                    "SELECT n_tup_upd FROM pg_stat_user_tables WHERE relname='candles'"
                ).fetchone()[0]
                if updated:
                    print(f"PostgreSQL: observed {updated} updated tuples")
                    return
                time.sleep(1)
            raise RuntimeError("No candle updates observed after seeding")


if __name__ == "__main__":
    for key, expected in {
        "MOEX_MODE": "mock",
        "MOEX_BASE_URL": ISS,
        "MOEX_CA_FILE": "",
        "POSTGRES_HOST": "load-db",
        "POSTGRES_DB": "stock_analytics_load_test",
        "POSTGRES_USER": "stock_load",
    }.items():
        require(os.environ.get(key) == expected, f"Unexpected {key}")
    if sys.argv[1] == "seed":
        seed()
    verify(sys.argv[1] == "after")
