"""
Decoder for protocol 1029 — Member Profiles (your alliance's roster).

(Protocol 1023, the single-player lookup for players outside your alliance, has
a different, flatter body layout — see protocol.known.profile_lookup.)

Response body structure (after unpack_sproto + envelope strip):
  fields(body)[1] → records blob
  Each record (confirmed schema, cross-validated with in-game screenshots):
    tag 0  = name         (bytes → UTF-8)
    tag 2  = rid          (int — join key for power rankings)
    tag 3  = last_active  (int, optional)
    tag 4  = power        (int)
    tag 5  = alliance     (bytes → nested fields: [0]=id, [1]=tag, [2]=name)
    tag 7  = vip          (int, optional)
    tag 8  = language     (bytes, optional)
    tag 9  = state        (int)
    tag 10 = player_id    (int — in-game display ID, different from rid)
    tag 11 = level        (int, optional)
    tag 12 = avatar_path  (bytes, optional)

Required tags: 0, 2, 4, 5, 9, 10. Records missing any of these are skipped.
"""
import logging

from protocol.frame_decoder import RawFrame
from protocol.known.base import BaseDecoder, PlayerRecord
from protocol.sproto_decoder import fields as sproto_fields, records, number, text

logger = logging.getLogger(__name__)

_REQUIRED_TAGS = (0, 2, 4, 5, 9, 10)


def _decode_profile(item: dict) -> dict | None:
    if not all(tag in item for tag in _REQUIRED_TAGS):
        return None
    try:
        alliance_fields = sproto_fields(item[5])
        return {
            "rid": number(item[2]),
            "player_id": number(item[10]),
            "name": text(item[0]),
            "state": number(item[9]),
            "power": number(item[4]),
            "alliance_id": number(alliance_fields[0]),
            "alliance_tag": text(alliance_fields[1]),
            "alliance_name": text(alliance_fields[2]),
            **({"last_active_at": number(item[3])} if 3 in item else {}),
            **({"vip": number(item[7])} if 7 in item else {}),
            **({"level": number(item[11])} if 11 in item else {}),
        }
    except (KeyError, TypeError, ValueError):
        return None


class ProfileDecoder(BaseDecoder):
    PROTOCOL_ID = 1029

    def decode(self, frame: RawFrame) -> list[PlayerRecord]:
        response_fields = sproto_fields(frame.body)
        payload = response_fields.get(1)
        if not isinstance(payload, bytes):
            return []
        results = []
        for item in records(payload):
            profile = _decode_profile(item)
            if profile is None:
                continue
            results.append(PlayerRecord(
                player_id=profile["rid"],     # rid is the join key (used in rankings)
                player_name=profile["name"],
                value=profile["power"],
            ))
        logger.debug("Protocol 1029: decoded %d profile records", len(results))
        return results
