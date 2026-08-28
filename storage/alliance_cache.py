"""Persistent alliance ID → {name, values} cache across sessions."""
import json
import logging
import pathlib
import time

import config
from protocol.known.base import PlayerRecord

logger = logging.getLogger(__name__)


class AllianceCache:
    """
    Maintains a persistent mapping of alliance_id → {name, observed values by protocol_id}.

    Stored as data/alliance_cache.json. Populated from Alliance Detail (5138)
    responses the same way PlayerCache is populated from Member Profiles
    (1029) — alliance rids live in a separate ID space from player rids, so
    this is a distinct cache rather than an extension of PlayerCache.
    """

    def __init__(self, cache_path: str | pathlib.Path = config.ALLIANCE_CACHE_FILE):
        self.cache_path = pathlib.Path(cache_path)
        self._data: dict[str, dict] = {}
        self._load()

    def upsert(self, records: list[PlayerRecord], protocol_id: int) -> None:
        """Update cache with records from a decode pass."""
        now = time.time()
        for rec in records:
            key = str(rec.player_id)
            entry = self._data.setdefault(key, {
                "alliance_id": rec.player_id,
                "alliance_name": rec.player_name,
                "values": {},
                "last_seen": now,
            })
            if rec.player_name:
                entry["alliance_name"] = rec.player_name
            if rec.value:
                entry["values"][str(protocol_id)] = {
                    "value": rec.value,
                    "observed_at": now,
                }
            if rec.extra:
                entry.update(rec.extra)
            entry["last_seen"] = now
        self._save()

    def get(self, alliance_id: int) -> dict | None:
        return self._data.get(str(alliance_id))

    def get_all(self) -> list[dict]:
        return list(self._data.values())

    def get_name(self, alliance_id: int) -> str | None:
        entry = self._data.get(str(alliance_id))
        return entry["alliance_name"] if entry else None

    def get_value(self, alliance_id: int, protocol_id: int) -> int | None:
        entry = self._data.get(str(alliance_id))
        if entry is None:
            return None
        val_entry = entry.get("values", {}).get(str(protocol_id))
        return val_entry["value"] if val_entry else None

    def _load(self) -> None:
        if self.cache_path.exists():
            try:
                self._data = json.loads(self.cache_path.read_text())
                logger.debug("Loaded alliance cache: %d entries", len(self._data))
            except Exception as exc:
                logger.warning("Failed to load alliance cache: %s", exc)
                self._data = {}

    def _save(self) -> None:
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(json.dumps(self._data, indent=2))
        except Exception as exc:
            logger.warning("Failed to save alliance cache: %s", exc)
