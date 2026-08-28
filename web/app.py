"""Flask application factory."""
import logging
import pathlib
from datetime import datetime

import config
from protocol.registry import registry

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s — %(message)s",
)


def create_app() -> "Flask":
    from flask import Flask
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.secret_key = "wos-analytics-local"

    # Load persisted settings (ADB path, etc.)
    from storage import settings as app_settings
    app_settings.load()

    # Load user-registered protocols from disk
    registry.load_from_file(config.PROTOCOLS_FILE)

    from web.routes import bp
    app.register_blueprint(bp)

    @app.template_filter("timestamp_to_str")
    def _timestamp_to_str(ts: int) -> str:
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")

    return app
