"""
Decoders for protocol 5402 — Alliance Contribution Rankings (Daily/Weekly tabs).

Like protocol 3202 (see category_ranking.py), 5402 is a single RPC reused for
both tabs — the period is chosen by tag 0 of the paired client request:
  20001 = Daily Contribution
  20002 = Weekly Contribution

Confirmed against a live "Alliance Ranking" capture (2026-08-28): decoded
scores matched the on-screen Daily and Weekly contribution values exactly
for every visible row (top scorer é_o_jeffim_vida: 18,000 daily / 139,560
weekly).

Response record structure matches the 3202/12803 family:
  fields(body)[1] -> records blob
  Each record: tag 0 = rid (4-byte LE blob), tag 1 = detail blob:
    byte 0     = value width in bytes
    bytes 1..N = score, N-byte LE (N = the width byte)
    remaining  = timestamp

This connection encodes its RPC session tag as a blob (frame_decoder.py sets
session_id = -1 for those), so — same as category_ranking.py — requests and
responses are matched by strict per-protocol order rather than session id.
"""
import logging

from protocol.frame_decoder import RawFrame
from protocol.known.base import BaseDecoder, PlayerRecord
from protocol.sproto_decoder import fields, records, number

logger = logging.getLogger(__name__)

WIRE_PROTOCOL_ID = 5402


class _ContributionRankingDecoder(BaseDecoder):
    """Shared logic: protocol 5402, filtered to one period via the paired request."""

    PROTOCOL_ID = WIRE_PROTOCOL_ID
    PERIOD: int = 0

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
        return results

    def decode_all(self, frames: list[RawFrame]) -> list[PlayerRecord]:
        period_by_session: dict[int, int] = {}
        ordered_unresolved_periods: list[int] = []
        for frame in frames:
            if frame.protocol_type != self.PROTOCOL_ID or frame.is_response or frame.is_push:
                continue
            try:
                period = number(fields(frame.body)[0])
            except (KeyError, TypeError, IndexError):
                continue
            if frame.session_id > 0:
                period_by_session[frame.session_id] = period
            else:
                ordered_unresolved_periods.append(period)

        seen_ids: dict[int, PlayerRecord] = {}
        unresolved_idx = 0
        for frame in frames:
            if not (frame.is_response and frame.protocol_type == self.PROTOCOL_ID):
                continue
            if frame.session_id > 0:
                period = period_by_session.get(frame.session_id)
            else:
                period = (
                    ordered_unresolved_periods[unresolved_idx]
                    if unresolved_idx < len(ordered_unresolved_periods)
                    else None
                )
                unresolved_idx += 1
            if period != self.PERIOD:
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


class DailyContributionRankingDecoder(_ContributionRankingDecoder):
    PERIOD = 20001


class WeeklyContributionRankingDecoder(_ContributionRankingDecoder):
    PERIOD = 20002
