"""
Decoder for protocol 10920 — State Info (world-map state markers).

Fires once per state as you pan the zoomed-out World Map. Response:
  fields(body) = {0: result, 1: <info blob>}
  info blob (fields):
    [0] state name        (custom name; empty → game shows "State#N")
    [1] unidentified small int (3–100, often absent)
    [2] internal 7-digit id
    [3] President name     (utf-8 text; a 4/8-byte rid blob when the name
                            isn't in the client's cache → kept as president_rid)
    [4] state number
    [5] Leading Emblems    (times the state has been a Leading State — the
                            badge shown on its capital)
    [6] timestamp          (last title change?)
    [7] founding date      (unix seconds, midnight — states open in batches)

Verified against in-game: State#6 badge 21 == [5]; State#1639 badge 13 == [5];
State#4 "Crabtopia" / President "VanillaCrabzilla".

Merged into data/states.json (keyed by state number) so scans accumulate —
a capture only updates the states it actually saw.
"""
import logging
import time

from protocol.frame_decoder import RawFrame
from protocol.sproto_decoder import fields, number

logger = logging.getLogger(__name__)

WIRE_PROTOCOL_ID = 10920


def _president(raw) -> tuple[str | None, int | None]:
    """[3] is either a utf-8 name or a raw rid blob."""
    if not isinstance(raw, bytes) or not raw:
        return None, None
    try:
        return raw.decode("utf-8"), None
    except UnicodeDecodeError:
        return None, int.from_bytes(raw, "little")


def decode_states(frames: list[RawFrame]) -> list[dict]:
    """Return one dict per distinct state seen in this capture's 10920 responses."""
    fallback = time.time()
    out: dict[int, dict] = {}
    for frame in frames:
        if not (frame.protocol_type == WIRE_PROTOCOL_ID and frame.is_response):
            continue
        try:
            info = fields(fields(frame.body)[1])
        except Exception:
            continue

        state = number(info.get(4, 0))
        if not state:
            continue
        seen_at = frame.timestamp or fallback

        name_raw = info.get(0, b"")
        president, president_rid = _president(info.get(3, b""))
        out[state] = {
            "state": state,
            "name": name_raw.decode("utf-8", "replace") if isinstance(name_raw, bytes) else "",
            "president": president,
            "president_rid": president_rid,
            "leading_emblems": number(info.get(5, 0)),
            "internal_id": number(info.get(2, 0)) or None,
            "founded_at": number(info.get(7, 0)) or None,
            "seen_at": seen_at,
        }
    logger.info("State info: %d distinct states", len(out))
    return list(out.values())
