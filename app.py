"""Entrypoint for running the Vaynakh Dictionary API & Web UI locally (`python app.py`)."""

from __future__ import annotations

from vaynakh.api import create_app
from vaynakh.config import Settings

settings = Settings.from_env()
app = create_app(settings)


def init_db() -> None:
    app.config["VAYNAKH_REPO"].init_db(app.config["VAYNAKH_SETTINGS"])


if __name__ == "__main__":
    init_db()
    print(f"Vaynakh Dictionary API & Web UI: http://localhost:{settings.port}")
    print(f"Stats: http://localhost:{settings.port}/stats")
    print(f"Search Latin: http://localhost:{settings.port}/search?q=lamaz")
    app.run(debug=settings.debug, host="0.0.0.0", port=settings.port)
