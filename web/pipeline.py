"""
Processing pipeline: pcap → frames → decode → store.
Called after a capture session ends.
"""
import logging
import time

import config
from pcap.reader import PcapReader
from protocol.frame_decoder import decode_all_streams
from protocol.discovery import DiscoveryLogger
from protocol.registry import registry
from storage.snapshot import SessionMeta, SnapshotStore
from storage.player_cache import PlayerCache
from storage.alliance_cache import AllianceCache

logger = logging.getLogger(__name__)

store = SnapshotStore()
cache = PlayerCache()
alliance_cache = AllianceCache()


def process_capture(session_id: str, pcap_path, event_id: str, event_name: str, phase: str | None) -> dict:
    """
    Full pipeline: read pcap → decode frames → save snapshots → return summary.
    Returns a dict describing what was found.
    """
    import pathlib
    pcap_path = pathlib.Path(pcap_path)

    logger.info("Processing capture: %s", session_id)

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
        logger.info("Protocol %d (%s): %d records", proto_cfg.protocol_id, proto_cfg.name, len(records))

    # 5. Save session metadata
    meta = SessionMeta(
        session_id=session_id,
        event_id=event_id,
        event_name=event_name,
        phase=phase,
        captured_at=time.time(),
        protocols_decoded=protocols_decoded,
        record_counts=record_counts,
    )
    store.save_meta(meta)

    return {
        "session_id": session_id,
        "total_frames": report.total_frames,
        "protocols_decoded": protocols_decoded,
        "record_counts": record_counts,
        "unknown_protocols": report.unknown_protocols,
    }
