import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError, TimeoutError
from starlette.exceptions import HTTPException

from app.api import health
from app.api.router import router
from app.core.config import Settings
from app.core.exceptions import ApiError, database_unavailable
from app.db.session import create_database
from app.integrations.moex.client import MoexClient
from app.services.candle import CandleSync

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    *,
    moex_transport: httpx.BaseTransport | None = None,
) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine, app.state.session_factory = create_database(settings)
        try:
            moex = MoexClient(settings, moex_transport)
            try:
                app.state.moex = moex
                app.state.candle_sync = CandleSync(settings, moex)
                yield
            finally:
                moex.close()
        finally:
            engine.dispose()

    app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

    @app.exception_handler(ApiError)
    async def api_error(_request: Request, exc: ApiError):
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

    @app.middleware("http")
    async def unexpected_error(request: Request, call_next):
        try:
            return await call_next(request)
        except (OperationalError, InterfaceError, TimeoutError):
            return database_unavailable().response()
        except DBAPIError as exc:
            if exc.connection_invalidated:
                return database_unavailable().response()
            logger.error("Database request failed (%s)", type(exc).__name__)
        except Exception as exc:
            logger.error("Request failed (%s)", type(exc).__name__)
        return ApiError(500).response()

    app.include_router(router)
    app.include_router(health.router)
    return app


app = create_app()
