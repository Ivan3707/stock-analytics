from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings


def create_database(settings: Settings):
    engine = create_engine(
        settings.database_url,
        pool_pre_ping=True,
        hide_parameters=True,
        pool_timeout=5,
        connect_args={"connect_timeout": 3, "options": "-c timezone=UTC"},
    )
    return engine, sessionmaker(engine, expire_on_commit=False)
