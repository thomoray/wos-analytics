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

from protocol.frame_decoder import RawFrame
from protocol.known.base import BaseDecoder, PlayerRecord
from protocol.sproto_decoder import fields, records, number

logger = logging.getLogger(__name__)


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
