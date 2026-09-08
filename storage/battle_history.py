"""Accumulating archive of event battles — SVS, Canyon Clash, Alliance
Mobilization. One row per battle, keyed by a stable battle_id
(``{event}-{YYYY-MM-DD}``). Each capture of a matchup or result merges its
decoded fields into the row; the user's free-text ``notes`` (opponent intel
etc., edited from the web page) is never touched by a decode.

The latest-only snapshots (canyon_clash.json / svs.json / alliance_mobilization
.json) stay the "live" view — this file is the long-term record.
"""
import logging
import pathlib
import time

import config
from storage.io import read_json, upsert_keyed_json

logger = logging.getLogger(__name__)

HISTORY_FILE = pathlib.Path(config.DATA_DIR) / "battle_history.json"


def record_battle(battle_id: str, event: str, title: str, summary: dict) -> None:
    """Upsert one battle. `summary` holds the decoded fields (matchup, schedule,
    result, points/rank …); `notes` is left to the user and preserved."""
    row = {
        "battle_id": battle_id,
        "event": event,
        "title": title,
        "updated_at": time.time(),
        **summary,
    }
    row.setdefault("first_seen", row["updated_at"])
    upsert_keyed_json(HISTORY_FILE, [row], "battle_id",
                      recency_field="updated_at", field_merge=True)
    logger.info("Battle history: recorded %s", battle_id)


def load_battles() -> list[dict]:
    rows = read_json(HISTORY_FILE, [])
    rows.sort(key=lambda r: r.get("first_seen", 0), reverse=True)
    return rows


def get_battle(battle_id: str) -> dict | None:
    return next((r for r in read_json(HISTORY_FILE, []) if r.get("battle_id") == battle_id), None)


def set_notes(battle_id: str, notes: str) -> bool:
    """Save the user's notes for an existing battle. Returns False if unknown."""
    rows = read_json(HISTORY_FILE, [])
    for r in rows:
        if r.get("battle_id") == battle_id:
            r["notes"] = notes
            upsert_keyed_json(HISTORY_FILE, [r], "battle_id",
                              recency_field="updated_at", field_merge=True)
            return True
    return False
