"""TCP stream reassembly from raw segments."""
from dataclasses import dataclass, field
from typing import Literal


@dataclass
class TCPSegment:
    src_ip: str
    dst_ip: str
    src_port: int
    dst_port: int
    seq: int
    data: bytes
    timestamp: float


# 4-tuple uniquely identifies a TCP stream direction
StreamKey = tuple[str, int, str, int]  # (src_ip, src_port, dst_ip, dst_port)


class TCPStream:
    """
    Reassembles a single unidirectional TCP byte stream from out-of-order segments.

    Handles:
    - Out-of-order delivery (sorts by sequence number)
    - Retransmissions (deduplicates overlapping byte ranges)
    - Gaps (skips forward if a gap exists — best effort)
    """

    def __init__(self, key: StreamKey):
        self.key = key
        self.src_ip, self.src_port, self.dst_ip, self.dst_port = key
        self._segments: list[TCPSegment] = []
        self.first_seq: int | None = None

    @property
    def direction(self) -> Literal["client_to_server", "server_to_client"]:
        from config import GAME_PORT
        return "client_to_server" if self.dst_port == GAME_PORT else "server_to_client"

    def add_segment(self, seg: TCPSegment) -> None:
        if seg.data:
            self._segments.append(seg)
            if self.first_seq is None or seg.seq < self.first_seq:
                self.first_seq = seg.seq

    def get_ordered_bytes(self) -> bytes:
        """Return the reassembled byte stream, handling overlaps and gaps."""
        if not self._segments:
            return b""

        # Sort by sequence number
        sorted_segs = sorted(self._segments, key=lambda s: s.seq)
        base_seq = sorted_segs[0].seq

        # Build a byte array, placing each segment at its relative offset
        buf: list[tuple[int, bytes]] = []
        for seg in sorted_segs:
            offset = seg.seq - base_seq
            buf.append((offset, seg.data))

        # Merge: walk forward, skip retransmitted bytes
        result = bytearray()
        cursor = 0
        for offset, data in sorted(buf):
            if offset > cursor:
                # Gap — skip forward (append zeros to keep offsets valid, but
                # frame decoders handle partial data gracefully)
                result.extend(b"\x00" * (offset - cursor))
                cursor = offset
            if offset < cursor:
                # Overlap — trim the beginning of this segment
                trim = cursor - offset
                data = data[trim:]
                offset = cursor
            if data:
                result.extend(data)
                cursor = offset + len(data)

        return bytes(result)

    def get_timestamps(self) -> list[float]:
        """Return timestamps of all segments in order."""
        return [s.timestamp for s in sorted(self._segments, key=lambda s: s.seq)]
