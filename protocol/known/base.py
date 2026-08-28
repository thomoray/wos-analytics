"""Base class for all protocol decoders."""
import logging
from dataclasses import dataclass, field
from protocol.frame_decoder import RawFrame

logger = logging.getLogger(__name__)


@dataclass
class PlayerRecord:
    player_id: int   # rid — stable join key used across all datasets
    player_name: str
    value: int       # Generic numeric value: power, score, etc.
    rank: int = 0    # Assigned after sorting
    source_protocol: int = 0
    extra: dict = field(default_factory=dict)  # optional decoder-specific metadata (e.g. leader_name, capacity)


class BaseDecoder:
    PROTOCOL_ID: int = 0

    def decode(self, frame: RawFrame) -> list[PlayerRecord]:
        raise NotImplementedError

    def is_response(self, frame: RawFrame) -> bool:
        """Return True if this frame is a matched server→client response for this protocol."""
        return frame.is_response and frame.protocol_type == self.PROTOCOL_ID

    def decode_all(self, frames: list[RawFrame]) -> list[PlayerRecord]:
        """Decode all matching response frames, deduplicate by player_id, and rank."""
        seen_ids: dict[int, PlayerRecord] = {}
        for frame in frames:
            if not self.is_response(frame):
                continue
            try:
                for rec in self.decode(frame):
                    if rec.player_id not in seen_ids:
                        seen_ids[rec.player_id] = rec
            except Exception as exc:
                logger.debug("Failed to decode %s frame: %s", self.__class__.__name__, exc)

        records = list(seen_ids.values())
        records.sort(key=lambda r: r.value, reverse=True)
        for i, rec in enumerate(records, start=1):
            rec.rank = i
            rec.source_protocol = self.PROTOCOL_ID
        return records
