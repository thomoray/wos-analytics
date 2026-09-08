"""
Decoders for the SVS (State vs State) event:
  13052 — the match push (matchup + phase schedule), sent once when the match
          goes live
  13041 — Preparation-phase point ranking, paged. The request's tag 0 picks
          the board: 1 = Personal (top ~200, player rids), 6 = Alliance (all
          participating alliances, alliance rids); both cross-state. Each
          record {0: id, 1: 04 <points u32><ts><state u16>} — same blob shape
          as the Arena board. We tell them apart by the record id magnitude
          (alliance rids are > 1e9). Top-level tag 3 = your own rank on that
          board (0xffffffff = unranked).
  13040 — your standing: a {1: your rid, 2: your rank} row and a
          {1: your alliance rid, 2: alliance rank, 3: 04 <points><ts><state>}
          row (verified 2026-09-07: HONOR alliance prep total 82,624,839, #5).

decode_svs() returns whatever it finds; the pipeline merges it into the
existing data/svs.json so a prep-ranking capture doesn't wipe the matchup.

--- 13052 — SVS match push ---

Sent once when the SVS matchup goes live. Body (fields):
  [0][2] = 1-byte marker + seven u32 unix timestamps. From one match verified
           against the in-game screen (2026-09-06, "Preparation Phase starts
           in: 23:45:49" at a Sep-06 00:09 UTC capture):
             ts 1-3  daily markers before prep (matchmaking window)
             ts 4    Preparation Phase start  (Sep-07 00:00 UTC)
             ts 5    Battle start             (Sep-12 10:00 UTC)
             ts 6    Battle end               (Sep-12 22:00 UTC, +12h)
             ts 7    Settlement / close       (Sep-15 00:00 UTC)
           Labels are derived structurally (the 12h ts5->ts6 gap is the battle
           window), so they hold even if the count changes.
  [0][3] = nested: 04 <state A u32> <state B u32> — the two matched states

The State Info (10920) responses in the same capture resolve both states' names
and presidents; decode_states() is reused for that.

Latest-only snapshot in data/svs.json (same model as canyon_clash.json). Which
state is "yours" comes from your alliance rid in settings (rid // 1_000_000).
"""
import logging
import re
import struct

from protocol.frame_decoder import RawFrame
from protocol.known.state_info import decode_states
from protocol.sproto_decoder import fields, number, records
from storage import settings as app_settings

logger = logging.getLogger(__name__)

WIRE_PROTOCOL_ID = 13052
PREP_RANKING_ID = 13041
STANDING_ID = 13040
_NO_RANK = 0xFFFFFFFF


def _u32(b, o=0):
    return struct.unpack_from("<I", b, o)[0] if isinstance(b, (bytes, bytearray)) and o + 4 <= len(b) else None


def _match_and_schedule(body: bytes) -> tuple[tuple[int, int] | None, list[int]]:
    top = fields(body)
    outer = top.get(0)
    if not isinstance(outer, (bytes, bytearray)):
        return None, []
    inner = fields(outer)

    schedule: list[int] = []
    sched_blob = inner.get(2)
    if isinstance(sched_blob, (bytes, bytearray)) and len(sched_blob) >= 29:
        body_ts = sched_blob[1:]  # drop the leading size marker
        schedule = [struct.unpack_from("<I", body_ts, i)[0]
                    for i in range(0, len(body_ts) - 3, 4)]

    match = None
    for m in re.finditer(b"\x04", outer):
        p = m.start()
        if p + 9 > len(outer):
            continue
        a = struct.unpack_from("<I", outer, p + 1)[0]
        b = struct.unpack_from("<I", outer, p + 5)[0]
        if 1 <= a <= 9999 and 1 <= b <= 9999 and a != b:
            match = (a, b)
            break
    return match, schedule


_ALLIANCE_RID_MIN = 1_000_000_000


def _prep_rows(frames: list[RawFrame]) -> tuple[list[dict], list[dict], int | None]:
    """(personal_rows, alliance_rows, your_rank) from the 13041 responses."""
    personal: dict[int, dict] = {}
    alliance: dict[int, dict] = {}
    your_rank = None
    for f in frames:
        if f.protocol_type != PREP_RANKING_ID or not f.is_response:
            continue
        top = fields(f.body)
        rank_field = _u32(top.get(3))
        if rank_field is not None and rank_field != _NO_RANK:
            your_rank = rank_field
        blob = top.get(1)
        if not isinstance(blob, (bytes, bytearray)):
            continue
        for rec in records(blob):
            rid = number(rec.get(0), default=0)
            b = rec.get(1)
            if not rid or not isinstance(b, (bytes, bytearray)) or len(b) < 11:
                continue
            row = {"id": rid, "points": _u32(b, 1), "state": struct.unpack_from("<H", b, 9)[0]}
            (alliance if rid >= _ALLIANCE_RID_MIN else personal)[rid] = row
    return list(personal.values()), list(alliance.values()), your_rank


