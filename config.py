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


# ADB / capture settings
ADB_PATH: str = os.environ.get("WOS_ADB_PATH", "adb")
GAME_PORT: int = 30101
REMOTE_PCAP_PATH: str = "/data/local/tmp/wos_capture.pcap"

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
    ),
    ProtocolConfig(
        protocol_id=540202,
        name="Weekly Contribution Rankings",
        value_field="contribution",
        decoder_class="protocol.known.contribution_ranking.WeeklyContributionRankingDecoder",
        event="Alliance Ranking",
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
    ),
    ProtocolConfig(
        protocol_id=1280301,
        name="Stage 1 Ranking",
        value_field="score",
        decoder_class="protocol.known.koi_stage_ranking.KoiStage1RankingDecoder",
        event="King of Icefield",
    ),
    ProtocolConfig(
        protocol_id=1280302,
        name="Stage 2 Ranking",
        value_field="score",
        decoder_class="protocol.known.koi_stage_ranking.KoiStage2RankingDecoder",
        event="King of Icefield",
    ),
    ProtocolConfig(
        protocol_id=1280303,
        name="Stage 3 Ranking",
        value_field="score",
        decoder_class="protocol.known.koi_stage_ranking.KoiStage3RankingDecoder",
        event="King of Icefield",
    ),
    ProtocolConfig(
        protocol_id=1280304,
        name="Stage 4 Ranking",
        value_field="score",
        decoder_class="protocol.known.koi_stage_ranking.KoiStage4RankingDecoder",
        event="King of Icefield",
    ),
    ProtocolConfig(
        protocol_id=1280305,
        name="Stage 5 Ranking",
        value_field="score",
        decoder_class="protocol.known.koi_stage_ranking.KoiStage5RankingDecoder",
        event="King of Icefield",
    ),
    ProtocolConfig(
        protocol_id=1280306,
        name="Stage 6 Ranking",
        value_field="score",
        decoder_class="protocol.known.koi_stage_ranking.KoiStage6RankingDecoder",
        event="King of Icefield",
    ),
    ProtocolConfig(
        protocol_id=1280307,
        name="Stage 7 Ranking",
        value_field="score",
        decoder_class="protocol.known.koi_stage_ranking.KoiStage7RankingDecoder",
        event="King of Icefield",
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
    ),
    ProtocolConfig(
        protocol_id=320202,
        name="Alliance Kills",
        value_field="kills",
        decoder_class="protocol.known.category_ranking.AllianceKillsRankingDecoder",
        event="Leaderboard",
        entity_label="Alliance",  # player_id here is an alliance rid, not a player rid
    ),
    ProtocolConfig(
        protocol_id=320203,
        name="Personal Power",
        value_field="power",
        decoder_class="protocol.known.category_ranking.PersonalPowerRankingDecoder",
        event="Leaderboard",
    ),
    ProtocolConfig(
        protocol_id=320204,
        name="Kill Count",
        value_field="kills",
        decoder_class="protocol.known.category_ranking.KillCountRankingDecoder",
        event="Leaderboard",
    ),
    ProtocolConfig(
        protocol_id=320206,
        name="Exploration Stage",
        value_field="stage",
        decoder_class="protocol.known.category_ranking.ExplorationStageRankingDecoder",
        event="Leaderboard",
    ),
    ProtocolConfig(
        protocol_id=320207,
        name="Hero Power",
        value_field="power",
        decoder_class="protocol.known.category_ranking.HeroPowerRankingDecoder",
        event="Leaderboard",
    ),
    ProtocolConfig(
        protocol_id=320208,
        name="Hero's Total Power",
        value_field="power",
        decoder_class="protocol.known.category_ranking.HeroTotalPowerRankingDecoder",
        event="Leaderboard",
    ),
    ProtocolConfig(
        protocol_id=320216,
        name="Total Pet Power",
        value_field="power",
        decoder_class="protocol.known.category_ranking.TotalPetPowerRankingDecoder",
        event="Leaderboard",
    ),
    ProtocolConfig(
        protocol_id=320218,
        name="Island Prosperity",
        value_field="prosperity",
        decoder_class="protocol.known.category_ranking.IslandProsperityRankingDecoder",
        event="Leaderboard",
    ),
    ProtocolConfig(
        protocol_id=320220,
        name="The Labyrinth — Total Stages",
        value_field="stages",
        decoder_class="protocol.known.category_ranking.LabyrinthStagesRankingDecoder",
        event="Leaderboard",
    ),
    ProtocolConfig(
        protocol_id=320229,
        name="Total Expert Power",
        value_field="power",
        decoder_class="protocol.known.category_ranking.TotalExpertPowerRankingDecoder",
        event="Leaderboard",
    ),
]
