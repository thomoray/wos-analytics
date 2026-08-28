import os
from dataclasses import dataclass, field


@dataclass
class ProtocolConfig:
    protocol_id: int
    name: str
    value_field: str | None  # Which field holds the numeric value to use in calculator
    decoder_class: str | None  # e.g. "protocol.known.power_ranking.PowerRankingDecoder"


# ADB / capture settings
ADB_PATH: str = os.environ.get("WOS_ADB_PATH", "adb")
GAME_PORT: int = 30101
REMOTE_PCAP_PATH: str = "/data/local/tmp/wos_capture.pcap"

# Storage
DATA_DIR: str = os.path.join(os.path.dirname(__file__), "data")
EVENTS_FILE: str = os.path.join(os.path.dirname(__file__), "events.json")
PROTOCOLS_FILE: str = os.path.join(DATA_DIR, "protocols.json")
PLAYER_CACHE_FILE: str = os.path.join(DATA_DIR, "player_cache.json")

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
        protocol_id=5404,
        name="Alliance Power Rankings",
        value_field="power",
        decoder_class="protocol.known.power_ranking.PowerRankingDecoder",
    ),
    ProtocolConfig(
        protocol_id=5405,
        name="KO (Kill Order) Rankings",
        value_field="ko_score",
        decoder_class="protocol.known.power_ranking.KORankingDecoder",
    ),
    ProtocolConfig(
        protocol_id=5402,
        name="Daily Contribution Rankings",
        value_field=None,  # field schema unconfirmed — appears in discovery only
        decoder_class=None,
    ),
    ProtocolConfig(
        protocol_id=20479,
        name="Labyrinth Rankings",
        value_field="score",
        decoder_class="protocol.known.labyrinth.LabyrinthDecoder",
    ),
    ProtocolConfig(
        protocol_id=12803,
        name="State Personal Ranking",
        value_field="score",
        decoder_class="protocol.known.personal_ranking.StatePersonalRankingDecoder",
    ),
    ProtocolConfig(
        protocol_id=12804,
        name="Cross-State Personal Ranking",
        value_field="score",
        decoder_class="protocol.known.personal_ranking.CrossStatePersonalRankingDecoder",
    ),
]
