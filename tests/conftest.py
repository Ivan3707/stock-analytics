from types import SimpleNamespace

import pytest


@pytest.fixture
def iss():
    return SimpleNamespace(
        securities=["SECID", "SHORTNAME", "BOARDID", "CURRENCYID", "SECTYPE"],
        candles=["begin", "open", "high", "low", "close", "volume"],
        catalog=[
            ["SBERP", "Сбербанк преф", "TQBR", "SUR", "2"],
            ["SBER", "Сбербанк", "TQBR", "SUR", 1],
            ["FUND", "Фонд", "TQBR", "RUB", "E"],
            ["OTHER", "Другая площадка", "TQTF", "RUB", "1"],
        ],
        candle=["2025-01-03 00:00:00", 10, 12, 9, 11, 42],
    )
