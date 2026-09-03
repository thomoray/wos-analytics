"""
Decoder for protocol 9901 — Event Schedule (the in-game Events calendar).

Request:  empty body ("give me the calendar").
Response: fields(body) = {0: result_code (0 = ok), 1: <activities blob>}
          activities blob = records(): one sproto block per scheduled activity
            tag 0 = activity id (4-byte LE blob, or inline int for a few
                    permanent features like 5, 7, 6001)
            tag 1 = phases blob = records(): one block per phase
              tag 0 = phase start  (unix seconds)
              tag 1 = phase end    (unix seconds)
              tag 2 = optional small int (round / sub-id — not interpreted)

Activity NAMES are not on the wire — the client renders them from bundled game
data. Maintain your own id → name map in data/activity_names.json (the /events
page has an inline editor); anything unmapped shows as "Activity <id>".

Verified against a live "Events calendar" capture (2026-08-29): 25 activities,
windows matched the on-screen date bands and the "Shaved Ice Stall
2026-08-26 → 08-29 24:00" popup.

OPEN QUESTION (added 2026-09-03, confirm next SvS/event cycle):
Recurring events observed with more than one id at once — same event, separate
scheduled instances: "Officer Project" = 2400013 + 2400014, "Armament
Competition" = 2400011 + 2703001. The `24000xx` range looks like a rolling pool
of solo-event instance ids. Unknown whether the *next* cycle reuses these ids or
allocates fresh ones. If ids are reused, the name map is stable long-term; if
fresh ids each cycle, the recurring/competition events need re-mapping every
cycle (persistent events like Journey Treasures = 2435002 are unaffected).
The `data/event_schedule.json` latest-snapshot model means stale instance ids
just sit unused in activity_names.json — harmless either way.
"""
import json
import logging
import pathlib

import config
from protocol.frame_decoder import RawFrame
from protocol.sproto_decoder import fields, records, number

logger = logging.getLogger(__name__)

WIRE_PROTOCOL_ID = 9901

ACTIVITY_NAMES_FILE = pathlib.Path(config.DATA_DIR) / "activity_names.json"

# Seed map — extend via data/activity_names.json, which overrides these.
_BUILTIN_NAMES: dict[int, str] = {}


def decode_event_schedule(frames: list[RawFrame]) -> list[dict]:
    """Return the scheduled activities from the last 9901 response in a capture.

    Each entry: {activity_id, start, end, phases: [[start, end], ...]}.
    """
    result: list[dict] = []
    for frame in frames:
        if not (frame.protocol_type == WIRE_PROTOCOL_ID and frame.is_response):
            continue
        try:
            top = fields(frame.body)
        except Exception:
            continue
        if number(top.get(0, 0)) != 0:
            continue
        blob = top.get(1)
        if not isinstance(blob, bytes):
            continue

        activities: list[dict] = []
        for rec in records(blob):
            if 0 not in rec:
                continue
            activity_id = number(rec[0])
            phases: list[list[int | None]] = []
            sub = rec.get(1, b"")
            if isinstance(sub, bytes):
                for ph in records(sub):
                    start = number(ph[0]) if 0 in ph else None
                    end = number(ph[1]) if 1 in ph else None
                    phases.append([start, end])
            starts = [s for s, _ in phases if s]
            ends = [e for _, e in phases if e]
            activities.append({
                "activity_id": activity_id,
                "start": min(starts) if starts else None,
                "end": max(ends) if ends else None,
                "phases": phases,
            })
        if activities:
            result = activities  # last complete response wins
    logger.info("Event schedule: %d activities", len(result))
    return result


def activity_status(now: float, start: int | None, end: int | None) -> str:
    if start and now < start:
        return "upcoming"
    if end and now > end:
        return "ended"
    return "active"


# ------------------------------------------------------------------
# Editable id → name map (data/activity_names.json)
# ------------------------------------------------------------------

def load_names() -> dict[int, str]:
    names = dict(_BUILTIN_NAMES)
    if ACTIVITY_NAMES_FILE.exists():
        try:
            names.update({int(k): str(v) for k, v in json.loads(ACTIVITY_NAMES_FILE.read_text()).items()})
        except Exception as exc:
            logger.warning("Failed to read activity_names.json: %s", exc)
    return names


def set_name(activity_id: int, name: str) -> None:
    data: dict[str, str] = {}
    if ACTIVITY_NAMES_FILE.exists():
        try:
            data = json.loads(ACTIVITY_NAMES_FILE.read_text())
        except Exception:
            data = {}
    if name:
        data[str(activity_id)] = name
    else:
        data.pop(str(activity_id), None)
    ACTIVITY_NAMES_FILE.parent.mkdir(parents=True, exist_ok=True)
    ACTIVITY_NAMES_FILE.write_text(json.dumps(data, indent=2, sort_keys=True))
