#!/usr/bin/env python3
import os
import pathlib

import config

# Ensure data directory exists
pathlib.Path(config.DATA_DIR).mkdir(parents=True, exist_ok=True)

from web.app import create_app

if __name__ == "__main__":
    app = create_app()
    print(f"WOS Analytics running at http://{config.FLASK_HOST}:{config.FLASK_PORT}")
    # use_reloader=False: the reloader forks a second process that would start a
    # duplicate capture scheduler.
    app.run(host=config.FLASK_HOST, port=config.FLASK_PORT, debug=False, use_reloader=False)
