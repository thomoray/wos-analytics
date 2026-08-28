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

headers[1] can itself be blob-encoded (header value 0) instead of an inline
int, on connections where the session tag doesn't fit as a small int. When
that happens session_id can't be read arithmetically, so it's set to -1 —
but its [4-byte length][data] still occupies the front of the data area and
must be skipped to find the true RPC body (see _envelope_body_offset).

decode_all_streams() performs the request/response pairing so that every
server-response RawFrame has protocol_type set to the matching protocol ID.
Frames whose session_id is -1 can't be paired by id, so a fallback pairs
them by strict per-connection request/response order instead.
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


def _envelope_body_offset(unpacked: bytes, header_end: int, headers: list[int]) -> int:
    """
    Return the true start of the RPC body, correctly skipping any blob-typed
    envelope header (value 0) rather than assuming header_end is the boundary.

    Only headers[0] (protocol) and headers[1] (session) are envelope fields
    here; headers[0] is always an inline int in practice (protocol IDs are
    small), but headers[1] can be blob-encoded, in which case its
    [4-byte length][data] occupies the front of the data area.
    """
    offset = header_end
    for h in headers:
        if h & 1:
            continue  # odd = skip marker, consumes no data
        if h == 0:
            size = int.from_bytes(unpacked[offset: offset + 4], "little")
            offset += 4 + size
        # nonzero even = inline int, consumes no data
    return offset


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
            body = unpacked[_envelope_body_offset(unpacked, header_end, headers):]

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
                    session_id = (h1 - 2) // 2 if h1 else -1
                elif self.direction == "server_to_client" and h0 == 1:
                    # Server response: h0==1 is a skip, h1 encodes session
                    session_id = (h1 - 2) // 2 if h1 else -1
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
    4. Fall back to per-connection request/response order for frames whose
       session_id couldn't be read (blob-encoded session tag — see
       _envelope_body_offset).
    """
    all_frames: list[RawFrame] = []
    frames_by_stream: dict = {}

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
        stream_frames = list(decoder.iter_frames())
        all_frames.extend(stream_frames)
        frames_by_stream[key] = stream_frames

    # Pair responses with requests via session_id
    session_to_protocol: dict[int, int] = {}
    for frame in all_frames:
        if not frame.is_response and not frame.is_push and frame.protocol_type > 0 and frame.session_id > 0:
            session_to_protocol[frame.session_id] = frame.protocol_type

    for frame in all_frames:
        if frame.is_response and frame.session_id > 0 and frame.session_id in session_to_protocol:
            frame.protocol_type = session_to_protocol[frame.session_id]

    # Fallback: pair frames with an unusable session_id (-1) by strict
    # request/response order within each TCP connection instead.
    connections: dict[frozenset, dict[str, list[RawFrame]]] = {}
    for key, stream_frames in frames_by_stream.items():
        src_ip, src_port, dst_ip, dst_port = key
        conn_key = frozenset({(src_ip, src_port), (dst_ip, dst_port)})
        bucket = connections.setdefault(conn_key, {"client_to_server": [], "server_to_client": []})
        direction = stream_frames[0].direction if stream_frames else None
        if direction in bucket:
            bucket[direction].extend(stream_frames)

    order_paired = 0
    for bucket in connections.values():
        unresolved_requests = [
            f for f in bucket["client_to_server"]
            if not f.is_push and f.protocol_type > 0 and f.session_id == -1
        ]
        unresolved_responses = [
            f for f in bucket["server_to_client"]
            if f.is_response and f.protocol_type == 0 and f.session_id == -1
        ]
        for req, resp in zip(unresolved_requests, unresolved_responses):
            resp.protocol_type = req.protocol_type
            order_paired += 1

    logger.info(
        "Decoded %d frames (%d sessions paired, %d order-paired) from %d streams",
        len(all_frames),
        sum(1 for f in all_frames if f.is_response and f.protocol_type > 0) - order_paired,
        order_paired,
        len(streams),
    )
    return all_frames
