"""
Decoder for protocol 1023 — single-player profile lookup (name resolution).

The client fires one of these per unfamiliar rid it needs to display — e.g.
every player on the Canyon Clash Personal Merit Ranking who isn't in your own
alliance. Unlike 1029 (Member Profiles), the 1023 response body is NOT the
tag-keyed records blob our sproto walker understands — it's a flatter
length-prefixed layout that desyncs the generic decoder partway through. But
the one field we need, the display name, sits near the front in a stable shape:

    <u32 name_len> <name utf-8> 04 00 00 00 <u32 rid>

i.e. the name is immediately followed by a 4-byte-length marker and the rid it
belongs to. We pair each response with its request (which carries the 1-3 rids
being looked up) and pull out just those <name, rid> pairs, ignoring the
alliance-name / language-code / gear tokens further in that share the shape.

Feeds PlayerCache only (name + id), so any id-only ranking — the merit ranking
especially — can show names for players outside your alliance.
"""
import logging
import re
import struct

from protocol.frame_decoder import RawFrame
from protocol.known.base import PlayerRecord
from protocol.sproto_decoder import fields

logger = logging.getLogger(__name__)

WIRE_PROTOCOL_ID = 1023

_MARK = b"\x04\x00\x00\x00"  # the 4-byte-length marker that follows a name
_RID_MIN, _RID_MAX = 1_000_000, 3_000_000_000


def _request_rids(body: bytes) -> set[int]:
    """The rids a 1023 request asks about — field 0 is a 0x04 marker then one
    to three packed 4-byte little-endian rids."""
    raw = fields(body).get(0, b"")
    if not isinstance(raw, (bytes, bytearray)):
        return set()
    return {struct.unpack_from("<I", raw, i)[0] for i in range(1, len(raw) - 3, 4)}


def _names_in_response(blob: bytes, wanted: set[int]) -> dict[int, str]:
    out: dict[int, str] = {}
    for m in re.finditer(re.escape(_MARK), blob):
        p = m.start()
        if p < 8 or p + 8 > len(blob):
            continue
        rid = struct.unpack_from("<I", blob, p + 4)[0]
        if rid not in wanted or rid in out:
            continue
        # walk back for the <u32 len><name> that ends exactly at p
        for lpos in range(p - 6, max(-1, p - 52), -1):
            if lpos < 0:
                break
            length = struct.unpack_from("<I", blob, lpos)[0]
            if 2 <= length <= 48 and lpos + 4 + length == p:
                try:
                    name = blob[lpos + 4:p].decode("utf-8")
                except UnicodeDecodeError:
                    break
                if name and all(ord(c) >= 0x20 for c in name):
                    out[rid] = name
                break
    return out


def decode_profile_names(frames: list[RawFrame]) -> list[PlayerRecord]:
    """One PlayerRecord (id + name, no value) per player looked up via 1023."""
    wanted_by_session: dict = {}
    for f in frames:
        if f.protocol_type == WIRE_PROTOCOL_ID and not f.is_response:
            wanted_by_session[f.session_id] = _request_rids(f.body)

    names: dict[int, str] = {}
    for f in frames:
        if f.protocol_type != WIRE_PROTOCOL_ID or not f.is_response:
            continue
        wanted = wanted_by_session.get(f.session_id)
        if not wanted:
            continue
        try:
            blob = fields(f.body).get(1)
        except Exception:
            continue
        if isinstance(blob, (bytes, bytearray)):
            names.update(_names_in_response(blob, wanted))

    logger.info("Profile lookup (1023): %d names", len(names))
    return [PlayerRecord(player_id=rid, player_name=name, value=0)
            for rid, name in names.items()]
