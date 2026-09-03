"""
Command-line capture entry point:  python -m capture

  python -m capture                     # capture for CAPTURE_DURATION_SECONDS, then process
  python -m capture --duration 30       # capture for 30s
  python -m capture --reprocess X.pcap  # skip ADB, re-run the pipeline on an existing pcap
"""
import argparse
import logging
import sys

import config
from capture import session


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="python -m capture")
    parser.add_argument(
        "--duration", type=int, default=config.CAPTURE_DURATION_SECONDS,
        help="capture window in seconds (default: %(default)s)",
    )
    parser.add_argument(
        "--reprocess", metavar="PCAP",
        help="skip ADB; re-run the processing pipeline on an existing pcap file",
    )
    parser.add_argument(
        "--session-id", help="session id to use with --reprocess (default: reprocess-<timestamp>)",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s — %(message)s",
    )
    config.bootstrap()

    try:
        if args.reprocess:
            from web.pipeline import process_capture
            session_id = args.session_id or session.new_session_id("reprocess")
            summary = process_capture(session_id, args.reprocess, source="cli-reprocess")
        else:
            summary = session.run_fixed_capture(args.duration, source="cli")
    except Exception as exc:
        print(f"Capture failed: {exc}", file=sys.stderr)
        raise SystemExit(1)

    print(
        f"{summary['session_id']}: {summary['total_frames']} frames, "
        f"{len(summary['protocols_decoded'])} protocols decoded, "
        f"latest updated for wire protocols {summary['latest_updated']}, "
        f"{summary['event_activities']} event-schedule activities, "
        f"{summary['states_seen']} states, "
        f"{summary['chiefs_seen']} chief profiles"
    )
    if summary["unknown_protocols"]:
        print(f"unknown protocols seen: {summary['unknown_protocols']}")


if __name__ == "__main__":
    main()
