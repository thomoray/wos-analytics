"""
Capture orchestration shared by the web UI, the scheduler, and the CLI.

No Flask imports live here on purpose — this module is the single place that
knows how to drive ADBCapture through a full session and hand the pcap to the
processing pipeline.

Two entry shapes:
  * interactive (web): try_acquire() -> start_capture() ... later ...
    stop_and_process() / release(). The web layer owns the ADBCapture handle
    between the two calls.
  * fixed-duration (scheduler, CLI): run_fixed_capture(seconds) does the whole
    thing start-to-finish and manages the lock itself.
"""
import logging
import pathlib
import threading
import time
from datetime import datetime

import config
from capture.adb_capture import ADBCapture

logger = logging.getLogger(__name__)


class CaptureBusy(RuntimeError):
    """Raised when a capture is requested while another is already running."""


# Only one capture may touch the device / pcap at a time. The web path acquires
# this in its request handler and releases it from its worker thread; the
# fixed-duration path acquires and releases within run_fixed_capture().
_busy = threading.Lock()


def is_busy() -> bool:
    return _busy.locked()


def try_acquire() -> bool:
    """Non-blocking lock acquire. Returns False if a capture is already running."""
    return _busy.acquire(blocking=False)


def release() -> None:
    """Release the capture lock if held (safe to call when it isn't)."""
    try:
        _busy.release()
    except RuntimeError:
        pass


def new_session_id(prefix: str = "capture") -> str:
    return f"{prefix}-{datetime.now():%Y%m%d-%H%M%S}"


def start_capture() -> tuple[ADBCapture, str, pathlib.Path]:
    """Root the device, detect the interface, and start tcpdump.

    Returns (cap, session_id, pcap_path). Raises on any ADB failure. The caller
    owns the returned ADBCapture handle and must eventually call
    stop_and_process() or cap.cancel().
    """
    cap = ADBCapture()
    cap.root()
    iface = cap.detect_interface()
    cap.start_capture(iface)
    session_id = new_session_id()
    pcap_path = pathlib.Path(config.DATA_DIR) / f"{session_id}.pcap"
    return cap, session_id, pcap_path


def stop_and_process(
    cap: ADBCapture,
    session_id: str,
    pcap_path: pathlib.Path | str,
    *,
    source: str,
) -> dict:
    """Stop tcpdump, pull the pcap, and run the processing pipeline.

    Raises on failure; the caller is responsible for cap.cancel() on exception.
    """
    cap.stop_capture()
    cap.pull_pcap(pcap_path)
    from web.pipeline import process_capture

    return process_capture(session_id, pcap_path, source=source)


def run_fixed_capture(duration_seconds: int, *, source: str) -> dict:
    """Blocking: start a capture, wait `duration_seconds`, then stop + process.

    Used by the scheduler and the CLI. Manages the capture lock itself and
    raises CaptureBusy if another capture is already running.
    """
    if not try_acquire():
        raise CaptureBusy("A capture is already running")

    cap: ADBCapture | None = None
    try:
        cap, session_id, pcap_path = start_capture()
        logger.info(
            "Fixed capture %s started (%ds, source=%s)", session_id, duration_seconds, source
        )
        time.sleep(max(1, duration_seconds))
        return stop_and_process(cap, session_id, pcap_path, source=source)
    except Exception:
        if cap is not None:
            cap.cancel()
        raise
    finally:
        release()
