import re
from datetime import date

from pydantic import BaseModel

TICKER_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,35}$"


def iso_date(value: object) -> date:
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return date.fromisoformat(value)
    if type(value) is date:
        return value
    raise ValueError("Ожидается дата в формате YYYY-MM-DD")


class ErrorInfo(BaseModel):
    code: str
    message: str
    details: list[dict[str, str]] | None = None


class ErrorResponse(BaseModel):
    error: ErrorInfo
