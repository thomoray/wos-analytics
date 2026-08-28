"""
Decoder for protocol 5138 — Alliance Detail.

Fires when a single alliance's detail page is viewed (e.g. tapping into an
alliance from a ranking list) — not a ranked list like 320201/320202, just
one alliance's full profile per response.

Response body structure (after unpack_sproto + envelope strip):
  fields(body)[1] -> a single nested fields() block (not a records() list):
    tag 0  = alliance rid (4-byte LE blob) — same ID space as the
             320201/320202 Alliance Power/Kills rankings
    tag 1  = name (bytes -> UTF-8)
    tag 2  = tag  (bytes -> UTF-8, e.g. "FOR")
    tag 16 = power (8-byte LE blob)

Verified against a live capture: HONOR's rid (1755000046), name "HONOR",
tag "FOR", and power all matched the in-game Alliance Detail view exactly.
The 320201/320202 ranking responses never carry a name at all (confirmed —
each record there is just {rid, score}), so this is the only wire source
for alliance names, the same way Member Profiles (1029) is the only source
for player names.
"""
import logging

from protocol.frame_decoder import RawFrame
from protocol.known.base import BaseDecoder, PlayerRecord
from protocol.sproto_decoder import fields, number, text

logger = logging.getLogger(__name__)

_REQUIRED_TAGS = (0, 1)


class AllianceDetailDecoder(BaseDecoder):
    PROTOCOL_ID = 5138

    def decode(self, frame: RawFrame) -> list[PlayerRecord]:
        top = fields(frame.body)
        payload = top.get(1)
        if not isinstance(payload, bytes):
            return []
        try:
            detail = fields(payload)
        except Exception:
            return []
        if not all(tag in detail for tag in _REQUIRED_TAGS):
            return []
        try:
            alliance_id = number(detail[0])
            name = text(detail[1])
            power = number(detail[16]) if 16 in detail else 0
        except (KeyError, TypeError, ValueError):
            return []
        if alliance_id <= 0 or not name:
            return []
        return [PlayerRecord(player_id=alliance_id, player_name=name, value=power)]
