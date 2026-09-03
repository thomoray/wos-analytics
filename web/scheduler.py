"""
In-process recurring capture scheduler (APScheduler).

Runs a fixed-duration capture + process on an interval. Config is persisted to
data/schedule.json so an enabled schedule survives a restart.

Import direction: web.routes -> web.scheduler -> capture.session -> web.pipeline.
Nothing here imports web.routes, so there is no cycle.
"""
import atexit
import logging
import os
import pathlib
import time
from dataclasses import asdict, dataclass

import config
from storage.io import dataclass_from_dict, read_json, write_json_atomic

logger = logging.getLogger(__name__)

SCHEDULE_FILE = pathlib.Path(config.DATA_DIR) / "schedule.json"
JOB_ID = "capture-run"
INTERVAL_UNITS = ("minutes", "hours", "days")

_scheduler = None  # apscheduler BackgroundScheduler, set by init_scheduler()


@dataclass
class ScheduleConfig:
    enabled: bool = False
    interval_value: int = 6
    interval_unit: str = "hours"          # minutes | hours | days
    duration_seconds: int = 120
    last_run: float | None = None
    last_result: str | None = None        # "ok: ..." | "error: ..." | "skipped: ..."


def load_config() -> ScheduleConfig:
    data = read_json(SCHEDULE_FILE, None)
    return dataclass_from_dict(ScheduleConfig, data) if data else ScheduleConfig()


def save_config(cfg: ScheduleConfig) -> None:
    write_json_atomic(SCHEDULE_FILE, asdict(cfg))


def _interval_kwargs(cfg: ScheduleConfig) -> dict:
    unit = cfg.interval_unit if cfg.interval_unit in INTERVAL_UNITS else "hours"
    return {unit: max(1, cfg.interval_value)}


def next_run_time() -> float | None:
    if _scheduler is None:
        return None
    job = _scheduler.get_job(JOB_ID)
    if job is None or job.next_run_time is None:
        return None
    return job.next_run_time.timestamp()


def init_scheduler(app) -> None:
    """Start the background scheduler once and register the job from config."""
    global _scheduler
    if _scheduler is not None:
        return

    # Under Werkzeug's reloader (debug=True) the parent watcher process sets
    # WERKZEUG_RUN_MAIN=false; only the child that actually serves should run
    # the scheduler. Harmless with reloader off (var unset).
    if os.environ.get("WERKZEUG_RUN_MAIN") == "false":
        return

    from apscheduler.schedulers.background import BackgroundScheduler

    _scheduler = BackgroundScheduler(
        timezone="UTC",
        # One worker: a running capture holds it for its whole window, so a
        # second fire simply waits / coalesces rather than racing the device.
        executors={"default": {"type": "threadpool", "max_workers": 1}},
        job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 300},
    )
    _scheduler.start()
    _apply(load_config())
    atexit.register(lambda: _scheduler.shutdown(wait=False))
    logger.info("Capture scheduler started")


def _apply(cfg: ScheduleConfig) -> None:
    if _scheduler is None:
        return
    from apscheduler.triggers.interval import IntervalTrigger

    if _scheduler.get_job(JOB_ID):
        _scheduler.remove_job(JOB_ID)
    if cfg.enabled:
        _scheduler.add_job(
            _run_job,
            trigger=IntervalTrigger(**_interval_kwargs(cfg)),
            id=JOB_ID,
            replace_existing=True,
        )
        logger.info(
            "Scheduled capture every %d %s (%ds window)",
            max(1, cfg.interval_value), cfg.interval_unit, cfg.duration_seconds,
        )


def update_schedule(cfg: ScheduleConfig) -> None:
    save_config(cfg)
    _apply(cfg)


def run_now() -> None:
    """Fire a one-off capture immediately (used by the 'Run now' button)."""
    if _scheduler is None:
        # No scheduler (e.g. reloader parent) — run inline as a fallback.
        _run_job()
        return
    _scheduler.add_job(_run_job, id=f"{JOB_ID}-manual", replace_existing=True, misfire_grace_time=None)


def _record(result: str) -> None:
    cfg = load_config()
    cfg.last_run = time.time()
    cfg.last_result = result
    save_config(cfg)


def _run_job() -> None:
    from capture import session

    if session.is_busy():
        _record("skipped: capture already running")
        return
    cfg = load_config()
    try:
        summary = session.run_fixed_capture(cfg.duration_seconds, source="scheduled")
        _record(
            f"ok: {summary['total_frames']} frames, "
            f"{len(summary['protocols_decoded'])} protocols"
        )
    except session.CaptureBusy:
        _record("skipped: capture already running")
    except Exception as exc:
        logger.exception("Scheduled capture failed")
        _record(f"error: {exc}")
