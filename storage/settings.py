"""Persistent user settings stored in data/settings.json."""
import logging
import pathlib

import config
from storage.io import read_json, write_json_atomic

logger = logging.getLogger(__name__)

SETTINGS_FILE = pathlib.Path(config.DATA_DIR) / "settings.json"

_DEFAULTS = {
    "adb_path": config.ADB_PATH,
    "adb_serial": "",   # specific device serial to capture from ("" = auto-detect)
    "player_name": "",  # your in-game display name, used to resolve "current score" in calculators
    "alliance_rid": 0,  # your alliance's rid, used to identify "you" among Canyon Clash's teams
}

_settings: dict = {}


def load() -> None:
    """Load settings from disk. Falls back to defaults if file missing."""
    global _settings
    _settings = {**_DEFAULTS, **read_json(SETTINGS_FILE, {})}


def save(updates: dict) -> None:
    """Merge updates into current settings and persist."""
    _settings.update(updates)
    write_json_atomic(SETTINGS_FILE, _settings)
    logger.info("Saved settings: %s", updates)


def get(key: str):
    return _settings.get(key, _DEFAULTS.get(key))


def all_settings() -> dict:
    return dict(_settings)
