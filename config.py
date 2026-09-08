import os
from dataclasses import dataclass, field


@dataclass
class ProtocolConfig:
    protocol_id: int
    name: str
    value_field: str | None  # Which field holds the numeric value to use in calculator
    decoder_class: str | None  # e.g. "protocol.known.power_ranking.PowerRankingDecoder"
    event: str | None = None  # Game event or screen this protocol belongs to, e.g. "King of Icefield"
    entity_label: str = "Player"  # What player_id identifies for this protocol — "Player" or "Alliance"
    # Set only on synthetic fan-out entries whose protocol_id is not the real
    # wire id (KOI stages → 12803, leaderboard categories → 3202, contribution
    # periods → 5402). All these share one "latest" file per wire id.
    wire_protocol_id: int | None = None


# ADB / capture settings
ADB_PATH: str = os.environ.get("WOS_ADB_PATH", "adb")
GAME_PORT: int = 30101
REMOTE_PCAP_PATH: str = "/data/local/tmp/wos_capture.pcap"

# Default capture window (seconds) for fixed-duration runs — the scheduler and
# the `python -m capture` CLI. The interactive web capture is Start/Stop instead.
CAPTURE_DURATION_SECONDS: int = int(os.environ.get("WOS_CAPTURE_SECONDS", "120"))

# Storage
DATA_DIR: str = os.path.join(os.path.dirname(__file__), "data")
EVENTS_FILE: str = os.path.join(os.path.dirname(__file__), "events.json")
PROTOCOLS_FILE: str = os.path.join(DATA_DIR, "protocols.json")
PLAYER_CACHE_FILE: str = os.path.join(DATA_DIR, "player_cache.json")
ALLIANCE_CACHE_FILE: str = os.path.join(DATA_DIR, "alliance_cache.json")

# Web server
FLASK_HOST: str = "127.0.0.1"
FLASK_PORT: int = int(os.environ.get("WOS_PORT", 5000))

