"""
Decoders for protocol 3202 — a single generic "Personal Ranking" RPC reused
for nine different tabs in the Alliance Rankings hub. The category is chosen
by tag 0 of the paired client request (protocol 3201 opens the hub; 3202
fetches one category's ranking) — the wire protocol_id is 3202 for all of
them.

Confirmed category codes (request tag 0), verified against a live capture by
matching Cookie's and MDM's exact on-screen scores for each tab:
  3  = Personal Power
  4  = Kill Count
  6  = Exploration Stage
  7  = Hero Power
  8  = Hero's Total Power
  16 = Total Pet Power
  18 = Island Prosperity
  20 = The Labyrinth (total stages)
  29 = Total Expert Power

Two more category codes (1, 5) were observed but not identified against any
screenshot — category 1 uses alliance-scoped rids (not player rids) and a
score too small to be Alliance Power; category 5 returned a suspicious
constant (80) for every player. Left undecoded.

Response record structure matches the 12803/12804 family:
  fields(body)[1] -> records blob
  Each record: tag 0 = rid (4-byte LE blob), tag 1 = detail blob:
    byte 0 = 0x04 marker, bytes 1-4 = score (LE u32), bytes 5-8 = timestamp

Since every category shares wire protocol_id 3202, each decoder below
overrides decode_all() to first map session_id -> category from the paired
request frames, then only decodes responses whose paired request matches
its own CATEGORY. The registry protocol_id used for each of these (e.g.
320203) is a synthetic per-category key for storage/display only — it is
unrelated to the real wire protocol_id (always 3202), which lives in
WIRE_PROTOCOL_ID / PROTOCOL_ID below.
"""
import logging

from protocol.frame_decoder import RawFrame
from protocol.known.base import BaseDecoder, PlayerRecord
from protocol.sproto_decoder import fields, records, number

logger = logging.getLogger(__name__)

WIRE_PROTOCOL_ID = 3202


class _CategoryRankingDecoder(BaseDecoder):
    """Shared logic: protocol 3202, filtered to one category via the paired request."""

    PROTOCOL_ID = WIRE_PROTOCOL_ID
    CATEGORY: int = 0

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
                if not isinstance(detail, bytes) or len(detail) < 5:
                    continue
                score = int.from_bytes(detail[1:5], "little")
                if rid > 0 and score > 0:
                    results.append(PlayerRecord(player_id=rid, player_name="", value=score))
            except (KeyError, TypeError):
                continue
        return results

    def decode_all(self, frames: list[RawFrame]) -> list[PlayerRecord]:
        # Map session_id -> category selected by the client's paired request.
        session_category: dict[int, int] = {}
        for frame in frames:
            if frame.protocol_type != self.PROTOCOL_ID or frame.is_response or frame.is_push:
                continue
            try:
                session_category[frame.session_id] = number(fields(frame.body)[0])
            except (KeyError, TypeError, IndexError):
                continue

        seen_ids: dict[int, PlayerRecord] = {}
        for frame in frames:
            if not (frame.is_response and frame.protocol_type == self.PROTOCOL_ID):
                continue
            if session_category.get(frame.session_id) != self.CATEGORY:
                continue
            try:
                for rec in self.decode(frame):
                    if rec.player_id not in seen_ids:
                        seen_ids[rec.player_id] = rec
            except Exception as exc:
                logger.debug("Failed to decode %s frame: %s", self.__class__.__name__, exc)

        result = list(seen_ids.values())
        result.sort(key=lambda r: r.value, reverse=True)
        for i, rec in enumerate(result, start=1):
            rec.rank = i
            rec.source_protocol = self.PROTOCOL_ID
        return result


class PersonalPowerRankingDecoder(_CategoryRankingDecoder):
    CATEGORY = 3


class KillCountRankingDecoder(_CategoryRankingDecoder):
    CATEGORY = 4


class ExplorationStageRankingDecoder(_CategoryRankingDecoder):
    CATEGORY = 6


class HeroPowerRankingDecoder(_CategoryRankingDecoder):
    CATEGORY = 7


class HeroTotalPowerRankingDecoder(_CategoryRankingDecoder):
    CATEGORY = 8


class TotalPetPowerRankingDecoder(_CategoryRankingDecoder):
    CATEGORY = 16


class IslandProsperityRankingDecoder(_CategoryRankingDecoder):
    CATEGORY = 18


class LabyrinthStagesRankingDecoder(_CategoryRankingDecoder):
    CATEGORY = 20


class TotalExpertPowerRankingDecoder(_CategoryRankingDecoder):
    CATEGORY = 29
