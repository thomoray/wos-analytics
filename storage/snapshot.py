"""Save and load capture session snapshots as JSON.

Two kinds of files live under data/:
  * per-session history — data/{session_id}_meta.json,
    data/{session_id}_{protocol_id}.json, data/{session_id}_discovery.json.
    One set per capture, never merged. Source for the /results A/B calculator.
  * merged "latest" state — data/latest/{wire_protocol_id}.json. One file per
    real wire protocol, holding every category it fans out into, updated in
    place on each capture. This subdirectory is deliberately outside every
    glob below (*_meta.json, *_[0-9]*.json) so the history readers never see it.

Accumulating directories keyed by a stable id (states.json, chiefs.json) live
in storage/directories.py.
"""
import logging
import pathlib
import time
from dataclasses import asdict, dataclass, field

import config
from protocol.known.base import PlayerRecord
from storage.io import dataclass_from_dict, read_json, write_json_atomic

logger = logging.getLogger(__name__)


def record_to_dict(r: PlayerRecord) -> dict:
    """Serialised PlayerRecord shape used in every dataset file."""
    return {
        "player_id": r.player_id,
        "player_name": r.player_name,
        "value": r.value,
        "rank": r.rank,
    }


@dataclass
class SessionMeta:
    session_id: str       # e.g. "capture-20260828-143022"
    captured_at: float    # Unix timestamp
    protocols_decoded: list[int]
    record_counts: dict[str, int]   # str(protocol_id) → count
    source: str = "manual"          # manual | scheduled | cli | cli-reprocess
    # Legacy fields kept so pre-refactor *_meta.json still load. New files
    # leave them None.
    event_id: str | None = None
    event_name: str | None = None
    phase: str | None = None


@dataclass
class ProtocolDataset:
    session_id: str
    protocol_id: int
    protocol_name: str
    value_field: str | None
    captured_at: float
    records: list[dict]   # serialised PlayerRecord dicts


@dataclass
class LatestCategory:
    protocol_id: int
    protocol_name: str
    value_field: str | None
    captured_at: float
    session_id: str
    records: list[dict]   # record_to_dict shape


@dataclass
class LatestProtocolFile:
    wire_protocol_id: int
    updated_at: float
    categories: dict[str, "LatestCategory"] = field(default_factory=dict)  # str(protocol_id) → LatestCategory


