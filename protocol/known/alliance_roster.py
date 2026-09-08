"""
Decoder for protocol 5123 — Alliance Roster.

Gives the full member list of an alliance in one response: rid + R1-R5 rank
(alliance leadership tier — R5 highest, R1 lowest). This is the mechanism
behind "viewing an alliance's roster resolves member names": the client
gets this rid+rank list, then issues batch Member Profiles (1029) requests
for those specific rids to fetch full names/power/etc. — matches what we
observed directly (a roster view triggering dozens of 1029 responses).

Response body structure (after unpack_sproto + envelope strip):
  fields(body)[1] -> records blob
  Each record: tag 0 = rid, tag 1 = R1-R5 rank

Verified against a live capture: 87 real member records, each a clean
{rid, rank} pair (e.g. {rid: 61611513, rank: 2}).
"""
import logging
import struct
import time

from protocol.frame_decoder import RawFrame
from protocol.known.base import BaseDecoder, PlayerRecord
from protocol.sproto_decoder import fields, records, number

logger = logging.getLogger(__name__)

PROTOCOL_ID = 5123


def _request_alliance_rid(body: bytes) -> int | None:
    """The 5123 request's field 0 is the alliance rid (4-byte LE); field 1 is
    the state number."""
    raw = fields(body).get(0)
    if isinstance(raw, (bytes, bytearray)) and len(raw) == 4:
        return struct.unpack("<I", raw)[0]
    return number(raw, default=None) if raw is not None else None


def decode_rosters(frames: list[RawFrame]) -> list[dict]:
    """Per-alliance member lists, pairing each 5123 response with its request
    (which carries the alliance rid). One dict per alliance seen:
    {alliance_rid, members: [{rid, rank}], member_count, captured_at}."""
    rid_by_session: dict = {}
    for f in frames:
        if f.protocol_type == PROTOCOL_ID and not f.is_response:
            rid_by_session[f.session_id] = _request_alliance_rid(f.body)

    out = []
    for f in frames:
        if f.protocol_type != PROTOCOL_ID or not f.is_response:
            continue
        alliance_rid = rid_by_session.get(f.session_id)
        if not alliance_rid:
            continue
        payload = fields(f.body).get(1)
        if not isinstance(payload, (bytes, bytearray)):
            continue
        members = []
        for item in records(payload):
            try:
                rid = number(item[0])
                if rid > 0:
                    members.append({"rid": rid, "rank": number(item.get(1), default=0)})
            except (KeyError, TypeError):
                continue
        if members:
            out.append({
                "alliance_rid": alliance_rid,
                "members": members,
                "member_count": len(members),
                "captured_at": time.time(),
            })
    logger.info("Alliance rosters: %d alliances", len(out))
    return out


class AllianceRosterDecoder(BaseDecoder):
    PROTOCOL_ID = 5123

    def decode(self, frame: RawFrame) -> list[PlayerRecord]:
        response_fields = fields(frame.body)
        payload = response_fields.get(1)
        if not isinstance(payload, bytes):
            return []
        results = []
        for item in records(payload):
            try:
                rid = number(item[0])
                rank = number(item[1])
                if rid > 0:
                    results.append(PlayerRecord(player_id=rid, player_name="", value=rank))
            except (KeyError, TypeError):
                continue
        logger.debug("Protocol 5123: decoded %d alliance roster records", len(results))
        return results
