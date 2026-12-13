"""ASGI entry point for servers importing app.main:app."""

from app.core.logging import configure_logging
from app.factory import create_app

configure_logging()
app = create_app()
