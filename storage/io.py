"""Durable local-JSON helpers shared by every module that persists to data/.

The web server reads these files while the scheduler's background thread
rewrites them, so every write goes through a temp file + os.replace, always
UTF-8 (in-game names carry CJK / decorative Unicode).
"""
import json
import os
import pathlib
from dataclasses import fields


def write_text_atomic(path: pathlib.Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def write_json_atomic(path: pathlib.Path, obj, *, indent: int = 2) -> None:
    write_text_atomic(path, json.dumps(obj, indent=indent, ensure_ascii=False))


def read_json(path: pathlib.Path, default):
    """Parse JSON at `path`, returning `default` if missing or unreadable."""
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def dataclass_from_dict(cls, data: dict):
    """Build a dataclass from a dict, ignoring keys that aren't fields
    (tolerates older / newer on-disk formats)."""
    known = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in data.items() if k in known})


def upsert_keyed_json(
    path: pathlib.Path,
    rows: list[dict],
    key_field: str,
    *,
    recency_field: str = "seen_at",
    field_merge: bool = False,
) -> list[dict]:
    """Merge `rows` into the list-of-dicts JSON at `path`, keyed by `key_field`.

    Newer rows (higher `recency_field`) win. With `field_merge`, an incoming row
    only overwrites the fields it actually carries (non-None) — a sparse record
    never blanks out data a richer capture already stored. Returns the merged
    list, sorted by key, and writes it back atomically.
    """
    existing: dict = {}
    for row in read_json(path, []):
        existing[row[key_field]] = row

    for row in rows:
        k = row[key_field]
        cur = existing.get(k, {})
        newer = row.get(recency_field, 0) >= cur.get(recency_field, 0)
        if not field_merge:
            existing[k] = {**cur, **row} if newer else {**row, **cur}
            continue
        for f, v in row.items():
            if v is None:
                continue
            if newer or f not in cur:
                cur[f] = v
        existing[k] = cur

    ordered = [existing[k] for k in sorted(existing)]
    write_json_atomic(path, ordered)
    return ordered
