"""Flask application factory."""
import logging
import pathlib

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

    return app