# Known protocols seeded into the registry at startup.
# Protocols with decoder_class=None appear in discovery reports but are not decoded.
KNOWN_PROTOCOLS: list[ProtocolConfig] = [
    ProtocolConfig(
        protocol_id=1029,
        name="Member Profiles",
        value_field=None,  # metadata only — used to resolve names for ranking records
        decoder_class="protocol.known.profiles.ProfileDecoder",
    ),
    ProtocolConfig(
        protocol_id=1023,
        name="Profile Lookup",
        value_field=None,  # name resolution only — decoded via protocol.known.profile_lookup
        decoder_class=None,
    ),
    ProtocolConfig(
        protocol_id=1010,
        name="Chief Profile",
        value_field=None,  # decoded via protocol.known.chief_profile, merged into chiefs.json
        decoder_class=None,
        event="Profile",
    ),
    ProtocolConfig(
        protocol_id=1011,
        name="Chief Power Update",
        value_field=None,  # "my power changed" push — power + breakdown, no identity
        decoder_class=None,
        event="Profile",
    ),
    ProtocolConfig(
        protocol_id=9901,
        name="Event Schedule",
        value_field=None,  # not a ranking dataset — handled separately by the pipeline
        decoder_class=None,  # decoded via protocol.known.event_schedule, not the ranking loop
        event="Events",
    ),
    ProtocolConfig(
        protocol_id=10920,
        name="State Info",
        value_field=None,  # decoded via protocol.known.state_info, merged into states.json
        decoder_class=None,
        event="World Map",
    ),
    ProtocolConfig(
        protocol_id=15937,
        name="Canyon Clash Overview",
        value_field=None,  # not a ranking dataset — handled separately by the pipeline
        decoder_class=None,  # decoded via protocol.known.canyon_clash, not the ranking loop
        event="Canyon Clash",
    ),
    ProtocolConfig(
        protocol_id=8451,
        name="Arena of Glory Ranking",
        value_field=None,  # decoded via protocol.known.arena
        decoder_class=None,
        event="Arena of Glory",
    ),
    ProtocolConfig(
        protocol_id=8457,
        name="Arena Defensive Lineup",
        value_field=None,  # decoded via protocol.known.hero_lineup
        decoder_class=None,
        event="Arena of Glory",
    ),
    ProtocolConfig(
        protocol_id=13052,
        name="SVS Match",
        value_field=None,  # matchup + schedule — decoded via protocol.known.svs
        decoder_class=None,
        event="SVS",
    ),
    ProtocolConfig(
        # Synthetic id for the Alliance-view of the SVS prep ranking (wire
        # protocol 13041, request tag 0 == 6). Decoded in protocol.known.svs and
        # written as an Alliance dataset by the pipeline so the SVS Preparation
        # Calculator can pick it up. player_id here is an alliance rid.
        protocol_id=1304106,
        name="SVS Preparation — Alliance Points",
        value_field="prep_points",
        decoder_class=None,
        event="SVS",
        entity_label="Alliance",
        wire_protocol_id=13041,
    ),
    ProtocolConfig(
        protocol_id=10159,
        name="Alliance Mobilization — Alliance Ranking",
        value_field=None,  # decoded via protocol.known.alliance_mobilization
        decoder_class=None,
        event="Alliance Mobilization",
    ),
    ProtocolConfig(
        protocol_id=10160,
        name="Alliance Mobilization — Personal Ranking",
        value_field=None,
        decoder_class=None,
        event="Alliance Mobilization",
    ),
    ProtocolConfig(
        protocol_id=10161,
        name="Alliance Mobilization — My Standing",
        value_field=None,
        decoder_class=None,
        event="Alliance Mobilization",
    ),
    ProtocolConfig(
        protocol_id=15940,
        name="Canyon Clash Merit Ranking",
        value_field=None,  # full per-combatant merit list — decoded via protocol.known.canyon_clash
        decoder_class=None,
        event="Canyon Clash",
    ),
    ProtocolConfig(
        protocol_id=15941,
        name="Canyon Clash Legion Breakdown",
        value_field=None,  # per-legion points/tiles — decoded via protocol.known.canyon_clash
        decoder_class=None,
        event="Canyon Clash",
    ),
    ProtocolConfig(
        # First RPC on connect. Request carries a session/auth token, account
        # id, client version, device model, public IP, country, and device-id
        # hashes; response carries the result code + state id. Not decoded —
        # registered only so discovery labels it. Treat captures containing it
        # (i.e. app startup) as sensitive: the raw pcap holds a live token.
        protocol_id=1,
        name="Login Handshake",
        value_field=None,
        decoder_class=None,
    ),
    ProtocolConfig(
        protocol_id=5138,
        name="Alliance Detail",
        value_field=None,  # metadata only — used to resolve alliance names, mirrors 1029 for players
        decoder_class="protocol.known.alliance_profile.AllianceDetailDecoder",
        event="Leaderboard",
        entity_label="Alliance",
    ),
    ProtocolConfig(
        protocol_id=5123,
        name="Alliance Roster",
        value_field="rank",  # R1-R5 alliance leadership tier
        decoder_class="protocol.known.alliance_roster.AllianceRosterDecoder",
        event="Leaderboard",
    ),
    ProtocolConfig(
        protocol_id=5404,
        name="Alliance Power Rankings",
        value_field="power",
        decoder_class="protocol.known.power_ranking.PowerRankingDecoder",
        event="Alliance Ranking",
    ),
    ProtocolConfig(
        protocol_id=5405,
        name="KO (Kill Order) Rankings",
        value_field="ko_score",
        decoder_class="protocol.known.power_ranking.KORankingDecoder",
        event="Alliance Ranking",
    ),
    # Protocol 5402 is a single RPC reused for both Contribution Rankings tabs —
    # the period is chosen by the paired request; see contribution_ranking.py.
    ProtocolConfig(
        protocol_id=540201,
        name="Daily Contribution Rankings",
        value_field="contribution",
        decoder_class="protocol.known.contribution_ranking.DailyContributionRankingDecoder",
        event="Alliance Ranking",
        wire_protocol_id=5402,
    ),
    ProtocolConfig(
        protocol_id=540202,
        name="Weekly Contribution Rankings",
        value_field="contribution",
        decoder_class="protocol.known.contribution_ranking.WeeklyContributionRankingDecoder",
        event="Alliance Ranking",
        wire_protocol_id=5402,
    ),
    ProtocolConfig(
        protocol_id=20479,
        name="Labyrinth Rankings",
        value_field="score",
        decoder_class="protocol.known.labyrinth.LabyrinthDecoder",
        event="The Labyrinth",
    ),
    ProtocolConfig(
        # Protocol 12803 is a single RPC reused for all 7 King of Icefield
        # stage tabs plus a Total Ranking tab — the stage is chosen by the
        # paired request, not the wire protocol_id. These synthetic IDs
        # (128030 + stage number, 128030 for Total) give each tab its own
        # registry entry; see protocol/known/koi_stage_ranking.py. Replaces
        # a single "State Personal Ranking" registration that globally
        # deduped across every stage tab in a session — silently blending
        # unrelated stages into one meaningless top score whenever more
        # than one tab was viewed.
        protocol_id=1280300,
        name="Total Ranking",
        value_field="score",
        decoder_class="protocol.known.koi_stage_ranking.KoiTotalRankingDecoder",
        event="King of Icefield",
        wire_protocol_id=12803,
    ),
    ProtocolConfig(
        protocol_id=1280301,
        name="Stage 1 Ranking",
        value_field="score",
        decoder_class="protocol.known.koi_stage_ranking.KoiStage1RankingDecoder",
        event="King of Icefield",
        wire_protocol_id=12803,
    ),
    ProtocolConfig(
        protocol_id=1280302,
        name="Stage 2 Ranking",
        value_field="score",
        decoder_class="protocol.known.koi_stage_ranking.KoiStage2RankingDecoder",
        event="King of Icefield",
        wire_protocol_id=12803,
    ),
    ProtocolConfig(
        protocol_id=1280303,
        name="Stage 3 Ranking",
        value_field="score",
        decoder_class="protocol.known.koi_stage_ranking.KoiStage3RankingDecoder",
        event="King of Icefield",
        wire_protocol_id=12803,
    ),
    ProtocolConfig(
        protocol_id=1280304,
        name="Stage 4 Ranking",
        value_field="score",
        decoder_class="protocol.known.koi_stage_ranking.KoiStage4RankingDecoder",
        event="King of Icefield",
        wire_protocol_id=12803,
    ),
    ProtocolConfig(
        protocol_id=1280305,
        name="Stage 5 Ranking",
        value_field="score",
        decoder_class="protocol.known.koi_stage_ranking.KoiStage5RankingDecoder",
        event="King of Icefield",
        wire_protocol_id=12803,
    ),
    ProtocolConfig(
        protocol_id=1280306,
        name="Stage 6 Ranking",
        value_field="score",
        decoder_class="protocol.known.koi_stage_ranking.KoiStage6RankingDecoder",
        event="King of Icefield",
        wire_protocol_id=12803,
    ),
    ProtocolConfig(
        protocol_id=1280307,
        name="Stage 7 Ranking",
        value_field="score",
        decoder_class="protocol.known.koi_stage_ranking.KoiStage7RankingDecoder",
        event="King of Icefield",
        wire_protocol_id=12803,
    ),
    ProtocolConfig(
        protocol_id=12804,
        name="Cross-State Personal Ranking",
        value_field="score",
        decoder_class="protocol.known.personal_ranking.CrossStatePersonalRankingDecoder",
        event="King of Icefield",
    ),
    # Protocol 3202 is a single generic "Personal Ranking" RPC reused across the
    # Alliance Rankings hub's tabs — the category is chosen by the paired request,
    # not the wire protocol_id. These synthetic IDs (320200 + category code) give
    # each tab its own registry entry; see protocol/known/category_ranking.py.
    # These aren't tied to a specific game event — they're the persistent
    # Leaderboard hub (Current State / Neighboring States / All States tabs).
    ProtocolConfig(
        protocol_id=320201,
        name="Alliance Power",
        value_field="power",
        decoder_class="protocol.known.category_ranking.AlliancePowerRankingDecoder",
        event="Leaderboard",
        entity_label="Alliance",  # player_id here is an alliance rid (e.g. 1755000046), not a player rid
        wire_protocol_id=3202,
    ),
    ProtocolConfig(
        protocol_id=320202,
        name="Alliance Kills",
        value_field="kills",
        decoder_class="protocol.known.category_ranking.AllianceKillsRankingDecoder",
        event="Leaderboard",
        entity_label="Alliance",  # player_id here is an alliance rid, not a player rid
        wire_protocol_id=3202,
    ),
    ProtocolConfig(
        protocol_id=320203,
        name="Personal Power",
        value_field="power",
        decoder_class="protocol.known.category_ranking.PersonalPowerRankingDecoder",
        event="Leaderboard",
        wire_protocol_id=3202,
    ),
    ProtocolConfig(
        protocol_id=320204,
        name="Kill Count",
        value_field="kills",
        decoder_class="protocol.known.category_ranking.KillCountRankingDecoder",
        event="Leaderboard",
        wire_protocol_id=3202,
    ),
    ProtocolConfig(
        protocol_id=320206,
        name="Exploration Stage",
        value_field="stage",
        decoder_class="protocol.known.category_ranking.ExplorationStageRankingDecoder",
        event="Leaderboard",
        wire_protocol_id=3202,
    ),
    ProtocolConfig(
        protocol_id=320207,
        name="Hero Power",
        value_field="power",
        decoder_class="protocol.known.category_ranking.HeroPowerRankingDecoder",
        event="Leaderboard",
        wire_protocol_id=3202,
    ),
    ProtocolConfig(
        protocol_id=320208,
        name="Hero's Total Power",
        value_field="power",
        decoder_class="protocol.known.category_ranking.HeroTotalPowerRankingDecoder",
        event="Leaderboard",
        wire_protocol_id=3202,
    ),
    ProtocolConfig(
        protocol_id=320216,
        name="Total Pet Power",
        value_field="power",
        decoder_class="protocol.known.category_ranking.TotalPetPowerRankingDecoder",
        event="Leaderboard",
        wire_protocol_id=3202,
    ),
    ProtocolConfig(
        protocol_id=320218,
        name="Island Prosperity",
        value_field="prosperity",
        decoder_class="protocol.known.category_ranking.IslandProsperityRankingDecoder",
        event="Leaderboard",
        wire_protocol_id=3202,
    ),
    ProtocolConfig(
        protocol_id=320220,
        name="The Labyrinth — Total Stages",
        value_field="stages",
        decoder_class="protocol.known.category_ranking.LabyrinthStagesRankingDecoder",
        event="Leaderboard",
        wire_protocol_id=3202,
    ),
    ProtocolConfig(
        protocol_id=320229,
        name="Total Expert Power",
        value_field="power",
        decoder_class="protocol.known.category_ranking.TotalExpertPowerRankingDecoder",
        event="Leaderboard",
        wire_protocol_id=3202,
    ),
]


def bootstrap() -> None:
    """Shared one-time app init — run by both create_app() and the CLI so they
    don't drift: load persisted settings, then user-registered protocols."""
    from storage import settings as app_settings
    from protocol.registry import registry

    app_settings.load()
    registry.load_from_file(PROTOCOLS_FILE)
