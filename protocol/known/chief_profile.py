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
from protocol.sproto_decoder import fields, records

logger = logging.getLogger(__name__)

WIRE_PROTOCOL_ID = 1010


def _num(v):
    if isinstance(v, int):
        return v
    if isinstance(v, bytes) and 0 < len(v) <= 8:
        return int.from_bytes(v, "little")
    return None


def _power_breakdown(blob) -> dict | None:
    if not isinstance(blob, bytes):
        return None
    out: dict[str, int] = {}
    try:
        for rec in records(blob):
            slot = _num(rec.get(0))
            if slot is not None:
                out[str(slot)] = _num(rec.get(1)) or 0
    except Exception:
        return None
    return out or None


def decode_chiefs(frames: list[RawFrame]) -> list[dict]:
    """One dict per distinct player whose Chief Profile (1010) appears here."""
    fallback = time.time()
    out: dict[int, dict] = {}
    for frame in frames:
        if frame.protocol_type != WIRE_PROTOCOL_ID:
            continue
        if not (frame.is_response or frame.is_push):
            continue
        try:
            d = fields(frame.body)
        except Exception:
            continue
        seen_at = frame.timestamp or fallback

        pid = _num(d.get(9))
        if not pid:
            continue

        name = d.get(0)
        avatar = d.get(10)
        rec = {
            "player_id": pid,
            "name": name.decode("utf-8", "replace") if isinstance(name, bytes) else None,
            "power": _num(d.get(4)),
            "level": _num(d.get(14)),
            "state": _num(d.get(5)),
            "initial_state": _num(d.get(34)),
            "alliance_rid": _num(d.get(3)) or None,
            "world": _num(d.get(7)),
            "avatar": avatar.decode("utf-8", "replace")
            if isinstance(avatar, bytes) and b"/" in avatar else None,
            "power_breakdown": _power_breakdown(d.get(15)),
            "seen_at": seen_at,
        }
        merged = dict(out.get(pid, {}))
        for k, v in rec.items():
            if v is not None or k not in merged:
                merged[k] = v
        out[pid] = merged

    logger.info("Chief profiles: %d players", len(out))
    return list(out.values())
