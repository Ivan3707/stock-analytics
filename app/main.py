"""ASGI entry point for servers importing app.main:app."""

from app.factory import create_app

app = create_app()
