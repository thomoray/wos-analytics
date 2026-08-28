"""
Decoders for protocol 3202 — a single generic "Personal Ranking" RPC reused
for nine different tabs in the Alliance Rankings hub. The category is chosen
by tag 0 of the paired client request (protocol 3201 opens the hub; 3202
fetches one category's ranking) — the wire protocol_id is 3202 for all of
them.

Confirmed category codes (request tag 0), verified against a live capture by
matching Cookie's and MDM's exact on-screen scores for each tab:
  1  = Alliance Power   (alliance-scoped rids — see caveat below)
  2  = Alliance Kills   (alliance-scoped rids)
  3  = Personal Power
  4  = Kill Count
  6  = Exploration Stage
  7  = Hero Power
  8  = Hero's Total Power
  16 = Total Pet Power
  18 = Island Prosperity
  20 = The Labyrinth (total stages)
  29 = Total Expert Power

Category 5 was also observed but not identified against any screenshot — it
returned a suspicious constant (80) for every player. Left undecoded.

Response record structure matches the 12803/12804 family, with one wrinkle:
  fields(body)[1] -> records blob
  Each record: tag 0 = rid (4-byte LE blob), tag 1 = detail blob:
    byte 0     = value width in bytes (variable — see below)
    bytes 1..N = score, N-byte LE (N = the width byte)
    remaining  = timestamp

The width byte is not a fixed marker: it's 4 for stats that fit in a u32
(all the personal categories), but 8 for Alliance Power, which needs the
extra range. An earlier version of this decoder hardcoded a 4-byte read and
silently truncated Alliance Power for any alliance over ~4.3B — reading the
declared width instead fixed that; verified HONOR's alliance power decodes
to 39,923,996,462 here versus 39,924,013,677 seen moments earlier via the
Alliance Detail response (protocol 5138) — the small residual gap is real
in-game growth between the two captures, not a decoding error.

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
                if not isinstance(detail, bytes) or len(detail) < 1:
                    continue
                width = detail[0]  # value width in bytes: 4 for most stats, 8 for large ones (e.g. alliance power)
                if width < 1 or len(detail) < 1 + width:
                    continue
                score = int.from_bytes(detail[1:1 + width], "little")
                if rid > 0 and score > 0:
                    results.append(PlayerRecord(player_id=rid, player_name="", value=score))
            except (KeyError, TypeError):
                continue
        return results

    def decode_all(self, frames: list[RawFrame]) -> list[PlayerRecord]:
        # Map session_id -> category selected by the client's paired request.
        # Some connections encode the session tag as a blob rather than an
        # inline int (frame_decoder.py sets session_id = -1 for those), so
        # every request on such a connection collides on the same key here —
        # those are tracked separately and matched to responses by strict
        # per-protocol order instead (mirroring decode_all_streams()'s own
        # order-based fallback, which already lined up each such response's
        # protocol_type with its paired request in the same relative order).
        session_category: dict[int, int] = {}
        ordered_unresolved_categories: list[int] = []
        for frame in frames:
            if frame.protocol_type != self.PROTOCOL_ID or frame.is_response or frame.is_push:
                continue
            try:
                category = number(fields(frame.body)[0])
            except (KeyError, TypeError, IndexError):
                continue
            if frame.session_id > 0:
                session_category[frame.session_id] = category
            else:
                ordered_unresolved_categories.append(category)

        seen_ids: dict[int, PlayerRecord] = {}
        unresolved_idx = 0
        for frame in frames:
            if not (frame.is_response and frame.protocol_type == self.PROTOCOL_ID):
                continue
            if frame.session_id > 0:
                category = session_category.get(frame.session_id)
            else:
                category = (
                    ordered_unresolved_categories[unresolved_idx]
                    if unresolved_idx < len(ordered_unresolved_categories)
                    else None
                )
                unresolved_idx += 1
            if category != self.CATEGORY:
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


class AlliancePowerRankingDecoder(_CategoryRankingDecoder):
    CATEGORY = 1


class AllianceKillsRankingDecoder(_CategoryRankingDecoder):
    CATEGORY = 2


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
