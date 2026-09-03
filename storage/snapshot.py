"""Save and load capture session snapshots as JSON.

Two kinds of files live under data/:
  * per-session history — data/{session_id}_meta.json,
    data/{session_id}_{protocol_id}.json, data/{session_id}_discovery.json.
    One set per capture, never merged. Source for the /results A/B calculator.
  * merged "latest" state — data/latest/{wire_protocol_id}.json. One file per
    real wire protocol, holding every category it fans out into, updated in
    place on each capture. This subdirectory is deliberately outside every
    glob below (*_meta.json, *_[0-9]*.json) so the history readers never see it.
"""
import json
import logging
import os
import pathlib
import time
from dataclasses import asdict, dataclass, field, fields

import config
from protocol.known.base import PlayerRecord

logger = logging.getLogger(__name__)


def record_to_dict(r: PlayerRecord) -> dict:
    """Serialised PlayerRecord shape used in every dataset file."""
    return {
        "player_id": r.player_id,
        "player_name": r.player_name,
        "value": r.value,
        "rank": r.rank,
    }


def _atomic_write(path: pathlib.Path, text: str) -> None:
    """Write via a temp file + os.replace so a concurrent reader (the web
    server) never sees a half-written file. Always UTF-8 — in-game names carry
    CJK / decorative Unicode that the Windows default codepage can't encode."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _kwargs_for(cls, data: dict) -> dict:
    """Keep only keys that are real fields of `cls` — tolerates older files."""
    known = {f.name for f in fields(cls)}
    return {k: v for k, v in data.items() if k in known}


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
        _atomic_write(path, json.dumps(asdict(meta), indent=2))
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
        _atomic_write(path, json.dumps(asdict(dataset), indent=2))
        logger.info("Saved %d records for protocol %d → %s", len(records), protocol_id, path.name)
        return path

    def save_discovery(self, session_id: str, report_dict: dict) -> None:
        path = self.data_dir / f"{session_id}_discovery.json"
        _atomic_write(path, json.dumps(report_dict, indent=2))
        logger.info("Saved discovery report: %s", path.name)

    def save_event_schedule(self, session_id: str, activities: list[dict]) -> None:
        """Latest-only snapshot of the in-game Events calendar (protocol 9901)."""
        payload = {
            "session_id": session_id,
            "captured_at": time.time(),
            "activities": activities,
        }
        _atomic_write(self.data_dir / "event_schedule.json", json.dumps(payload, indent=2))
        logger.info("Saved event schedule: %d activities", len(activities))

    def load_event_schedule(self) -> dict | None:
        path = self.data_dir / "event_schedule.json"
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text())
        except Exception:
            return None

    def merge_states(self, states: list[dict]) -> int:
        """Upsert per-state records into data/states.json, keyed by state number.

        Each capture only touches the states it saw; the rest of the file is
        left intact. Returns the resulting total count.
        """
        path = self.data_dir / "states.json"
        existing: dict[int, dict] = {}
        if path.exists():
            try:
                for row in json.loads(path.read_text(encoding="utf-8")):
                    existing[row["state"]] = row
            except Exception as exc:
                logger.warning("Could not read states.json, starting fresh: %s", exc)
        for s in states:
            cur = existing.get(s["state"], {})
            # Older re-processed pans must not clobber newer state data.
            if s.get("seen_at", 0) >= cur.get("seen_at", 0):
                existing[s["state"]] = {**cur, **s}
            else:
                existing[s["state"]] = {**s, **cur}
        ordered = [existing[k] for k in sorted(existing)]
        _atomic_write(path, json.dumps(ordered, indent=2, ensure_ascii=False))
        logger.info("Merged %d states → states.json (%d total)", len(states), len(ordered))
        return len(ordered)

    def load_states(self) -> list[dict]:
        path = self.data_dir / "states.json"
        if not path.exists():
            return []
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return []

    def merge_chiefs(self, chiefs: list[dict]) -> int:
        """Upsert Chief Profile records into data/chiefs.json, keyed by player
        id. Field-level merge — a sparse "viewed player" record never blanks
        out fields a richer capture already has. Returns the total count.
        """
        path = self.data_dir / "chiefs.json"
        existing: dict[int, dict] = {}
        if path.exists():
            try:
                for row in json.loads(path.read_text(encoding="utf-8")):
                    existing[row["player_id"]] = row
            except Exception as exc:
                logger.warning("Could not read chiefs.json, starting fresh: %s", exc)
        for c in chiefs:
            cur = existing.get(c["player_id"], {})
            newer = c.get("seen_at", 0) >= cur.get("seen_at", 0)
            for k, v in c.items():
                if v is None:
                    continue
                if newer or k not in cur:
                    cur[k] = v
            existing[c["player_id"]] = cur
        ordered = [existing[k] for k in sorted(existing)]
        _atomic_write(path, json.dumps(ordered, indent=2, ensure_ascii=False))
        logger.info("Merged %d chief profiles → chiefs.json (%d total)", len(chiefs), len(ordered))
        return len(ordered)

    def load_chiefs(self) -> list[dict]:
        path = self.data_dir / "chiefs.json"
        if not path.exists():
            return []
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return []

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

        payload = {
            "wire_protocol_id": current.wire_protocol_id,
            "updated_at": current.updated_at,
            "categories": {k: asdict(v) for k, v in current.categories.items()},
        }
        _atomic_write(self._latest_path(wire_id), json.dumps(payload, indent=2))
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
            try:
                data = json.loads(path.read_text())
                metas.append(SessionMeta(**_kwargs_for(SessionMeta, data)))
            except Exception as exc:
                logger.warning("Skipping corrupt meta %s: %s", path.name, exc)
        metas.sort(key=lambda m: m.captured_at, reverse=True)
        return metas

    def load_meta(self, session_id: str) -> SessionMeta | None:
        path = self.data_dir / f"{session_id}_meta.json"
        if not path.exists():
            return None
        try:
            return SessionMeta(**_kwargs_for(SessionMeta, json.loads(path.read_text())))
        except Exception:
            return None

    def load_dataset(self, session_id: str, protocol_id: int) -> ProtocolDataset | None:
        path = self.data_dir / f"{session_id}_{protocol_id}.json"
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text())
            return ProtocolDataset(**data)
        except Exception as exc:
            logger.warning("Failed to load dataset %s: %s", path.name, exc)
            return None

    def load_discovery(self, session_id: str) -> dict | None:
        path = self.data_dir / f"{session_id}_discovery.json"
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text())
        except Exception:
            return None

    def list_datasets_for_session(self, session_id: str) -> list[ProtocolDataset]:
        datasets = []
        for path in self.data_dir.glob(f"{session_id}_[0-9]*.json"):
            try:
                data = json.loads(path.read_text())
                datasets.append(ProtocolDataset(**data))
            except Exception:
                pass
        return datasets

    def get_all_datasets(self) -> list[ProtocolDataset]:
        """Return all per-session protocol datasets, newest first.

        Globs data/ only (non-recursive) — data/latest/*.json is invisible here.
        """
        datasets = []
        for path in self.data_dir.glob("*_[0-9]*.json"):
            if "_meta" in path.name or "_discovery" in path.name:
                continue
            try:
                data = json.loads(path.read_text())
                datasets.append(ProtocolDataset(**data))
            except Exception:
                pass
        datasets.sort(key=lambda d: d.captured_at, reverse=True)
        return datasets

    # ------------------------------------------------------------------
    # Read — merged "latest" state
    # ------------------------------------------------------------------

    def load_latest(self, wire_id: int) -> LatestProtocolFile | None:
        path = self._latest_path(wire_id)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text())
            return LatestProtocolFile(
                wire_protocol_id=data["wire_protocol_id"],
                updated_at=data.get("updated_at", 0.0),
                categories={
                    k: LatestCategory(**v) for k, v in data.get("categories", {}).items()
                },
            )
        except Exception as exc:
            logger.warning("Failed to load latest/%s.json: %s", wire_id, exc)
            return None

    def load_latest_category(self, wire_id: int, protocol_id: int) -> LatestCategory | None:
        latest = self.load_latest(wire_id)
        if latest is None:
            return None
        return latest.categories.get(str(protocol_id))

    def list_latest(self) -> list[LatestProtocolFile]:
        out = []
        for path in self.latest_dir.glob("*.json"):
            try:
                wire_id = int(path.stem)
            except ValueError:
                continue
            latest = self.load_latest(wire_id)
            if latest is not None:
                out.append(latest)
        out.sort(key=lambda f: f.updated_at, reverse=True)
        return out
