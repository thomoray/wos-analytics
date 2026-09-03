"""Flask application factory."""
import logging
import pathlib
from datetime import datetime, timezone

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

    # Load persisted settings + user-registered protocols
    config.bootstrap()

    from web.routes import bp
    app.register_blueprint(bp)

    from web.scheduler import init_scheduler
    init_scheduler(app)

    @app.template_filter("timestamp_to_str")
    def _timestamp_to_str(ts: int) -> str:
        """Local wall-clock — for 'when did this happen on my machine' timestamps."""
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")

    @app.template_filter("timestamp_to_utc")
    def _timestamp_to_utc(ts: int) -> str:
        """UTC — for game-defined times (event windows), which are always UTC."""
        return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    @app.template_filter("event_end_utc")
    def _event_end_utc(ts: int) -> str:
        """Like timestamp_to_utc, but render an exact midnight as the previous
        day's 24:00 — the convention the in-game Events calendar uses."""
        dt = datetime.fromtimestamp(ts, timezone.utc)
        if (dt.hour, dt.minute, dt.second) == (0, 0, 0):
            prev = datetime.fromtimestamp(ts - 86400, timezone.utc)
            return prev.strftime("%Y-%m-%d") + " 24:00 UTC"
        return dt.strftime("%Y-%m-%d %H:%M UTC")

    return app
