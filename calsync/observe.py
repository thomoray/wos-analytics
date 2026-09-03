"""
Turn a decoded event schedule (protocol 9901) into an "observed schedule"
snapshot for the Calendar app's AI to reconcile against its data/events.json.

We do NOT read or edit events.json here — this module only reports what the
capture actually saw: names (from data/activity_names.json), absolute UTC
windows, and the computed rotation window.
"""
import datetime
import logging
import pathlib

import config
from calsync import rotation
from protocol.known.event_schedule import ACTIVITY_NAMES_FILE, load_names
from storage.io import write_json_atomic, write_text_atomic

logger = logging.getLogger(__name__)

DATA_DIR = pathlib.Path(config.DATA_DIR)
UPDATE_MD = DATA_DIR / "calendar_update.md"
UPDATE_JSON = DATA_DIR / "calendar_update.json"
_SCHEDULE_FILE = DATA_DIR / "event_schedule.json"


def _iso(ts: float) -> str:
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%d %H:%MZ")


def _day(ts: float) -> str:
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%d")


def build_observation(schedule: dict) -> dict:
    """schedule = data/event_schedule.json contents."""
    names = load_names()
    captured_at = schedule.get("captured_at")
    activities, unmapped = [], []

    for a in sorted(schedule.get("activities", []), key=lambda x: (x.get("start") or 0)):
        aid = a["activity_id"]
        name = names.get(aid)
        phases = a.get("phases") or [[a.get("start"), a.get("end")]]
        rot_phases = []
        for start, end in phases:
            rs, re = rotation.window_from_timestamps(start, end) if start else (None, None)
            span_days = round((end - start) / 86400, 1) if (start and end) else None
            rot = None
            if rs:
                rot = f"rot{rs}-{re}" + (" (wraps)" if re < rs else "")
            rot_phases.append({
                "start": _iso(start) if start else None,
                "end": _iso(end) if end else None,
                "rotation": rot,
                "days": span_days,
            })
        activities.append({"activity_id": aid, "name": name, "phases": rot_phases})
        if name is None:
            unmapped.append({"activity_id": aid, "phases": rot_phases})

    return {
        "captured_at": _iso(captured_at) if captured_at else None,
        "capture_date": _day(captured_at) if captured_at else None,
        "session_id": schedule.get("session_id"),
        "rotation_anchor": rotation.anchor(),
        "activities": activities,
        "unmapped": unmapped,
    }


def to_markdown(obs: dict) -> str:
    anc = obs["rotation_anchor"]
    lines = [
        "# Observed event schedule (packet capture)",
        "",
        f"Captured **{obs['captured_at']}** (session `{obs['session_id']}`).",
        f"Rotation days computed with rot1 grid = `{anc['rot1_epoch']}`, "
        f"{anc['cycle_days']}-day cycle.",
        "",
        "Source: protocol 9901 (the in-game Events calendar). Snapshot of what was "
        "live/scheduled at capture time. It does **not** include the Deals section "
        "(e.g. Hero Ascension Training) and only shows phases inside the ~2-week "
        "window the game returns.",
        "",
        "## Reconcile against `data/events.json`",
        "",
        "- Match each named activity to a `recurring[]` entry **by name**. If the "
        "rotation window agrees, it's confirmed for this cycle — append "
        f"`Confirmed: <dates> ✓` (capture {obs['capture_date']}) to its description "
        "if not already noted.",
        "- Name matches but rotation window differs → update `rot_start`/`rot_end` "
        "(a multi-phase event like State of Power may only show one phase here — "
        "don't shrink its window to a single phase).",
        "- Name not in `events.json` → add a new `recurring[]` entry; infer "
        "`category` (alliance/solo/special), leave `image` null.",
        "- Something in `events.json` that *should* be running now (per rotation) "
        "but is **absent** here → it may not have run this cycle; flag for a check.",
        "- `unmapped` = activity ids with no name yet — list them, don't guess.",
        "",
        "## Live activities",
        "",
        "| Activity id | Name | Rotation | UTC window | Days |",
        "|---|---|---|---|---|",
    ]
    for a in obs["activities"]:
        for i, p in enumerate(a["phases"]):
            nm = a["name"] or "**(unmapped)**"
            label = nm if len(a["phases"]) == 1 else f"{nm} · phase {i+1}/{len(a['phases'])}"
            lines.append(
                f"| `{a['activity_id']}` | {label} | {p['rotation'] or '—'} | "
                f"{p['start']} → {p['end']} | {p['days'] or '—'} |"
            )

    if obs["unmapped"]:
        lines += ["", "## Unmapped activity ids (need identification)", ""]
        for u in obs["unmapped"]:
            w = ", ".join(p["rotation"] or "?" for p in u["phases"])
            lines.append(f"- `{u['activity_id']}` — {w}")

    return "\n".join(lines) + "\n"


def write_update(schedule: dict) -> dict:
    obs = build_observation(schedule)
    write_json_atomic(UPDATE_JSON, obs)
    write_text_atomic(UPDATE_MD, to_markdown(obs))
    logger.info(
        "Calendar update written: %d activities, %d unmapped → %s",
        len(obs["activities"]), len(obs["unmapped"]), UPDATE_MD.name,
    )
    return obs


def current_markdown(store) -> str:
    """The /calendar page body. Serve the file the pipeline already wrote;
    rebuild it only if the schedule or name map has changed since."""
    schedule = store.load_event_schedule()
    if not schedule:
        return "# Observed event schedule\n\nNo event schedule captured yet.\n"
    inputs_mtime = max(
        (p.stat().st_mtime for p in (_SCHEDULE_FILE, ACTIVITY_NAMES_FILE) if p.exists()),
        default=0,
    )
    if UPDATE_MD.exists() and UPDATE_MD.stat().st_mtime >= inputs_mtime:
        return UPDATE_MD.read_text(encoding="utf-8")
    write_update(schedule)                       # refresh the on-disk copy too
    return UPDATE_MD.read_text(encoding="utf-8")
