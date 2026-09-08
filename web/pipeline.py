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
from protocol.known.alliance_roster import decode_rosters
from protocol.known.hero_lineup import decode_lineups
from protocol.known.canyon_clash import decode_canyon_clash
from protocol.known.alliance_mobilization import decode_alliance_mobilization
from protocol.known.svs import decode_svs
from protocol.known.arena import decode_arena
from protocol.known.profile_lookup import decode_profile_names, WIRE_PROTOCOL_ID as WIRE_PROTOCOL_ID_1023
from storage import directories
from storage import battle_history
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


def _handle_rosters(frames, session_id) -> int:
    rosters = decode_rosters(frames)
    if rosters:
        directories.merge_rosters(rosters)
    return len(rosters)


def _handle_lineups(frames, session_id) -> int:
    lineups = decode_lineups(frames)
    if lineups:
        directories.merge_lineups(lineups)
    return len(lineups)


def _day(ts: float | None) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(ts or time.time()))


def _handle_canyon_clash(frames, session_id) -> int:
    overview = decode_canyon_clash(frames)
    if not overview:
        return 0
    store.save_canyon_clash(session_id, overview)

    # Log to battle history once the result is in (final points present).
    scored = [t for t in overview.get("participants", []) if t.get("points") is not None]
    if scored:
        merit = overview.get("merit_ranking") or []
        day = _day(merit[0].get("updated_at") if merit else None)
        you = next((t for t in scored if t.get("is_you")), None)
        battle_history.record_battle(
            f"canyon-clash-{day}", "Canyon Clash", f"Canyon Clash — {day}",
            {
                "your_final_rank": overview.get("your_final_rank"),
                "your_points": you.get("points") if you else None,
                "your_personal_merit": overview.get("your_personal_merit"),
                "teams": [
                    {"alliance_rid": t.get("alliance_rid"), "state": t.get("state"),
                     "points": t.get("points"), "is_you": t.get("is_you")}
                    for t in sorted(scored, key=lambda t: -(t.get("points") or 0))
                ],
            },
        )
    return 1


def _handle_profile_names(frames, session_id) -> int:
    records = decode_profile_names(frames)
    if records:
        cache.upsert(records, WIRE_PROTOCOL_ID_1023)
    return len(records)


def _handle_alliance_mobilization(frames, session_id) -> int:
    data = decode_alliance_mobilization(frames)
    if not data:
        return 0
    store.save_alliance_mobilization(session_id, data)

    day = _day(None)
    yours = next((a for a in data["alliance_ranking"]
                  if a.get("rank") == data.get("your_alliance_rank")), None)
    battle_history.record_battle(
        f"alliance-mobilization-{day}", "Alliance Mobilization",
        f"Alliance Mobilization — {day}",
        {
            "your_alliance_rank": data.get("your_alliance_rank"),
            "your_alliance_points": yours.get("points") if yours else None,
            "your_personal_rank": data.get("your_personal_rank"),
            "top_alliances": [
                {"rank": a["rank"], "name": a.get("name"), "tag": a.get("tag"),
                 "state": a.get("state"), "points": a.get("points")}
                for a in data["alliance_ranking"][:5]
            ],
        },
    )
    return len(data["alliance_ranking"])


def _handle_arena(frames, session_id) -> int:
    data = decode_arena(frames)
    if data:
        store.save_arena(session_id, data)
    return len(data["ranking"]) if data else 0


def _handle_svs(frames, session_id) -> int:
    data = decode_svs(frames)
    if not data:
        return 0
    # Merge onto the existing snapshot — a prep-ranking capture has no matchup
    # push and vice versa; neither should wipe the other.
    merged = {**(store.load_svs() or {}), **data}
    store.save_svs(session_id, merged)
    data = merged

    # Persist the alliance-view prep ranking as an Alliance dataset so the SVS
    # Preparation Calculator can join it against Alliance Power.
    if data.get("prep_alliance_ranking"):
        from protocol.known.base import PlayerRecord
        recs = [
            PlayerRecord(player_id=a["alliance_rid"],
                         player_name=alliance_cache.get_name(a["alliance_rid"]) or "",
                         value=a["points"] or 0, rank=a["rank"])
            for a in data["prep_alliance_ranking"]
        ]
        store.save_dataset(session_id, 1304106, "SVS Preparation — Alliance Points",
                           "prep_points", recs)

    if data.get("your_state") and data.get("opponent_state"):
        phases = data.get("phases") or {}
        day = _day(phases.get("battle_start"))
        opp = data.get("states", {}).get(str(data["opponent_state"]), {})
        summary = {
            "your_state": data["your_state"],
            "opponent_state": data["opponent_state"],
            "opponent_name": opp.get("name") or "",
            "opponent_president": opp.get("president") or "",
            "phases": phases,
        }
        if data.get("your_alliance_prep"):
            summary["your_alliance_prep"] = data["your_alliance_prep"]
        battle_history.record_battle(
            f"svs-{day}", "SVS",
            f"SVS — State {data['your_state']} vs {data['opponent_state']}", summary)
    return 1


# Non-ranking protocols: decode → accumulate into their own file. Each returns a
# count that lands in the process_capture() summary under its key.
NON_RANKING_HANDLERS = [
    ("event_activities", _handle_event_schedule),
    ("states_seen", _handle_states),
    ("chiefs_seen", _handle_chiefs),
    ("rosters_seen", _handle_rosters),
    ("lineups_seen", _handle_lineups),
    ("profile_names", _handle_profile_names),
    ("canyon_clash_seen", _handle_canyon_clash),
    ("alliance_mobilization_seen", _handle_alliance_mobilization),
    ("svs_seen", _handle_svs),
    ("arena_seen", _handle_arena),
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
