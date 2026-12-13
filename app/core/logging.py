import json
import logging
import sys
from contextvars import ContextVar
from datetime import UTC, datetime

request_id = ContextVar("request_id", default=None)
logger = logging.getLogger("stock_analytics")


def configure_logging() -> None:
    if not logger.handlers:
        logger.addHandler(logging.StreamHandler(sys.stdout))
    logger.propagate = False
    logging.getLogger("uvicorn.access").disabled = True


def event(name: str, level: int = logging.INFO, **fields) -> None:
    if logger.isEnabledFor(level):
        record = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": logging.getLevelName(level),
            "event": name,
            "request_id": request_id.get(),
            **fields,
        }
        logger.log(level, json.dumps(record, ensure_ascii=False))
