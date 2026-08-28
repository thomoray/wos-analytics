"""Protocol discovery — runs on every capture to surface unknown protocol IDs."""
import logging
from dataclasses import dataclass, field

from protocol.frame_decoder import RawFrame
from protocol.registry import registry

logger = logging.getLogger(__name__)

HEX_PREVIEW_BYTES = 64


@dataclass
class ProtocolObservation:
    protocol_id: int
    direction: str
    frame_count: int
    first_seen: float       # Unix timestamp
    last_seen: float        # Unix timestamp
    frame_preview_hex: str  # First HEX_PREVIEW_BYTES bytes of body as hex string
    is_known: bool


@dataclass
class DiscoveryReport:
    session_id: str
    total_frames: int
    protocol_counts: dict[int, int]             # protocol_id → total frame count
    protocol_timeline: dict[int, float]         # protocol_id → first seen timestamp
    observations: dict[int, ProtocolObservation]
    unknown_protocols: list[int]                # IDs not in registry at capture time

    def to_dict(self) -> dict:
        return {
            "session_id": self.session_id,
            "total_frames": self.total_frames,
            "protocol_counts": {str(k): v for k, v in self.protocol_counts.items()},
            "protocol_timeline": {str(k): v for k, v in self.protocol_timeline.items()},
            "unknown_protocols": self.unknown_protocols,
            "observations": {
                str(pid): {
                    "protocol_id": obs.protocol_id,
                    "direction": obs.direction,
                    "frame_count": obs.frame_count,
                    "first_seen": obs.first_seen,
                    "last_seen": obs.last_seen,
                    "frame_preview_hex": obs.frame_preview_hex,
                    "is_known": obs.is_known,
                    "name": registry.get_config(obs.protocol_id).name
                    if registry.is_known(obs.protocol_id)
                    else None,
                }
                for pid, obs in self.observations.items()
            },
        }


class DiscoveryLogger:
    """
    Accumulates observations about all frames seen in a capture.
    Call record() for every frame, then generate_report() at the end.
    """

    def __init__(self, session_id: str):
        self.session_id = session_id
        self._counts: dict[int, int] = {}
        self._first_seen: dict[int, float] = {}
        self._last_seen: dict[int, float] = {}
        self._previews: dict[int, str] = {}
        self._directions: dict[int, str] = {}
        self._total = 0

    def record(self, frame: RawFrame) -> None:
        pid = frame.protocol_type
        self._total += 1
        self._counts[pid] = self._counts.get(pid, 0) + 1

        ts = frame.timestamp
        if pid not in self._first_seen or ts < self._first_seen[pid]:
            self._first_seen[pid] = ts
        if pid not in self._last_seen or ts > self._last_seen[pid]:
            self._last_seen[pid] = ts

        if pid not in self._previews:
            self._previews[pid] = frame.body[:HEX_PREVIEW_BYTES].hex(" ")
            self._directions[pid] = frame.direction

    def generate_report(self) -> DiscoveryReport:
        unknown = [pid for pid in self._counts if not registry.is_known(pid)]

        observations = {}
        for pid, count in self._counts.items():
            observations[pid] = ProtocolObservation(
                protocol_id=pid,
                direction=self._directions.get(pid, "unknown"),
                frame_count=count,
                first_seen=self._first_seen.get(pid, 0.0),
                last_seen=self._last_seen.get(pid, 0.0),
                frame_preview_hex=self._previews.get(pid, ""),
                is_known=registry.is_known(pid),
            )

        return DiscoveryReport(
            session_id=self.session_id,
            total_frames=self._total,
            protocol_counts=dict(self._counts),
            protocol_timeline=dict(self._first_seen),
            observations=observations,
            unknown_protocols=sorted(unknown),
        )
