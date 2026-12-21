"""Flask application factory for Vaynakh Dictionary."""

from __future__ import annotations

from flask import Flask
from flask_cors import CORS

from vaynakh.api.routes import bp as api_blueprint
from vaynakh.config import Settings
from vaynakh.db import DictionaryRepository


def create_app(settings: Settings | None = None) -> Flask:
    cfg = settings or Settings.from_env()
    static_folder = str(cfg.base_dir / "static")

    flask_app = Flask(
        __name__,
        static_folder=static_folder,
        static_url_path="/static",
    )
    CORS(flask_app)

    flask_app.config["VAYNAKH_SETTINGS"] = cfg
    flask_app.config["VAYNAKH_REPO"] = DictionaryRepository(cfg.database_path)

    flask_app.register_blueprint(api_blueprint)
    return flask_app
