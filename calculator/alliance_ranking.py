"""
Alliance-level A/B ranking — join two Alliance-scoped protocol datasets by
alliance id and score (points ÷ power) × 1000. Backs the State-category
calculators (e.g. SVS Preparation: prep stage points ÷ Alliance Power).

Distinct from calculator/metrics.py's per-player A/B calculator only in scope
(alliance id space) and in enriching rows with the alliance tag from
AllianceCache, which per-session dataset records don't carry.
"""
from protocol.registry import registry
from storage.alliance_cache import AllianceCache


def alliance_protocol_ids() -> set[int]:
    """Registry protocol ids that rank alliances (not players) with a numeric
    value — the only datasets that belong on either side of this join. Any
    future protocol registered with entity_label="Alliance" (e.g. an SVS
    Preparation score, once captured) is picked up automatically."""
    return {
        cfg.protocol_id for cfg in registry.list_registered()
        if cfg.entity_label == "Alliance" and cfg.value_field is not None
    }


def list_alliance_datasets(store) -> list[dict]:
    """[{session_id, protocol_id, protocol_name, captured_at, record_count}],
    newest first — every Alliance-scoped dataset captured so far, for the
    calculator's two capture pickers."""
    ids = alliance_protocol_ids()
    out = [
        {
            "session_id": d.session_id,
            "protocol_id": d.protocol_id,
            "protocol_name": d.protocol_name,
            "captured_at": d.captured_at,
            "record_count": len(d.records),
        }
        for d in store.get_all_datasets()
        if d.protocol_id in ids
    ]
    out.sort(key=lambda d: d["captured_at"], reverse=True)
    return out


def _label(record: dict, cache: AllianceCache) -> tuple[str, str]:
    """(name, tag) for one alliance record — prefer the cache (kept current by
    every Alliance Detail / roster capture) over the dataset's own name, which
    is blank if the alliance was never resolved at capture time."""
    entry = cache.get(record["player_id"])
    name = (entry or {}).get("alliance_name") or record.get("player_name") or ""
    tag = (entry or {}).get("tag") or ""
    return name, tag


def enrich_alliances(dataset, cache: AllianceCache) -> list[dict]:
    """[{alliance_id, name, tag, power}], sorted by power desc."""
    rows = []
    for r in dataset.records:
        name, tag = _label(r, cache)
        rows.append({"alliance_id": r["player_id"], "name": name, "tag": tag, "power": r["value"]})
    rows.sort(key=lambda r: -(r["power"] or 0))
    return rows


def compute_scores(power_dataset, points_dataset, cache: AllianceCache, include_ids: set[int] | None = None) -> list[dict]:
    """[{alliance_id, name, tag, power, points, score, rank}] for alliances in
    `include_ids` (every alliance in power_dataset if None), joined against
    points_dataset by alliance id. score = (points / power) × 1000 — how much
    an alliance scored per unit of power, so a higher score means they're
    pulling more than their strength suggests. None when the alliance has no
    points record yet. Sorted by score desc, unscored alliances last (rank
    omitted for those, matching MetricsCalculator).
    """
    power_by_id = {r["player_id"]: r for r in power_dataset.records}
    points_by_id = {r["player_id"]: r for r in points_dataset.records}
    ids = include_ids if include_ids is not None else set(power_by_id)

    rows = []
    for aid in ids:
        p = power_by_id.get(aid)
        if p is None:
            continue
        name, tag = _label(p, cache)
        points_rec = points_by_id.get(aid)
        power = p["value"]
        points = points_rec["value"] if points_rec else None
        score = (points / power) * 1000 if power and points else None
        rows.append({
            "alliance_id": aid, "name": name, "tag": tag,
            "power": power, "points": points, "score": score,
        })

    rows.sort(key=lambda r: (r["score"] is None, -(r["score"] or 0)))
    for i, r in enumerate(rows, start=1):
        r["rank"] = i if r["score"] is not None else None
    return rows
