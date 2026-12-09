"""WSGI entrypoint for production servers (e.g., gunicorn --preload wsgi:app)."""

from app import app, init_db

init_db()

__all__ = ["app"]
