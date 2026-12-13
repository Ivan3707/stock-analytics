import logging
import re
from contextlib import asynccontextmanager
from time import monotonic
from uuid import uuid4

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError, TimeoutError
from starlette.exceptions import HTTPException

from app.api import health
from app.api.router import router
from app.core.config import Settings
from app.core.exceptions import ApiError, database_unavailable
from app.core.logging import event, logger, request_id
from app.core.metrics import Metrics
from app.db.session import create_database
from app.integrations.moex.client import MoexClient
from app.schemas.common import TICKER_PATTERN
from app.services.candle import CandleSync

METHODS = {"GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"}


def create_app(
    settings: Settings | None = None,
    *,
    moex_transport: httpx.BaseTransport | None = None,
) -> FastAPI:
    settings = settings or Settings()
    logger.setLevel(settings.log_level)
    metrics = Metrics()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine, app.state.session_factory = create_database(settings)
        try:
            moex = MoexClient(settings, moex_transport, metrics=metrics)
            try:
                app.state.moex = moex
                app.state.candle_sync = CandleSync(settings, moex, metrics=metrics)
                event("app_started")
                yield
            finally:
                moex.close()
        finally:
            engine.dispose()
            event("app_stopped")

    app = FastAPI(title=settings.app_name, version="0.1.1", lifespan=lifespan)
    app.state.metrics = metrics

    @app.get(
        "/metrics",
        response_class=Response,
        tags=["Служебные методы"],
        responses={200: {"content": {"text/plain": {"schema": {"type": "string"}}}}},
    )
    def export_metrics():
        return Response(
            generate_latest(metrics.registry), headers={"Content-Type": CONTENT_TYPE_LATEST}
        )

    @app.exception_handler(ApiError)
    async def api_error(_request: Request, exc: ApiError):
        if exc.info.code == "DATABASE_UNAVAILABLE":
            event("database_unavailable", logging.ERROR)
        if exc.info.code == "MOEX_BAD_RESPONSE":
            event("moex_bad_response", logging.WARNING)
        return exc.response()

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError):
        error = ApiError(422)
        error.info.details = [
            {"field": ".".join(map(str, item["loc"])), "type": item["type"]}
            for item in exc.errors()
        ]
        return error.response()

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, exc: HTTPException):
        error = ApiError(exc.status_code)
        error.headers = exc.headers
        return error.response()

    async def safe_response(request: Request, call_next):
        try:
            return await call_next(request)
        except (OperationalError, InterfaceError, TimeoutError):
            return await api_error(request, database_unavailable())
        except DBAPIError as exc:
            if exc.connection_invalidated:
                return await api_error(request, database_unavailable())
            event("database_error", logging.ERROR, error_type=type(exc).__name__)
        except Exception as exc:
            event("unhandled_exception", logging.ERROR, error_type=type(exc).__name__)
        return ApiError(500).response()

    @app.middleware("http")
    async def observe(request: Request, call_next):
        token = request_id.set(uuid4().hex)
        started = monotonic()
        path = request.scope["path"]
        user_request = path not in {"/health", "/metrics"}
        if user_request:
            metrics.active.inc()
        try:
            response = await safe_response(request, call_next)
            response.headers["X-Request-ID"] = request_id.get()
            status = response.status_code
            elapsed = monotonic() - started
            method = request.method if request.method in METHODS else "OTHER"
            route = getattr(request.scope.get("route"), "path", "unknown")
            if user_request or (path == "/health" and status >= 400):
                metrics.requests.labels(method, route, str(status)).inc()
                metrics.duration.labels(method, route).observe(elapsed)
            if user_request or status >= 400:
                ticker = request.path_params.get("ticker")
                fields = {}
                if ticker and re.fullmatch(TICKER_PATTERN, ticker):
                    fields["ticker"] = ticker.upper()
                event(
                    "request_completed",
                    logging.ERROR if status >= 500 else logging.INFO,
                    method=method,
                    route=route,
                    status_code=status,
                    duration_ms=round(elapsed * 1000, 3),
                    **fields,
                )
            return response
        finally:
            if user_request:
                metrics.active.dec()
            request_id.reset(token)

    app.include_router(router)
    app.include_router(health.router)
    return app
