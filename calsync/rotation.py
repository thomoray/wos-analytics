"""
WOS rotation-cycle math.

Events in the Calendar app (data/events.json in the "Whiteout Survival - Calendar"
project) are keyed by "rotation day" within a fixed 28-day cycle. This maps
absolute capture timestamps to rotation days.

Anchor: King of Icefield is always rot1-7 and started Mon 2026-08-24 that cycle,
so rot1 aligns to a 28-day grid from that Monday. Cycles are back-to-back.
The anchor can be overridden via data/rotation.json.
"""
import datetime
import json
import logging
import pathlib

import config

logger = logging.getLogger(__name__)

ROTATION_FILE = pathlib.Path(config.DATA_DIR) / "rotation.json"
_DEFAULT_EPOCH = "2026-08-24"   # a known rot1 Monday
_CYCLE_DAYS = 28

_cached: tuple[datetime.date, int] | None = None


def _load() -> tuple[datetime.date, int]:
    """(rot1 epoch, cycle_days) — read from rotation.json once, then cached."""
    global _cached
    if _cached is not None:
        return _cached
    epoch, cycle = _DEFAULT_EPOCH, _CYCLE_DAYS
    if ROTATION_FILE.exists():
        try:
            d = json.loads(ROTATION_FILE.read_text())
            epoch = d.get("rot1_epoch", epoch)
            cycle = int(d.get("cycle_days", cycle))
        except Exception as exc:
            logger.warning("Bad rotation.json, using defaults: %s", exc)
    _cached = (datetime.date.fromisoformat(epoch), cycle)
    return _cached


def save_anchor(rot1_epoch: datetime.date, cycle_days: int = _CYCLE_DAYS) -> None:
    global _cached
    from storage.io import write_json_atomic
    write_json_atomic(ROTATION_FILE, {"rot1_epoch": rot1_epoch.isoformat(), "cycle_days": cycle_days})
    _cached = (rot1_epoch, cycle_days)
    logger.info("Rotation anchor set: rot1 grid from %s (%d-day cycle)", rot1_epoch, cycle_days)


def anchor() -> dict:
    epoch, cycle = _load()
    return {"rot1_epoch": epoch.isoformat(), "cycle_days": cycle}


def _to_date(ts: float) -> datetime.date:
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).date()


def rotation_day(d: datetime.date) -> int:
    """1-based rotation day (1..cycle_days) for a calendar date."""
    epoch, cycle = _load()
    return ((d - epoch).days % cycle) + 1


def window_from_timestamps(start_ts: float, end_ts: float | None) -> tuple[int, int]:
    """Rotation window for a phase. `end_ts` is exclusive (00:00 of the day
    after the last active day), so the end rot day is the day before it."""
    start_d = _to_date(start_ts)
    if not end_ts:
        return rotation_day(start_d), rotation_day(start_d)
    last_active = _to_date(end_ts) - datetime.timedelta(days=1)
    return rotation_day(start_d), rotation_day(last_active)
