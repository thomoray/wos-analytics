"""Protocol registry — maps protocol IDs to decoders and metadata."""
import dataclasses
import importlib
import json
import logging
import pathlib
from dataclasses import asdict

import config
from config import ProtocolConfig

logger = logging.getLogger(__name__)


class ProtocolRegistry:
    """
    Central registry of known protocol IDs and their decoders.

    Pre-seeded from config.KNOWN_PROTOCOLS at startup.
    User-registered protocols are persisted to data/protocols.json.
    """

    def __init__(self):
        self._configs: dict[int, ProtocolConfig] = {}
        self._decoder_cache: dict[int, object] = {}

    def seed(self, protocols: list[ProtocolConfig]) -> None:
        """Load built-in protocols from config (copied so registry edits don't
        mutate the config.KNOWN_PROTOCOLS list)."""
        for p in protocols:
            self._configs[p.protocol_id] = dataclasses.replace(p)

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

    def wire_protocol_id(self, protocol_id: int) -> int:
        """The real wire protocol id for a (possibly synthetic) registry id.

        Falls back to the id itself for plain protocols and unknown ids.
        """
        cfg = self._configs.get(protocol_id)
        return (cfg.wire_protocol_id or cfg.protocol_id) if cfg else protocol_id

    def categories_for_wire(self, wire_id: int) -> list[ProtocolConfig]:
        """All registry entries that share a wire protocol id, sorted by id."""
        return sorted(
            (c for c in self._configs.values() if (c.wire_protocol_id or c.protocol_id) == wire_id),
            key=lambda c: c.protocol_id,
        )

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