def _decode_prep(frames: list[RawFrame]) -> dict:
    """Preparation point rankings (13041 personal + alliance) + your standing (13040)."""
    personal_rows, alliance_rows, your_prep_rank = _prep_rows(frames)
    by_rid = {r["id"]: {"player_id": r["id"], "points": r["points"], "state": r["state"]}
              for r in personal_rows}

    your_alliance_prep = None
    for f in frames:
        if f.protocol_type != STANDING_ID or not f.is_response:
            continue
        blob = fields(f.body).get(1)
        if not isinstance(blob, (bytes, bytearray)):
            continue
        for rec in records(blob):
            payload = rec.get(3)
            rank = number(rec.get(2), default=None)
            if isinstance(payload, (bytes, bytearray)) and len(payload) >= 5:
                your_alliance_prep = {"points": _u32(payload, 1),
                                      "rank": rank if rank != _NO_RANK else None}
            elif rank not in (None, _NO_RANK) and your_prep_rank is None:
                your_prep_rank = rank

    if not by_rid and not alliance_rows and your_alliance_prep is None:
        return {}
    out: dict = {}
    if by_rid:
        ranking = sorted(by_rid.values(), key=lambda r: -(r["points"] or 0))
        for i, r in enumerate(ranking, start=1):
            r["rank"] = i
        out["prep_ranking"] = ranking
    if alliance_rows:
        arank = sorted(alliance_rows, key=lambda r: -(r["points"] or 0))
        for i, r in enumerate(arank, start=1):
            r["rank"] = i
        out["prep_alliance_ranking"] = [
            {"alliance_rid": r["id"], "state": r["state"], "points": r["points"], "rank": r["rank"]}
            for r in arank
        ]
    if your_alliance_prep:
        out["your_alliance_prep"] = your_alliance_prep
    if your_prep_rank is not None:
        out["your_prep_rank"] = your_prep_rank
    logger.info("SVS prep: %d players, %d alliances ranked",
                len(out.get("prep_ranking", [])), len(out.get("prep_alliance_ranking", [])))
    return out


def decode_svs(frames: list[RawFrame]) -> dict | None:
    match = None
    schedule: list[int] = []
    for f in frames:
        if f.protocol_type == WIRE_PROTOCOL_ID and f.is_push:
            try:
                match, schedule = _match_and_schedule(f.body)
            except Exception as exc:
                logger.debug("svs decode failed: %s", exc)

    out: dict = {}
    if match:
        rid = app_settings.get("alliance_rid") or 0
        my_state = int(rid) // 1_000_000 if rid else 0
        a, b = match
        if my_state in match:
            your_state, opponent_state = my_state, (b if a == my_state else a)
        else:
            # 13052 lists the opponent first; fall back to that when we can't tell.
            your_state, opponent_state = b, a
        states = {s["state"]: s for s in decode_states(frames)}
        logger.info("SVS match: %s vs %s", your_state, opponent_state)
        out.update({
            "your_state": your_state,
            "opponent_state": opponent_state,
            "states": {str(k): v for k, v in states.items() if k in match},
            "schedule": schedule,
            "phases": _label_phases(schedule),
        })

    out.update(_decode_prep(frames))
    return out or None


def _label_phases(schedule: list[int]) -> dict:
    """Name the schedule timestamps structurally: the two entries ~12h apart in
    the back half are the battle window; the one before them is prep start; the
    last is the close."""
    if len(schedule) < 3:
        return {}
    battle_start = battle_end = None
    for i in range(len(schedule) - 1):
        gap_h = (schedule[i + 1] - schedule[i]) / 3600
        if 6 <= gap_h <= 24 and i >= len(schedule) - 3:
            battle_start, battle_end = schedule[i], schedule[i + 1]
            prep_start = schedule[i - 1] if i >= 1 else None
            break
    else:
        return {}
    return {
        "prep_start": prep_start,
        "battle_start": battle_start,
        "battle_end": battle_end,
        "close": schedule[-1] if schedule[-1] > battle_end else None,
    }
