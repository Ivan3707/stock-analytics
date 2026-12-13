from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


def checked_database_url(value: str):
    try:
        url = make_url(value)
    except (ArgumentError, ValueError):
        raise ValueError("Invalid TEST_DATABASE_URL") from None
    if (
        url.drivername != "postgresql+psycopg"
        or not (url.database or "").endswith("_test")
        or "dbname" in url.query
        or "database" in url.query
    ):
        raise ValueError("Use postgresql+psycopg and an explicit *_test database in the URL path")
    return url
