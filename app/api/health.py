from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies import DbSession
from app.core.exceptions import database_unavailable, error_responses

router = APIRouter(tags=["Служебные методы"])


class Health(BaseModel):
    status: Literal["ok"] = "ok"


@router.get(
    "/health", summary="Проверка доступности PostgreSQL", responses=error_responses(500, 503)
)
def health(session: DbSession) -> Health:
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise database_unavailable() from exc
    return Health()
