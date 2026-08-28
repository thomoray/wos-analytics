"""
Length-prefixed frame decoder for WOS sproto protocol.

Wire format (per-direction TCP byte stream):
  Frame = 2-byte BE length | <length> bytes of sproto-packed payload

After unpack_sproto() the payload becomes:
  count (u16 LE) | headers[0..count-1] (u16 LE each) | body bytes

RPC envelope conventions:
  Client request:  count >= 2, headers[0] is even (encodes protocol_id),
                   headers[1] is even (encodes session_id)
  Server response: count >= 2, headers[0] == 1 (skip tag 0),
                   headers[1] is even (encodes session_id)
  Server push:     count == 1 (no session pairing)

decode_all_streams() performs the request/response pairing so that every
server-response RawFrame has protocol_type set to the matching protocol ID.
"""
import logging
from dataclasses import dataclass, field
from typing import Iterator

from protocol.sproto_decoder import unpack_sproto

logger = logging.getLogger(__name__)

FRAME_LENGTH_SIZE = 2   # bytes for the 2-byte BE length prefix
MAX_FRAME_SIZE = 64 * 1024  # 64 KB safety cap


@dataclass
class RawFrame:
    offset: int           # byte offset in the stream where this frame started
    length: int           # payload length as declared in the length prefix
    protocol_type: int    # protocol ID (requests) or matched from request (responses)
    session_id: int       # RPC session identifier used for request/response pairing
    body: bytes           # sproto data area (after count + headers)
    direction: str        # "client_to_server" or "server_to_client"
    timestamp: float      # Unix timestamp of the first packet for this frame
    is_response: bool = field(default=False)  # True for server→client paired responses
    is_push: bool = field(default=False)      # True for server push frames (count==1)


class FrameDecoder:
    """
    Consumes a raw TCP byte stream and yields RawFrame objects.

    Each frame's 2-byte BE length prefix is stripped, then the payload is
    decompressed with unpack_sproto() and the sproto envelope is parsed to
    extract protocol_type, session_id, and body.
    """

    def __init__(self, stream_bytes: bytes, direction: str = "", timestamp: float = 0.0):
        self.stream_bytes = stream_bytes
        self.direction = direction
        self.timestamp = timestamp

    def iter_frames(self) -> Iterator[RawFrame]:
        data = self.stream_bytes
        pos = 0
        total = len(data)

        while pos + FRAME_LENGTH_SIZE <= total:
            frame_start = pos
            length = int.from_bytes(data[pos: pos + FRAME_LENGTH_SIZE], "big")
            pos += FRAME_LENGTH_SIZE

            if length == 0:
                continue
            if length > MAX_FRAME_SIZE:
                logger.debug("Frame too large (%d bytes) at offset %d — skipping", length, pos)
                pos = self._resync(data, frame_start + 1)
                continue
            if pos + length > total:
                break  # incomplete frame at end of stream

            packed = data[pos: pos + length]
            pos += length

            try:
                unpacked = unpack_sproto(packed)
            except ValueError as exc:
                logger.debug("unpack_sproto failed at offset %d: %s", frame_start, exc)
                continue

            if len(unpacked) < 2:
                continue

            count = int.from_bytes(unpacked[:2], "little")
            header_end = 2 + 2 * count
            if len(unpacked) < header_end:
                continue

            headers = [
                int.from_bytes(unpacked[2 + 2 * i: 4 + 2 * i], "little")
                for i in range(count)
            ]
            body = unpacked[header_end:]

            # Parse the RPC envelope
            is_response = False
            is_push = False
            protocol_type = 0
            session_id = 0

            if count >= 2:
                h0, h1 = headers[0], headers[1]
                if self.direction == "client_to_server" and not (h0 & 1):
                    # Client request: h0 encodes protocol, h1 encodes session
                    protocol_type = (h0 - 2) // 2
                    session_id = (h1 - 2) // 2
                elif self.direction == "server_to_client" and h0 == 1:
                    # Server response: h0==1 is a skip, h1 encodes session
                    session_id = (h1 - 2) // 2
                    is_response = True
                # else: non-standard frame, keep protocol_type=0
            elif count == 1 and self.direction == "server_to_client":
                # Push notification: single header, no session pairing
                is_push = True
                # headers[0] may encode protocol directly if even
                if not (headers[0] & 1):
                    protocol_type = (headers[0] - 2) // 2

            yield RawFrame(
                offset=frame_start,
                length=length,
                protocol_type=protocol_type,
                session_id=session_id,
                body=body,
                direction=self.direction,
                timestamp=self.timestamp,
                is_response=is_response,
                is_push=is_push,
            )

    def _resync(self, data: bytes, start: int) -> int:
        """Scan forward looking for a plausible frame boundary."""
        for i in range(start, len(data) - FRAME_LENGTH_SIZE):
            candidate = int.from_bytes(data[i: i + FRAME_LENGTH_SIZE], "big")
            if 4 <= candidate <= MAX_FRAME_SIZE:
                return i
        return len(data)


def decode_all_streams(streams: dict, game_port: int) -> list[RawFrame]:
    """
    Decode all RawFrames from a dict of TCPStreams, with request/response pairing.

    1. Collect frames from all game-traffic streams.
    2. Build a session_id → protocol_id map from client requests.
    3. Annotate server response frames with the matched protocol_id.
    """
    all_frames: list[RawFrame] = []

    for key, stream in streams.items():
        _, src_port, _, dst_port = key
        if src_port != game_port and dst_port != game_port:
            continue

        raw = stream.get_ordered_bytes()
        if not raw:
            continue

        timestamps = stream.get_timestamps()
        first_ts = timestamps[0] if timestamps else 0.0

        decoder = FrameDecoder(raw, direction=stream.direction, timestamp=first_ts)
        for frame in decoder.iter_frames():
            all_frames.append(frame)

    # Pair responses with requests via session_id
    session_to_protocol: dict[int, int] = {}
    for frame in all_frames:
        if not frame.is_response and not frame.is_push and frame.protocol_type > 0 and frame.session_id > 0:
            session_to_protocol[frame.session_id] = frame.protocol_type

    for frame in all_frames:
        if frame.is_response and frame.session_id in session_to_protocol:
            frame.protocol_type = session_to_protocol[frame.session_id]

    logger.info(
        "Decoded %d frames (%d sessions paired) from %d streams",
        len(all_frames),
        sum(1 for f in all_frames if f.is_response and f.protocol_type > 0),
        len(streams),
    )
    return all_frames
