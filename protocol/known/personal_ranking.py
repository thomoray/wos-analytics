"""
Decoder for protocol 12804 — Cross-State Personal Ranking.

Leaderboard spanning multiple states. (12803, the same wire-format sibling
used for the State Personal Ranking / stage-tab screens, is stage-aware —
see protocol/known/koi_stage_ranking.py instead. It used to live here as
StatePersonalRankingDecoder, but that decoder globally deduped by rid
across every stage tab in a capture, silently blending unrelated stages
into one meaningless score whenever more than one tab was viewed.)

Response body structure (after unpack_sproto + envelope strip):
  fields(body)[1] → records blob
  Each record: tag 0 = rid (4-byte LE blob), tag 1 = detail blob:
    byte 0     = value width in bytes (usually 4; wider for very large values
                 — see protocol.known.category_ranking for a confirmed case)
    bytes 1..N = score, N-byte LE (N = the width byte)
    remaining  = last_updated (LE u32 timestamp), then state_id

Verified against a live King of Icefield capture — decoded rid/score/state
for the top 6 entries matched the in-game display exactly (rank 1 "MDM",
rid 67124893, score 90,574,259, state 1755).
"""
import logging

from protocol.frame_decoder import RawFrame
from protocol.known.base import BaseDecoder, PlayerRecord
from protocol.sproto_decoder import fields, records, number

logger = logging.getLogger(__name__)


class CrossStatePersonalRankingDecoder(BaseDecoder):
    PROTOCOL_ID = 12804

    def decode(self, frame: RawFrame) -> list[PlayerRecord]:
        response_fields = fields(frame.body)
        payload = response_fields.get(1)
        if not isinstance(payload, bytes):
            return []
        results = []
        for item in records(payload):
            try:
                rid = number(item[0])
                detail = item[1]
                if not isinstance(detail, bytes) or len(detail) < 1:
                    continue
                width = detail[0]
                if width < 1 or len(detail) < 1 + width:
                    continue
                score = int.from_bytes(detail[1:1 + width], "little")
                if rid > 0 and score > 0:
                    results.append(PlayerRecord(player_id=rid, player_name="", value=score))
            except (KeyError, TypeError):
                continue
        logger.debug("Protocol %d: decoded %d personal ranking records", self.PROTOCOL_ID, len(results))
        return results
