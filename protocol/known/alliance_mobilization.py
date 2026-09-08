"""
Decoders for the Alliance Mobilization event Leaderboard:
  10159 — Alliance Ranking  (rank, alliance rid, alliance points)
  10160 — Personal Ranking  (rank, player rid, personal points, missions done/total)
  10161 — your own standing  (top-level tag 3 = personal rank, tag 4 = alliance rank)
  5139  — alliance name/tag lookup for the ranked alliances (scanned, not
          tag-parsed — same flat layout as protocol 1023)

Verified 2026-09-06 against the in-game Leaderboard: alliance #1 Msi 帝国
974,660 / #2 Revelation 956,979 / #3 TheRebelFamily 941,633 / HONOR #13
579,709; personal #1 Serenity 34,272 (55/55 missions), Cookiê #22 9,608
(22/22).

Latest-only snapshot in data/alliance_mobilization.json — each capture of the
Leaderboard replaces it (same model as canyon_clash.json).
"""
import logging
import re
import struct

from protocol.frame_decoder import RawFrame
from protocol.sproto_decoder import fields, number, records

logger = logging.getLogger(__name__)

ALLIANCE_PROTOCOL_ID = 10159
PERSONAL_PROTOCOL_ID = 10160
STANDING_PROTOCOL_ID = 10161
NAME_PROTOCOL_ID = 5139


def _u32(blob, offset=0):
    if not isinstance(blob, (bytes, bytearray)) or offset + 4 > len(blob):
        return None
    return struct.unpack_from("<I", blob, offset)[0]


def _alliance_names(frames: list[RawFrame]) -> dict[int, tuple[str, str]]:
    """{alliance_rid: (name, tag)} scanned out of 5139 responses, which use the
    same flat layout as protocol 1023. Each entry ends
    ...<rid u32> [<0 u32>] <name_len u32> <name> <3 u32> <tag(3)>; anchor on
    the 3-byte tag and walk back."""
    out: dict[int, tuple[str, str]] = {}
    for f in frames:
        if f.protocol_type != NAME_PROTOCOL_ID or not f.is_response:
            continue
        blob = fields(f.body).get(1)
        if not isinstance(blob, (bytes, bytearray)):
            continue
        for m in re.finditer(b"\x03\x00\x00\x00", blob):
            tp = m.start()  # start of the tag-length field
            tag_bytes = blob[tp + 4:tp + 7]
            if len(tag_bytes) != 3 or not all(0x20 <= c < 0x7f for c in tag_bytes):
                continue
            # the name ends right at tp; its u32 length sits just before it
            for name_len in range(2, 41):
                lp = tp - name_len - 4  # position of the name_len field
                if lp < 4 or _u32(blob, lp) != name_len:
                    continue
                try:
                    name = blob[lp + 4:tp].decode("utf-8")
                except UnicodeDecodeError:
                    break
                if not name.strip():
                    break
                # rid is 4 bytes before name_len, or 8 if a zero field separates them
                rid = _u32(blob, lp - 4)
                if rid == 0:
                    rid = _u32(blob, lp - 8)
                if rid and 1_000_000 <= rid <= 4_000_000_000:
                    out.setdefault(rid, (name, tag_bytes.decode("ascii")))
                break
    return out


def _rows(frame: RawFrame) -> list[dict]:
    blob = fields(frame.body).get(1)
    if not isinstance(blob, (bytes, bytearray)):
        return []
    rows = []
    for rank, rec in enumerate(records(blob), start=1):
        rid = rec.get(0)
        rid = _u32(rid) if isinstance(rid, (bytes, bytearray)) else rid
        payload = rec.get(1)
        rows.append({
            "rank": rank,
            "id": rid,
            "points": _u32(payload, 1) if isinstance(payload, (bytes, bytearray)) else None,
            "_payload": payload if isinstance(payload, (bytes, bytearray)) else b"",
        })
    return rows


def decode_alliance_mobilization(frames: list[RawFrame]) -> dict | None:
    alliance_ranking: list[dict] = []
    personal_ranking: list[dict] = []
    your_personal_rank = your_alliance_rank = None

    names = _alliance_names(frames)

    for f in frames:
        if not f.is_response:
            continue
        try:
            if f.protocol_type == ALLIANCE_PROTOCOL_ID:
                for r in _rows(f):
                    nm = names.get(r["id"], ("", ""))
                    alliance_ranking.append({
                        "rank": r["rank"],
                        "alliance_rid": r["id"],
                        "state": r["id"] // 1_000_000 if r["id"] else None,
                        "name": nm[0],
                        "tag": nm[1],
                        "points": r["points"],
                    })
            elif f.protocol_type == PERSONAL_PROTOCOL_ID:
                for r in _rows(f):
                    personal_ranking.append({
                        "rank": r["rank"],
                        "player_id": r["id"],
                        "points": r["points"],
                        "missions_done": _u32(r["_payload"], 5),
                        "missions_total": _u32(r["_payload"], 9),
                    })
            elif f.protocol_type == STANDING_PROTOCOL_ID:
                top = fields(f.body)
                your_personal_rank = number(top.get(3), default=None)
                your_alliance_rank = number(top.get(4), default=None)
        except Exception as exc:
            logger.debug("alliance_mobilization decode failed (%d): %s", f.protocol_type, exc)

    if not alliance_ranking and not personal_ranking:
        return None
    logger.info(
        "Alliance Mobilization: %d alliances, %d players ranked",
        len(alliance_ranking), len(personal_ranking),
    )
    return {
        "alliance_ranking": alliance_ranking,
        "personal_ranking": personal_ranking,
        "your_personal_rank": your_personal_rank,
        "your_alliance_rank": your_alliance_rank,
    }
