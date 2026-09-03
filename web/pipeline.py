"""
Processing pipeline: pcap → frames → decode → store.
Called after a capture session ends (manual, scheduled, or CLI).
"""
import logging
import pathlib
import time
from collections import defaultdict

import config
from calsync.observe import write_update
from pcap.reader import PcapReader
from protocol.frame_decoder import decode_all_streams
from protocol.discovery import DiscoveryLogger
from protocol.registry import registry
from protocol.known.event_schedule import decode_event_schedule
from protocol.known.state_info import decode_states
from protocol.known.chief_profile import decode_chiefs
from storage import directories
from storage.snapshot import LatestCategory, SessionMeta, SnapshotStore, record_to_dict
from storage.player_cache import PlayerCache
from storage.alliance_cache import AllianceCache

logger = logging.getLogger(__name__)

store = SnapshotStore()
cache = PlayerCache()
alliance_cache = AllianceCache()


def _handle_event_schedule(frames, session_id) -> int:
    activities = decode_event_schedule(frames)
    if activities:
        write_update(store.save_event_schedule(session_id, activities))
    return len(activities)


def _handle_states(frames, session_id) -> int:
    states = decode_states(frames)
    if states:
        directories.merge_states(states)
    return len(states)


def _handle_chiefs(frames, session_id) -> int:
    chiefs = decode_chiefs(frames)
    if chiefs:
        directories.merge_chiefs(chiefs)
    return len(chiefs)


# Non-ranking protocols: decode → accumulate into their own file. Each returns a
# count that lands in the process_capture() summary under its key.
NON_RANKING_HANDLERS = [
    ("event_activities", _handle_event_schedule),
    ("states_seen", _handle_states),
    ("chiefs_seen", _handle_chiefs),
]


def process_capture(session_id: str, pcap_path, *, source: str = "manual") -> dict:
    """
    Full pipeline: read pcap → decode frames → save snapshots → return summary.

    Writes, per capture:
      * data/{session_id}_discovery.json  — every protocol seen
      * data/{session_id}_{protocol_id}.json  — per-protocol dataset (history)
      * data/{session_id}_meta.json
      * data/latest/{wire_protocol_id}.json  — merged current state (touched
        categories only)
    """
    pcap_path = pathlib.Path(pcap_path)
    logger.info("Processing capture: %s (source=%s)", session_id, source)

    # 1. Parse PCAP and reassemble TCP streams
    reader = PcapReader(pcap_path)
    streams = reader.reassemble_streams()

    # 2. Decode all frames
    frames = decode_all_streams(streams, game_port=config.GAME_PORT)

    # 3. Run discovery logger (always)
    discovery = DiscoveryLogger(session_id)
    for frame in frames:
        discovery.record(frame)
    report = discovery.generate_report()
    store.save_discovery(session_id, report.to_dict())

    # 4. Decode known protocols
    protocols_decoded = []
    record_counts = {}
    latest_by_wire: dict[int, list[LatestCategory]] = defaultdict(list)
    now = time.time()

    for proto_cfg in registry.list_registered():
        decoder = registry.get_decoder(proto_cfg.protocol_id)
        if decoder is None:
            continue

        records = decoder.decode_all(frames)
        if not records:
            continue

        # Fill in names for join keys already known from a prior (or this) capture's
        # Member Profiles / Alliance Detail data, before caching/saving.
        entity_cache = alliance_cache if proto_cfg.entity_label == "Alliance" else cache
        for rec in records:
            if not rec.player_name:
                cached_name = entity_cache.get_name(rec.player_id)
                if cached_name:
                    rec.player_name = cached_name

        entity_cache.upsert(records, proto_cfg.protocol_id)

        if proto_cfg.value_field is None:
            # Metadata-only protocol (e.g. 1029 Member Profiles) — cached above
            # for name resolution, but not a calculator dataset.
            continue

        protocols_decoded.append(proto_cfg.protocol_id)
        record_counts[str(proto_cfg.protocol_id)] = len(records)

        store.save_dataset(
            session_id=session_id,
            protocol_id=proto_cfg.protocol_id,
            protocol_name=proto_cfg.name,
            value_field=proto_cfg.value_field,
            records=records,
        )

        wire_id = registry.wire_protocol_id(proto_cfg.protocol_id)
        latest_by_wire[wire_id].append(LatestCategory(
            protocol_id=proto_cfg.protocol_id,
            protocol_name=proto_cfg.name,
            value_field=proto_cfg.value_field,
            captured_at=now,
            session_id=session_id,
            records=[record_to_dict(r) for r in records],
        ))
        logger.info("Protocol %d (%s): %d records", proto_cfg.protocol_id, proto_cfg.name, len(records))

    # 5. Merge touched categories into the per-wire-protocol "latest" files
    for wire_id, cats in latest_by_wire.items():
        store.merge_latest(wire_id, cats)

    # 5b. Non-ranking protocols (event schedule, states, chiefs) — each decodes
    #     and accumulates into its own file.
    non_ranking = {key: fn(frames, session_id) for key, fn in NON_RANKING_HANDLERS}

    # 6. Save session metadata
    meta = SessionMeta(
        session_id=session_id,
        captured_at=now,
        protocols_decoded=protocols_decoded,
        record_counts=record_counts,
        source=source,
    )
    store.save_meta(meta)

    return {
        "session_id": session_id,
        "total_frames": report.total_frames,
        "protocols_decoded": protocols_decoded,
        "record_counts": record_counts,
        "unknown_protocols": report.unknown_protocols,
        "latest_updated": sorted(latest_by_wire),
        **non_ranking,
    }
