"""
Decoder for protocol 5404 — Alliance Power Rankings.

Response body structure (after unpack_sproto + envelope strip):
  fields(body)[1] → records blob
  Each record: tag 0 = rid (int), tag 1 = power (int), tag 2 = alliance rank (int)

Verified via zomradar: ranking_entry([{0: rid, 1: value, 2: rank}], rid)
"""
import logging

from protocol.frame_decoder import RawFrame
from protocol.known.base import BaseDecoder, PlayerRecord
from protocol.sproto_decoder import fields, records, number

logger = logging.getLogger(__name__)

PROTOCOL_ID_POWER = 5404
PROTOCOL_ID_KO = 5405


class _RankingDecoder(BaseDecoder):
    """Shared logic for ranking protocols (5404, 5405) — same record layout."""

    def decode(self, frame: RawFrame) -> list[PlayerRecord]:
        response_fields = fields(frame.body)
        payload = response_fields.get(1)
        if not isinstance(payload, bytes):
            return []
        results = []
        for item in records(payload):
            try:
                rid = number(item[0])
                value = number(item[1])
                if rid > 0 and value > 0:
                    results.append(PlayerRecord(player_id=rid, player_name="", value=value))
            except (KeyError, TypeError):
                continue
        logger.debug("Protocol %d: decoded %d ranking records", self.PROTOCOL_ID, len(results))
        return results


class PowerRankingDecoder(_RankingDecoder):
    PROTOCOL_ID = PROTOCOL_ID_POWER


class KORankingDecoder(_RankingDecoder):
    PROTOCOL_ID = PROTOCOL_ID_KO
