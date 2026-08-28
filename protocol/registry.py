"""Protocol registry — maps protocol IDs to decoders and metadata."""
import importlib
import json
import logging
import pathlib
from dataclasses import asdict, dataclass

import config

logger = logging.getLogger(__name__)


@dataclass
class ProtocolConfig:
    protocol_id: int
    name: str
    value_field: str | None  # field name that holds the numeric value for the calculator
    decoder_class: str | None  # dotted module path, e.g. "protocol.known.power_ranking.PowerRankingDecoder"
    event: str | None = None  # game event or screen this protocol belongs to, e.g. "King of Icefield"
    entity_label: str = "Player"  # what player_id identifies — "Player" or "Alliance"


class ProtocolRegistry:
    """
    Central registry of known protocol IDs and their decoders.

    Pre-seeded from config.KNOWN_PROTOCOLS at startup.
    User-registered protocols are persisted to data/protocols.json.
    """

    def __init__(self):
        self._configs: dict[int, ProtocolConfig] = {}
        self._decoder_cache: dict[int, object] = {}

    def seed(self, protocols: list[config.ProtocolConfig]) -> None:
        """Load built-in protocols from config."""
        for p in protocols:
            cfg = ProtocolConfig(
                protocol_id=p.protocol_id,
                name=p.name,
                value_field=p.value_field,
                decoder_class=p.decoder_class,
                event=p.event,
                entity_label=p.entity_label,
            )
            self._configs[p.protocol_id] = cfg

    def register(self, cfg: ProtocolConfig) -> None:
        """Register a new protocol (or update an existing one)."""
        self._configs[cfg.protocol_id] = cfg
        # Invalidate cached decoder
        self._decoder_cache.pop(cfg.protocol_id, None)
        logger.info("Registered protocol %d: %s", cfg.protocol_id, cfg.name)

    def unregister(self, protocol_id: int) -> None:
        """Remove a registered protocol."""
        self._configs.pop(protocol_id, None)
        self._decoder_cache.pop(protocol_id, None)
        logger.info("Unregistered protocol %d", protocol_id)

    def get_config(self, protocol_id: int) -> ProtocolConfig | None:
        return self._configs.get(protocol_id)

    def get_decoder(self, protocol_id: int):
        """Return a decoder instance for the given protocol ID, or None."""
        if protocol_id in self._decoder_cache:
            return self._decoder_cache[protocol_id]

        cfg = self._configs.get(protocol_id)
        if cfg is None or cfg.decoder_class is None:
            return None

        try:
            module_path, class_name = cfg.decoder_class.rsplit(".", 1)
            module = importlib.import_module(module_path)
            decoder = getattr(module, class_name)()
            self._decoder_cache[protocol_id] = decoder
            return decoder
        except Exception as exc:
            logger.warning("Could not load decoder for protocol %d: %s", protocol_id, exc)
            return None

    def list_registered(self) -> list[ProtocolConfig]:
        return sorted(self._configs.values(), key=lambda c: c.protocol_id)

    def is_known(self, protocol_id: int) -> bool:
        return protocol_id in self._configs

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def load_from_file(self, path: str | pathlib.Path) -> None:
        """Load user-registered protocols from a JSON file (if it exists)."""
        path = pathlib.Path(path)
        if not path.exists():
            return
        try:
            data = json.loads(path.read_text())
            for item in data:
                cfg = ProtocolConfig(**item)
                # Don't overwrite built-in protocols
                if cfg.protocol_id not in self._configs:
                    self._configs[cfg.protocol_id] = cfg
            logger.info("Loaded %d user protocols from %s", len(data), path)
        except Exception as exc:
            logger.warning("Failed to load protocols file %s: %s", path, exc)

    def save_to_file(self, path: str | pathlib.Path) -> None:
        """Save user-registered protocols (non-built-in) to a JSON file."""
        path = pathlib.Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        builtin_ids = {p.protocol_id for p in config.KNOWN_PROTOCOLS}
        user_protocols = [
            asdict(cfg)
            for pid, cfg in self._configs.items()
            if pid not in builtin_ids
        ]
        path.write_text(json.dumps(user_protocols, indent=2))
        logger.info("Saved %d user protocols to %s", len(user_protocols), path)


# Singleton instance used throughout the app
registry = ProtocolRegistry()
registry.seed(config.KNOWN_PROTOCOLS)
