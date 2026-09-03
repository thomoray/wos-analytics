"""Accumulating directories keyed by a stable game id.

Unlike the per-capture snapshots in storage/snapshot.py, these files grow across
captures: each capture updates only the rows it saw and leaves the rest intact.
Both are list-of-dicts JSON; newer rows (higher `seen_at`) win.

  data/states.json  — world-map state directory (protocol 10920), key "state"
  data/chiefs.json  — chief profiles (protocol 1010), key "player_id"
"""
import logging
import pathlib

import config
from storage.io import read_json, upsert_keyed_json

logger = logging.getLogger(__name__)

STATES_FILE = pathlib.Path(config.DATA_DIR) / "states.json"
CHIEFS_FILE = pathlib.Path(config.DATA_DIR) / "chiefs.json"


def merge_states(states: list[dict]) -> int:
    total = len(upsert_keyed_json(STATES_FILE, states, "state"))
    logger.info("Merged %d states → states.json (%d total)", len(states), total)
    return total


def load_states() -> list[dict]:
    return read_json(STATES_FILE, [])


def merge_chiefs(chiefs: list[dict]) -> int:
    total = len(upsert_keyed_json(CHIEFS_FILE, chiefs, "player_id", field_merge=True))
    logger.info("Merged %d chief profiles → chiefs.json (%d total)", len(chiefs), total)
    return total


def load_chiefs() -> list[dict]:
    return read_json(CHIEFS_FILE, [])
