import json
import logging
import ssl
from contextlib import nullcontext
from datetime import UTC, date, datetime
from decimal import Decimal, DecimalException
from email.utils import parsedate_to_datetime
from math import ceil
from pathlib import Path
from random import uniform
from threading import Lock
from time import monotonic, sleep

import httpx

from app.core.config import Settings
from app.core.exceptions import ApiError
from app.integrations.moex.cache import TTLCache
from app.integrations.moex.parser import (
    CANDLE_FIELDS,
    CATALOG_FIELDS,
    DailyCandle,
    MissingMetadata,
    catalog_items,
    cursor_end,
    daily_candle,
    read_table,
)
from app.integrations.moex.rate_limiter import RateLimiter, remaining
from app.schemas.instrument import InstrumentItem

MARKET_PATH = "engines/stock/markets/shares"
BOARD_PATH = f"{MARKET_PATH}/boards/TQBR"
TRANSIENT_STATUSES = {500, 502, 503, 504}
logger = logging.getLogger(__name__)


class MoexClient:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self.settings = settings
        self.http = httpx.Client(
            base_url=settings.moex_base_url,
            follow_redirects=False,
            trust_env=False,
            verify=_tls_verification(settings.moex_ca_file),
            transport=transport,
        )
        self.limiter = (
            RateLimiter(settings.moex_request_interval) if settings.moex_mode == "live" else None
        )
        self.catalog_cache = TTLCache[str, tuple[InstrumentItem, ...]](settings.moex_catalog_ttl, 1)
        self.catalog_lock = Lock()

    def close(self) -> None:
        self.http.close()

    def deadline(self) -> float:
        return monotonic() + self.settings.moex_operation_timeout

    def catalog(self, deadline: float) -> tuple[InstrumentItem, ...]:
        cached = self.catalog_cache.get("TQBR")
        if cached is not None:
            return cached
        if not self.catalog_lock.acquire(timeout=remaining(deadline)):
            raise ApiError(504)
        try:
            cached = self.catalog_cache.get("TQBR")
            if cached is not None:
                return cached
            rows = self._catalog_rows(f"{BOARD_PATH}/securities.json", deadline)
            try:
                items = catalog_items(rows)
            except MissingMetadata:
                fallback = self._catalog_rows(f"{MARKET_PATH}/securities.json", deadline)
                items = catalog_items(rows, fallback)
            remaining(deadline)
            result = tuple(items)
            self.catalog_cache.put("TQBR", result)
            return result
        except ValueError as exc:
            raise ApiError(502) from exc
        finally:
            self.catalog_lock.release()

    def _catalog_rows(self, path: str, deadline: float) -> list[dict]:
        return [
            row
            for rows in self._pages(path, "securities", CATALOG_FIELDS, {}, deadline)
            for row in rows
        ]

    def candles(self, ticker: str, first: date, last: date, deadline: float) -> list[DailyCandle]:
        path = f"{BOARD_PATH}/securities/{ticker}/candles.json"
        params = {
            "interval": 24,
            "from": first.isoformat(),
            "till": last.isoformat(),
            "candles.columns": "begin,open,high,low,close,volume",
        }
        try:
            candles = {}
            for rows in self._pages(path, "candles", CANDLE_FIELDS, params, deadline):
                for row in rows:
                    candle = daily_candle(row, first, last)
                    if candle.date in candles:
                        raise ValueError("Repeated candle date")
                    candles[candle.date] = candle
        except (ValueError, DecimalException) as exc:
            raise ApiError(502) from exc
        remaining(deadline)
        return sorted(candles.values(), key=lambda candle: candle.date)

    def _pages(self, path: str, table: str, fields: set[str], params: dict, deadline: float):
        start = 0
        for _ in range(self.settings.moex_max_pages):
            payload = self._get(
                path,
                {**params, "iss.meta": "off", "iss.only": table, "start": start},
                deadline,
            )
            rows = read_table(payload, table, fields)
            end = cursor_end(payload, table, start, len(rows))
            yield rows
            if end is True or not rows or (end is None and table == "securities"):
                return
            start += len(rows)
        raise ApiError(502, message="Пагинация MOEX не завершилась в пределах лимита страниц")

    def _get(self, path: str, params: dict, deadline: float) -> dict:
        for attempt in range(self.settings.moex_max_retries + 1):
            permit = self.limiter.permit(deadline) if self.limiter else nullcontext()
            with permit:
                result, error, temporary, cooldown = self._attempt(path, params, deadline)
                if self.limiter:
                    cooldown = self.limiter.record(temporary_failure=temporary, cooldown=cooldown)
            if error is None:
                return result
            if cooldown is not None:
                raise ApiError(error.status, retry_after=cooldown)
            if not temporary or attempt == self.settings.moex_max_retries:
                raise error
            delay = 2 ** (attempt + 1) + uniform(0, 0.25)
            if delay >= remaining(deadline):
                raise ApiError(504, retry_after=ceil(delay))
            sleep(delay)
        raise AssertionError("At least one request attempt is required")

    def _attempt(self, path: str, params: dict, deadline: float):
        budget = remaining(deadline)
        timeout = httpx.Timeout(
            min(self.settings.moex_read_timeout, budget),
            connect=min(self.settings.moex_connect_timeout, budget),
        )
        try:
            with self.http.stream("GET", path, params=params, timeout=timeout) as response:
                status = response.status_code
                if status != 200:
                    logger.warning("MOEX HTTP response status=%d", status)
                if status in {401, 403, 429}:
                    # Preserve the shared cooldown even if headers arrived after the deadline.
                    cooldown = _retry_after(response.headers) if status == 429 else 900
                    error = ApiError(504 if monotonic() >= deadline else 503)
                    return None, error, False, cooldown
                remaining(deadline)
                if status in TRANSIENT_STATUSES:
                    return None, ApiError(503), True, None
                if status != 200:
                    return None, ApiError(502), False, None
                body = bytearray()
                for chunk in response.iter_bytes():
                    remaining(deadline)
                    body.extend(chunk)
                result = json.loads(body, parse_float=Decimal, parse_constant=_reject_constant)
                remaining(deadline)
                return result, None, False, None
        except httpx.RequestError as exc:
            _log_request_error(exc)
            if isinstance(exc, httpx.TimeoutException):
                return None, ApiError(504), True, None
            if isinstance(exc, httpx.NetworkError | httpx.RemoteProtocolError | httpx.ProxyError):
                return None, ApiError(503), True, None
            return None, ApiError(502), False, None
        except (ValueError, DecimalException, RecursionError):
            return None, ApiError(502), False, None
        except ApiError as exc:
            return None, exc, True, None


