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
from protocol.known.base import decode_by_id
from protocol.known.name_blob import name_or_rid, text_or_empty
from protocol.sproto_decoder import fields, number

logger = logging.getLogger(__name__)

WIRE_PROTOCOL_ID = 10920


def _decode(frame: RawFrame):
    info = fields(fields(frame.body)[1])
    state = number(info.get(4), default=0)
    if not state:
        return None
    name, rid = name_or_rid(info.get(3))
    return state, {
        "state": state,
        "name": text_or_empty(info.get(0)),
        "president": name,
        "president_rid": rid,
        "leading_emblems": number(info.get(5), default=0),
        "internal_id": number(info.get(2), default=0) or None,
        "founded_at": number(info.get(7), default=0) or None,
        "seen_at": frame.timestamp or time.time(),
    }


def decode_states(frames: list[RawFrame]) -> list[dict]:
    """One dict per distinct state seen in this capture's 10920 responses."""
    out = decode_by_id(frames, WIRE_PROTOCOL_ID, _decode)
    logger.info("State info: %d distinct states", len(out))
    return out
