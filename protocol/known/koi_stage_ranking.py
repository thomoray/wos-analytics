"""
Stage-aware decoders for protocol 12803 — State Personal Ranking.

12803 is a single RPC reused for all 7 King of Icefield stage tabs (I-VII)
plus a "Total Ranking" tab — the stage is chosen by the paired request, not
the wire protocol_id, the same pattern as protocol 3202 (see
category_ranking.py). The existing StatePersonalRankingDecoder in
personal_ranking.py globally dedups by rid across every response for the
whole capture, which silently blends different stage tabs together into one
meaningless "top score" if more than one tab was viewed in a session — that
was an active, confirmed bug (a King of Icefield capture that browsed
several stage tabs produced a top1 value that didn't correspond to any
single real stage).

Request tag 1 = stage number MINUS ONE (tag1 == 2 -> displayed Stage I,
tag1 == 6 -> displayed Stage V, etc.); a request with no tag 1 and tag 2 == 1
is the "Total Ranking" tab instead of a specific stage. Verified against a
live capture: tag1=6 carried Cookie's exact on-screen Stage 5 score
(13,898,710), and the tag2==1 request's score matched Cookie's Total/
Cross-State ranking score seen elsewhere in the same capture.

Response record structure matches the rest of the personal-ranking family:
  fields(body)[1] -> records blob
  Each record: tag 0 = rid, tag 1 = detail blob (width byte + N-byte score)
"""
import logging

from protocol.frame_decoder import RawFrame
from protocol.known.base import BaseDecoder, PlayerRecord
from protocol.sproto_decoder import fields, records, number

logger = logging.getLogger(__name__)

WIRE_PROTOCOL_ID = 12803


class _KoiStageRankingDecoder(BaseDecoder):
    """Shared logic: protocol 12803, filtered to one stage via the paired request."""

    PROTOCOL_ID = WIRE_PROTOCOL_ID
    STAGE_TAG1 = None  # raw request tag1 value identifying this stage/tab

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

    @staticmethod
    def _request_tag(frame: RawFrame):
        try:
            d = fields(frame.body)
        except Exception:
            return None
        if 1 in d:
            return number(d[1])
        return "total" if d.get(2) == 1 else None

    def decode_all(self, frames: list[RawFrame]) -> list[PlayerRecord]:
        # Map session_id -> stage tag from the paired request. Some connections
        # encode the session as a blob (frame_decoder.py sets session_id = -1
        # for those), so those requests/responses are matched by strict
        # per-protocol order instead — same fallback as category_ranking.py.
        session_stage: dict[int, object] = {}
        ordered_unresolved_stages: list = []
        for frame in frames:
            if frame.protocol_type != self.PROTOCOL_ID or frame.is_response or frame.is_push:
                continue
            tag = self._request_tag(frame)
            if tag is None:
                continue
            if frame.session_id > 0:
                session_stage[frame.session_id] = tag
            else:
                ordered_unresolved_stages.append(tag)

        seen_ids: dict[int, PlayerRecord] = {}
        unresolved_idx = 0
        for frame in frames:
            if not (frame.is_response and frame.protocol_type == self.PROTOCOL_ID):
                continue
            if frame.session_id > 0:
                tag = session_stage.get(frame.session_id)
            else:
                tag = (
                    ordered_unresolved_stages[unresolved_idx]
                    if unresolved_idx < len(ordered_unresolved_stages)
                    else None
                )
                unresolved_idx += 1
            if tag != self.STAGE_TAG1:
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


class KoiStage1RankingDecoder(_KoiStageRankingDecoder):
    STAGE_TAG1 = 2


class KoiStage2RankingDecoder(_KoiStageRankingDecoder):
    STAGE_TAG1 = 3


class KoiStage3RankingDecoder(_KoiStageRankingDecoder):
    STAGE_TAG1 = 4


class KoiStage4RankingDecoder(_KoiStageRankingDecoder):
    STAGE_TAG1 = 5


class KoiStage5RankingDecoder(_KoiStageRankingDecoder):
    STAGE_TAG1 = 6


class KoiStage6RankingDecoder(_KoiStageRankingDecoder):
    STAGE_TAG1 = 7


class KoiStage7RankingDecoder(_KoiStageRankingDecoder):
    STAGE_TAG1 = 8


class KoiTotalRankingDecoder(_KoiStageRankingDecoder):
    STAGE_TAG1 = "total"