def _tls_verification(ca_file: Path | None) -> ssl.SSLContext | bool:
    if ca_file is None:
        return True

    context = httpx.create_ssl_context(trust_env=False)
    try:
        context.load_verify_locations(cafile=ca_file)
    except FileNotFoundError:
        raise ValueError("MOEX_CA_FILE: CA-файл не найден") from None
    except (ssl.SSLError, ValueError):
        raise ValueError("MOEX_CA_FILE: ожидается PEM-файл с CA-сертификатами") from None
    except OSError:
        raise ValueError("MOEX_CA_FILE: не удалось прочитать CA-файл") from None
    return context


def _log_request_error(exc: httpx.RequestError) -> None:
    cause: BaseException | None = exc
    while cause is not None:
        if isinstance(cause, ssl.SSLError):
            reason = getattr(cause, "verify_message", None) or cause.reason or type(cause).__name__
            logger.warning("MOEX request failed type=%s tls_reason=%s", type(exc).__name__, reason)
            return
        cause = cause.__cause__
    logger.warning("MOEX request failed type=%s", type(exc).__name__)


def _reject_constant(value: str):
    raise ValueError(f"Invalid JSON number: {value}")


def _retry_after(headers: httpx.Headers) -> int:
    value = headers.get("Retry-After", "").strip()
    if value.isascii() and value.isdecimal():
        return int(value) if len(value) <= 15 else 10**15
    try:
        retry_at = parsedate_to_datetime(value)
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=UTC)
        return max(0, ceil((retry_at - datetime.now(UTC)).total_seconds()))
    except (ValueError, TypeError, OverflowError):
        return 60
