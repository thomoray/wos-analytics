"""Save and load capture session snapshots as JSON."""
import json
import logging
import pathlib
import time
from dataclasses import asdict, dataclass

import config
from protocol.known.base import PlayerRecord

logger = logging.getLogger(__name__)


@dataclass
class SessionMeta:
    session_id: str       # e.g. "king-of-icefield-20260828-143022"
    event_id: str
    event_name: str
    phase: str | None
    captured_at: float    # Unix timestamp
    protocols_decoded: list[int]
    record_counts: dict[str, int]   # str(protocol_id) → count


@dataclass
class ProtocolDataset:
    session_id: str
    protocol_id: int
    protocol_name: str
    value_field: str | None
    captured_at: float
    records: list[dict]   # serialised PlayerRecord dicts


class SnapshotStore:
    """
    Manages JSON snapshot files under data/.

    File layout:
        data/{session_id}_meta.json          — session metadata
        data/{session_id}_{proto_id}.json    — decoded records per protocol
        data/{session_id}_discovery.json     — discovery report
    """

    def __init__(self, data_dir: str | pathlib.Path = config.DATA_DIR):
        self.data_dir = pathlib.Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------

    def save_meta(self, meta: SessionMeta) -> None:
        path = self.data_dir / f"{meta.session_id}_meta.json"
        path.write_text(json.dumps(asdict(meta), indent=2))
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
            records=[
                {
                    "player_id": r.player_id,
                    "player_name": r.player_name,
                    "value": r.value,
                    "rank": r.rank,
                }
                for r in records
            ],
        )
        path = self.data_dir / f"{session_id}_{protocol_id}.json"
        path.write_text(json.dumps(asdict(dataset), indent=2))
        logger.info("Saved %d records for protocol %d → %s", len(records), protocol_id, path.name)
        return path

    def save_discovery(self, session_id: str, report_dict: dict) -> None:
        path = self.data_dir / f"{session_id}_discovery.json"
        path.write_text(json.dumps(report_dict, indent=2))
        logger.info("Saved discovery report: %s", path.name)

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    def list_sessions(self) -> list[SessionMeta]:
        metas = []
        for path in self.data_dir.glob("*_meta.json"):
            try:
                data = json.loads(path.read_text())
                metas.append(SessionMeta(**data))
            except Exception as exc:
                logger.warning("Skipping corrupt meta %s: %s", path.name, exc)
        metas.sort(key=lambda m: m.captured_at, reverse=True)
        return metas

    def load_meta(self, session_id: str) -> SessionMeta | None:
        path = self.data_dir / f"{session_id}_meta.json"
        if not path.exists():
            return None
        try:
            return SessionMeta(**json.loads(path.read_text()))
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
        """Return all protocol datasets across all sessions, newest first."""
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
