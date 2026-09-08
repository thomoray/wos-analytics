"""
Decoder for protocol 8457 — a player's Arena Defensive Lineup.

Request: field 0 = the player's rid.
Response: fields(body)[1] = records(): one block per lineup slot (5):
    tag 0 = slot number (1-5)
    tag 1 = hero id (4-byte)
    tag 2 = hero level — BUT reads 1 for a hero freshly added to the defense
            (not yet synced); its real level is then in tag 4. Established
            heroes carry the level in tag 2 and omit tag 4. So level =
            tag 4 or tag 2.
    tag 3 = star / awakening tier (19 for the test account's 3-4 gold-star
            heroes, 30 for whale S9/S10 heroes — exact scale not mapped)
    tag 4 = real level, only present while tag 2 is stale (see above)
    tag 5 = skills = records(): {0: skill id, 1: skill level}
            skill id == hero_id * 10 + slot (1-3)
    tag 6 = gear blob = fields(): {0: <expert flag>, 1: <pieces>}
            pieces = records(), one per gear slot (4 — the weapon is tracked
            separately):
              tag 1 = gear id (10 <slot> <set> 501 — the middle digit is the
                      gear set/tier: heroes share a set across all 4 pieces)
              tag 2 = gear score
              tag 3 = enchant id (the +100 / -79 attribute rolls — not mapped)
              tag 4 = gear level (matches the in-game "Lv 15" / "Lv 20")
              tag 5 = gear slot (1-4)

Verified 2026-09-06: Mr Merkler (rid 66471399) → heroes 50038 / 50041 / 50036
/ 50039 / 50040, all Lv 80 with 4x Lv 15-20 gear; Ameen (50857231) → 50041 /
50038 / 50033 / 50042 / 50043. Hero ids have no names on the wire, but every
skill icon in research/heroes.json is named hero_skill_icon_<hero_id*10+n>.png,
so the id → name map is derived from there (verified: all 17 capture-confirmed
ids matched with zero mismatches); data/hero_names.json holds user overrides for
anything missing (editable on the /lineups page).

Accumulates into data/hero_lineups.json, keyed by player id.
"""
import functools
import logging
import pathlib
import re
import struct
import time

import config
from protocol.frame_decoder import RawFrame
from protocol.sproto_decoder import fields, number, records
from storage.io import read_json, write_json_atomic

logger = logging.getLogger(__name__)

WIRE_PROTOCOL_ID = 8457
HERO_NAMES_FILE = pathlib.Path(config.DATA_DIR) / "hero_names.json"


def _u32(b):
    return struct.unpack("<I", b)[0] if isinstance(b, (bytes, bytearray)) and len(b) == 4 else b


def _request_rid(body: bytes) -> int | None:
    return _u32(fields(body).get(0))


def _gear(blob) -> list[dict]:
    """The 4 armour pieces from a hero record's gear blob."""
    if not isinstance(blob, (bytes, bytearray)):
        return []
    pieces_blob = fields(blob).get(1)
    if not isinstance(pieces_blob, (bytes, bytearray)):
        return []
    out = []
    for p in records(pieces_blob):
        gear_id = _u32(p.get(1))
        if not gear_id:
            continue
        digits = str(gear_id)
        out.append({
            "slot": number(p.get(5), default=None),
            "gear_id": gear_id,
            # gear id is 10<slot><set>501 — the set digit is shared across a
            # hero's 4 pieces (their gear set / tier).
            "gear_set": int(digits[3]) if len(digits) == 7 else None,
            "level": number(p.get(4), default=None),
            "score": number(p.get(2), default=None),
            "enchant_id": _u32(p.get(3)),
        })
    out.sort(key=lambda g: g["slot"] or 0)
    return out


def decode_lineups(frames: list[RawFrame]) -> list[dict]:
    rid_by_session = {
        f.session_id: _request_rid(f.body)
        for f in frames
        if f.protocol_type == WIRE_PROTOCOL_ID and not f.is_response
    }

    out = []
    for f in frames:
        if f.protocol_type != WIRE_PROTOCOL_ID or not f.is_response:
            continue
        rid = rid_by_session.get(f.session_id)
        if not rid:
            continue
        payload = fields(f.body).get(1)
        if not isinstance(payload, (bytes, bytearray)):
            continue
        heroes = []
        for rec in records(payload):
            hid = _u32(rec.get(1))
            if not hid:
                continue
            skills = []
            if isinstance(rec.get(5), (bytes, bytearray)):
                for s in records(rec[5]):
                    skills.append({"skill_id": _u32(s.get(0)),
                                   "level": number(s.get(1), default=None)})
            heroes.append({
                "slot": number(rec.get(0), default=0),
                "hero_id": hid,
                "level": number(rec.get(4), default=None) or number(rec.get(2), default=None),
                "star_tier": number(rec.get(3), default=None),
                "skills": skills,
                "gear": _gear(rec.get(6)),
            })
        if heroes:
            out.append({"player_id": rid, "heroes": heroes, "captured_at": time.time()})
    logger.info("Defensive lineups: %d players", len(out))
    return out


# ------------------------------------------------------------------
# Hero id -> name. Base map is derived from research/heroes.json (each
# skill icon is hero_skill_icon_<hero_id * 10 + n>.png, so hero_id is the
# icon number without its last digit); data/hero_names.json holds user
# overrides / additions for anything the research file is missing or wrong.
# ------------------------------------------------------------------

_RESEARCH_FILE = pathlib.Path(config.DATA_DIR).parent / "research" / "heroes.json"
_ICON_RE = re.compile(r"hero_skill_icon_(\d+)\.png")


@functools.lru_cache(maxsize=4)
def _research_names(_mtime: float) -> dict[int, str]:
    names: dict[int, str] = {}
    for hero in read_json(_RESEARCH_FILE, []):
        ids = {int(m.group(1)) // 10
               for sk in hero.get("skills", [])
               for m in [_ICON_RE.search(sk.get("icon", ""))] if m}
        if len(ids) == 1 and hero.get("name"):
            names[ids.pop()] = hero["name"]
    return names


def load_hero_names() -> dict[int, str]:
    # cache-bust on the research file's mtime so edits are picked up live
    mtime = _RESEARCH_FILE.stat().st_mtime if _RESEARCH_FILE.exists() else 0.0
    raw = read_json(HERO_NAMES_FILE, {})
    return {**_research_names(mtime), **{int(k): str(v) for k, v in raw.items()}}


def set_hero_name(hero_id: int, name: str) -> None:
    data = read_json(HERO_NAMES_FILE, {})
    if name:
        data[str(hero_id)] = name
    else:
        data.pop(str(hero_id), None)
    write_json_atomic(HERO_NAMES_FILE, dict(sorted(data.items(), key=lambda kv: int(kv[0]))))
