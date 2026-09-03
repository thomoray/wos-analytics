"""
Decoder for protocol 1010 — Chief Profile.

Pushed when you (or a player you view) open a Chief Profile. Fields on the
response/push:
  [0]  name (utf-8)
  [3]  alliance rid
  [4]  power (total — equals the sum of [15])
  [5]  current state number
  [7]  world / region id (1001)
  [8]  account created timestamp
  [9]  player id
  [10] avatar image path (own profile only)
  [14] chief level
  [15] power breakdown — records() of {slot, value}; sums to [4]
  [34] initial / home state number

Verified: id 382578779 "Panda", level 30, state 1755, initial state 1771,
power 20,354,333 == sum of the [15] breakdown, avatar path matches in-game.

Merged into data/chiefs.json, keyed by player id — accumulates across captures.
(Protocol 1011 is the matching "my power changed" push — power + breakdown only,
no identity — and is intentionally not decoded here.)
"""
import logging
import time

from protocol.frame_decoder import RawFrame
from protocol.known.base import decode_by_id
from protocol.sproto_decoder import fields, number, records

logger = logging.getLogger(__name__)

WIRE_PROTOCOL_ID = 1010


def _power_breakdown(blob) -> dict | None:
    if not isinstance(blob, (bytes, bytearray)):
        return None
    try:
        out = {str(number(r.get(0))): number(r.get(1), default=0)
               for r in records(blob) if number(r.get(0), default=None) is not None}
    except Exception:
        return None
    return out or None


def _decode(frame: RawFrame):
    d = fields(frame.body)
    pid = number(d.get(9), default=0)
    if not pid:
        return None
    avatar = d.get(10)
    name = d.get(0)
    return pid, {
        "player_id": pid,
        "name": name.decode("utf-8", "replace") if isinstance(name, bytes) else None,
        "power": number(d.get(4), default=None),
        "level": number(d.get(14), default=None),
        "state": number(d.get(5), default=None),
        "initial_state": number(d.get(34), default=None),
        "alliance_rid": number(d.get(3), default=None),
        "world": number(d.get(7), default=None),
        "avatar": avatar.decode("utf-8", "replace")
        if isinstance(avatar, bytes) and b"/" in avatar else None,
        "power_breakdown": _power_breakdown(d.get(15)),
        "seen_at": frame.timestamp or time.time(),
    }


def decode_chiefs(frames: list[RawFrame]) -> list[dict]:
    """One dict per distinct player whose Chief Profile (1010) appears here."""
    out = decode_by_id(frames, WIRE_PROTOCOL_ID, _decode, pushes=True)
    logger.info("Chief profiles: %d players", len(out))
    return out