class SnapshotStore:
    """
    Manages JSON snapshot files under data/.

    File layout:
        data/{session_id}_meta.json              — session metadata
        data/{session_id}_{proto_id}.json        — decoded records per protocol
        data/{session_id}_discovery.json         — discovery report
        data/latest/{wire_proto_id}.json         — merged current state per wire protocol
    """

    def __init__(self, data_dir: str | pathlib.Path = config.DATA_DIR):
        self.data_dir = pathlib.Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.latest_dir = self.data_dir / "latest"
        self.latest_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Write — per-session history
    # ------------------------------------------------------------------

    def save_meta(self, meta: SessionMeta) -> None:
        path = self.data_dir / f"{meta.session_id}_meta.json"
        write_json_atomic(path, asdict(meta))
        logger.info("Saved session meta: %s", path.name)

    def save_dataset(
        self,
        session_id: str,
        protocol_id: int,
        protocol_name: str,
        value_field: str | None,
        records: list[PlayerRecord],
    ) -> pathlib.Path:
        dataset = ProtocolDataset(
            session_id=session_id,
            protocol_id=protocol_id,
            protocol_name=protocol_name,
            value_field=value_field,
            captured_at=time.time(),
            records=[record_to_dict(r) for r in records],
        )
        path = self.data_dir / f"{session_id}_{protocol_id}.json"
        write_json_atomic(path, asdict(dataset))
        logger.info("Saved %d records for protocol %d → %s", len(records), protocol_id, path.name)
        return path

    def save_discovery(self, session_id: str, report_dict: dict) -> None:
        path = self.data_dir / f"{session_id}_discovery.json"
        write_json_atomic(path, report_dict)
        logger.info("Saved discovery report: %s", path.name)

    def save_event_schedule(self, session_id: str, activities: list[dict]) -> dict:
        """Latest-only snapshot of the in-game Events calendar (protocol 9901).
        Returns the payload it wrote."""
        payload = {
            "session_id": session_id,
            "captured_at": time.time(),
            "activities": activities,
        }
        write_json_atomic(self.data_dir / "event_schedule.json", payload)
        logger.info("Saved event schedule: %d activities", len(activities))
        return payload

    def load_event_schedule(self) -> dict | None:
        return read_json(self.data_dir / "event_schedule.json", None)

    def save_canyon_clash(self, session_id: str, overview: dict) -> dict:
        """Latest-only snapshot of the Canyon Clash bracket (protocol 15937).
        Returns the payload it wrote."""
        payload = {
            "session_id": session_id,
            "captured_at": time.time(),
            **overview,
        }
        write_json_atomic(self.data_dir / "canyon_clash.json", payload)
        logger.info("Saved Canyon Clash overview: %s", session_id)
        return payload

    def load_canyon_clash(self) -> dict | None:
        return read_json(self.data_dir / "canyon_clash.json", None)

    def save_alliance_mobilization(self, session_id: str, data: dict) -> dict:
        """Latest-only snapshot of the Alliance Mobilization Leaderboard
        (protocols 10159/10160/10161)."""
        payload = {"session_id": session_id, "captured_at": time.time(), **data}
        write_json_atomic(self.data_dir / "alliance_mobilization.json", payload)
        logger.info("Saved Alliance Mobilization leaderboard: %s", session_id)
        return payload

    def load_alliance_mobilization(self) -> dict | None:
        return read_json(self.data_dir / "alliance_mobilization.json", None)

    def save_svs(self, session_id: str, data: dict) -> dict:
        """Latest-only snapshot of the SVS matchup + schedule (protocol 13052).
        `data` may be a merge of prior snapshots, so session_id/captured_at are
        written last to reflect this capture."""
        payload = {**data, "session_id": session_id, "captured_at": time.time()}
        write_json_atomic(self.data_dir / "svs.json", payload)
        logger.info("Saved SVS match: %s", session_id)
        return payload

    def load_svs(self) -> dict | None:
        return read_json(self.data_dir / "svs.json", None)

    def save_arena(self, session_id: str, data: dict) -> dict:
        """Latest-only snapshot of the Arena of Glory ranking (protocol 8451)."""
        payload = {"session_id": session_id, "captured_at": time.time(), **data}
        write_json_atomic(self.data_dir / "arena.json", payload)
        logger.info("Saved Arena of Glory ranking: %s", session_id)
        return payload

    def load_arena(self) -> dict | None:
        return read_json(self.data_dir / "arena.json", None)

    # ------------------------------------------------------------------
    # Write — merged "latest" state
    # ------------------------------------------------------------------

    def _latest_path(self, wire_id: int) -> pathlib.Path:
        return self.latest_dir / f"{wire_id}.json"

    def merge_latest(self, wire_id: int, categories: list[LatestCategory]) -> LatestProtocolFile:
        """Read-modify-write data/latest/{wire_id}.json.

        Each incoming category wholesale-replaces its key; every other existing
        category is left intact (a capture that only saw KOI stage 5 must not
        wipe stages 1-4). Creates the file if absent.
        """
        current = self.load_latest(wire_id) or LatestProtocolFile(
            wire_protocol_id=wire_id, updated_at=0.0, categories={}
        )
        for cat in categories:
            current.categories[str(cat.protocol_id)] = cat
        current.updated_at = time.time()

        write_json_atomic(self._latest_path(wire_id), {
            "wire_protocol_id": current.wire_protocol_id,
            "updated_at": current.updated_at,
            "categories": {k: asdict(v) for k, v in current.categories.items()},
        })
        logger.info(
            "Merged %d categor%s into latest/%d.json",
            len(categories), "y" if len(categories) == 1 else "ies", wire_id,
        )
        return current

    # ------------------------------------------------------------------
    # Read — per-session history
    # ------------------------------------------------------------------

    def list_sessions(self) -> list[SessionMeta]:
        metas = []
        for path in self.data_dir.glob("*_meta.json"):
            data = read_json(path, None)
            if data is not None:
                metas.append(dataclass_from_dict(SessionMeta, data))
        metas.sort(key=lambda m: m.captured_at, reverse=True)
        return metas

    def load_meta(self, session_id: str) -> SessionMeta | None:
        data = read_json(self.data_dir / f"{session_id}_meta.json", None)
        return dataclass_from_dict(SessionMeta, data) if data is not None else None

    def load_dataset(self, session_id: str, protocol_id: int) -> ProtocolDataset | None:
        data = read_json(self.data_dir / f"{session_id}_{protocol_id}.json", None)
        return ProtocolDataset(**data) if data is not None else None

    def load_discovery(self, session_id: str) -> dict | None:
        return read_json(self.data_dir / f"{session_id}_discovery.json", None)

    def list_datasets_for_session(self, session_id: str) -> list[ProtocolDataset]:
        out = []
        for path in self.data_dir.glob(f"{session_id}_[0-9]*.json"):
            data = read_json(path, None)
            if data is not None:
                out.append(ProtocolDataset(**data))
        return out

    def get_all_datasets(self) -> list[ProtocolDataset]:
        """Return all per-session protocol datasets, newest first.

        Globs data/ only (non-recursive) — data/latest/*.json is invisible here.
        """
        out = []
        for path in self.data_dir.glob("*_[0-9]*.json"):
            if "_meta" in path.name or "_discovery" in path.name:
                continue
            data = read_json(path, None)
            if data is not None:
                out.append(ProtocolDataset(**data))
        out.sort(key=lambda d: d.captured_at, reverse=True)
        return out

    # ------------------------------------------------------------------
    # Read — merged "latest" state
    # ------------------------------------------------------------------

    def load_latest(self, wire_id: int) -> LatestProtocolFile | None:
        data = read_json(self._latest_path(wire_id), None)
        if data is None:
            return None
        try:
            return LatestProtocolFile(
                wire_protocol_id=data["wire_protocol_id"],
                updated_at=data.get("updated_at", 0.0),
                categories={k: LatestCategory(**v) for k, v in data.get("categories", {}).items()},
            )
        except Exception as exc:
            logger.warning("Malformed latest/%s.json: %s", wire_id, exc)
            return None

    def load_latest_category(self, wire_id: int, protocol_id: int) -> LatestCategory | None:
        latest = self.load_latest(wire_id)
        return latest.categories.get(str(protocol_id)) if latest else None
