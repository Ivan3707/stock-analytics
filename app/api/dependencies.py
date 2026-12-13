from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Path, Request
from sqlalchemy.orm import Session

from app.integrations.moex.client import MoexClient
from app.schemas.common import TICKER_PATTERN
from app.services.candle import CandleSync


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


def get_moex(request: Request) -> MoexClient:
    return request.app.state.moex


def get_candle_sync(request: Request) -> CandleSync:
    return request.app.state.candle_sync


def normalize_ticker(ticker: Annotated[str, Path(pattern=TICKER_PATTERN)]) -> str:
    return ticker.upper()


DbSession = Annotated[Session, Depends(get_session)]
Moex = Annotated[MoexClient, Depends(get_moex)]
SyncService = Annotated[CandleSync, Depends(get_candle_sync)]
Ticker = Annotated[str, Depends(normalize_ticker)]
