"""Persistent user settings stored in data/settings.json."""
import json
import logging
import pathlib

import config

logger = logging.getLogger(__name__)

SETTINGS_FILE = pathlib.Path(config.DATA_DIR) / "settings.json"

_DEFAULTS = {
    "adb_path": config.ADB_PATH,
    "adb_serial": "",   # specific device serial to capture from ("" = auto-detect)
    "player_name": "",  # your in-game display name, used to resolve "current score" in calculators
}

_settings: dict = {}


def load() -> None:
    """Load settings from disk. Falls back to defaults if file missing."""
    global _settings
    _settings = dict(_DEFAULTS)
    if SETTINGS_FILE.exists():
        try:
            _settings.update(json.loads(SETTINGS_FILE.read_text()))
            logger.info("Loaded settings from %s", SETTINGS_FILE)
        except Exception as exc:
            logger.warning("Failed to load settings: %s", exc)


def save(updates: dict) -> None:
    """Merge updates into current settings and persist."""
    _settings.update(updates)
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(_settings, indent=2))
    logger.info("Saved settings: %s", updates)


def get(key: str):
    return _settings.get(key, _DEFAULTS.get(key))


def all_settings() -> dict:
    return dict(_settings)
