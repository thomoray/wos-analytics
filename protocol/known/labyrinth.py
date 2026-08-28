"""
Decoder for protocol 20479 — Labyrinth Rankings.

Response body structure follows the same pattern as other ranking protocols:
  fields(body)[1] → records blob
  Each record: tag 0 = rid (int), tag 1 = score (int)

Field positions are inferred from the ranking protocol family pattern;
cross-validation with a live Labyrinth capture is recommended to confirm.
"""
import logging

from protocol.frame_decoder import RawFrame
from protocol.known.base import BaseDecoder, PlayerRecord
from protocol.sproto_decoder import fields, records, number

logger = logging.getLogger(__name__)


class LabyrinthDecoder(BaseDecoder):
    PROTOCOL_ID = 20479

    def decode(self, frame: RawFrame) -> list[PlayerRecord]:
        response_fields = fields(frame.body)
        payload = response_fields.get(1)
        if not isinstance(payload, bytes):
            return []
        results = []
        for item in records(payload):
            try:
                rid = number(item[0])
                score = number(item[1])
                if rid > 0 and score > 0:
                    results.append(PlayerRecord(player_id=rid, player_name="", value=score))
            except (KeyError, TypeError):
                continue
        logger.debug("Protocol 20479: decoded %d labyrinth records", len(results))
        return results
