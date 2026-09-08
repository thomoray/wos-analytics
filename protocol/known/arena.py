"""
Decoder for protocol 8451 — Arena of Glory ranking.

Cross-state PvP leaderboard (states share an arena bracket). Response:
  fields(body) = {0: <records blob>, 2: your own rank, ...}
  each record: {0: player rid, 1: <blob>}
    blob = 04 <arena_points u32> <timestamp u32> <hero power u32> <state u16> 00 00

Verified 2026-09-06 against the in-game board: #1 1,477 pts / 110.77M / state
1813; #5 Mr Merkler 1,415 / 102.76M / state 1815 — all exact.

Latest-only snapshot in data/arena.json. Names resolve from PlayerCache (the
board triggers a 1023 profile lookup per player). The per-player Defensive
Lineup (protocol 8457) is a separate, deeper structure and isn't decoded here.
"""
import logging
import struct

from protocol.frame_decoder import RawFrame
from protocol.sproto_decoder import fields, number, records

logger = logging.getLogger(__name__)

WIRE_PROTOCOL_ID = 8451


def decode_arena(frames: list[RawFrame]) -> dict | None:
    for f in frames:
        if f.protocol_type != WIRE_PROTOCOL_ID or not f.is_response:
            continue
        top = fields(f.body)
        blob = top.get(0)
        if not isinstance(blob, (bytes, bytearray)):
            continue
        rows = []
        for rank, rec in enumerate(records(blob), start=1):
            pid = rec.get(0)
            pid = struct.unpack("<I", pid)[0] if isinstance(pid, (bytes, bytearray)) else pid
            b = rec.get(1)
            if not isinstance(b, (bytes, bytearray)) or len(b) < 15:
                continue
            rows.append({
                "rank": rank,
                "player_id": pid,
                "arena_points": struct.unpack_from("<I", b, 1)[0],
                "power": struct.unpack_from("<I", b, 9)[0],
                "state": struct.unpack_from("<H", b, 13)[0],
            })
        if not rows:
            continue
        logger.info("Arena of Glory: %d ranked", len(rows))
        return {"ranking": rows, "your_rank": number(top.get(2), default=None)}
    return None
