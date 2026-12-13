from alembic import context
from sqlalchemy import create_engine, pool

from app.core.config import Settings
from app.models import Instrument

target_metadata = Instrument.metadata


def migrate(connection):
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(
        url=Settings().database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    connection = context.config.attributes.get("connection")
    if connection is not None:
        migrate(connection)
    else:
        engine = create_engine(
            Settings().database_url, poolclass=pool.NullPool, hide_parameters=True
        )
        try:
            with engine.connect() as connection:
                migrate(connection)
        finally:
            engine.dispose()
