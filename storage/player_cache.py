"""Persistent player ID → {name, values} cache across sessions."""
import json
import logging
import pathlib
import time

import config
from protocol.known.base import PlayerRecord

logger = logging.getLogger(__name__)


class PlayerCache:
    """
    Maintains a persistent mapping of player_id → {name, observed values by protocol_id}.

    Stored as data/player_cache.json.
    Enables cross-session joins: power captured Monday + SVS captured Tuesday.
    """

    def __init__(self, cache_path: str | pathlib.Path = config.PLAYER_CACHE_FILE):
        self.cache_path = pathlib.Path(cache_path)
        self._data: dict[str, dict] = {}  # keyed by str(player_id)
        self._load()

    def upsert(self, records: list[PlayerRecord], protocol_id: int) -> None:
        """Update cache with records from a decode pass."""
        now = time.time()
        for rec in records:
            key = str(rec.player_id)
            entry = self._data.setdefault(key, {
                "player_id": rec.player_id,
                "player_name": rec.player_name,
                "values": {},
                "last_seen": now,
            })
            # Update name if we have one
            if rec.player_name:
                entry["player_name"] = rec.player_name
            # Update value for this protocol
            if rec.value:
                entry["values"][str(protocol_id)] = {
                    "value": rec.value,
                    "observed_at": now,
                }
            entry["last_seen"] = now
        self._save()

    def get(self, player_id: int) -> dict | None:
        return self._data.get(str(player_id))

    def get_all(self) -> list[dict]:
        return list(self._data.values())

    def get_name(self, player_id: int) -> str | None:
        entry = self._data.get(str(player_id))
        return entry["player_name"] if entry else None

    def get_value(self, player_id: int, protocol_id: int) -> int | None:
        entry = self._data.get(str(player_id))
        if entry is None:
            return None
        val_entry = entry.get("values", {}).get(str(protocol_id))
        return val_entry["value"] if val_entry else None

    def _load(self) -> None:
        if self.cache_path.exists():
            try:
                self._data = json.loads(self.cache_path.read_text())
                logger.debug("Loaded player cache: %d entries", len(self._data))
            except Exception as exc:
                logger.warning("Failed to load player cache: %s", exc)
                self._data = {}

    def _save(self) -> None:
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(json.dumps(self._data, indent=2))
        except Exception as exc:
            logger.warning("Failed to save player cache: %s", exc)
