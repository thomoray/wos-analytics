"""Event calculator — joins two datasets on player_id and applies the metric formula."""
import logging
from dataclasses import dataclass

from storage.snapshot import ProtocolDataset

logger = logging.getLogger(__name__)


@dataclass
class PlayerMetric:
    player_id: int
    player_name: str
    value_a: int | None     # Dataset A value (e.g. power)
    value_b: int | None     # Dataset B value (e.g. event score)
    metric: float | None    # (a / b) * 1000, or None if either is missing
    rank: int = 0


class MetricsCalculator:
    """
    Joins two ProtocolDatasets on player_id.
    Formula: (value_a / value_b) * 1000

    Players present in only one dataset are included with None for the
    missing side — the metric will be None for them.
    """

    def calculate(
        self,
        dataset_a: ProtocolDataset,
        dataset_b: ProtocolDataset,
    ) -> list[PlayerMetric]:
        # Index each dataset by player_id
        a_by_id = {r["player_id"]: r for r in dataset_a.records}
        b_by_id = {r["player_id"]: r for r in dataset_b.records}

        all_ids = set(a_by_id) | set(b_by_id)
        results: list[PlayerMetric] = []

        for pid in all_ids:
            a_rec = a_by_id.get(pid)
            b_rec = b_by_id.get(pid)

            name = (
                (a_rec or b_rec)["player_name"]
                if (a_rec or b_rec)
                else str(pid)
            )
            val_a = a_rec["value"] if a_rec else None
            val_b = b_rec["value"] if b_rec else None

            if val_a and val_b and val_b != 0:
                metric = (val_a / val_b) * 1000
            else:
                metric = None

            results.append(PlayerMetric(
                player_id=pid,
                player_name=name,
                value_a=val_a,
                value_b=val_b,
                metric=metric,
            ))

        # Sort: players with a metric first (descending), then by value_a
        results.sort(key=lambda r: (r.metric is None, -(r.metric or 0)))
        for i, r in enumerate(results, start=1):
            r.rank = i

        logger.info(
            "Calculator: %d players in A, %d in B, %d in result (%d with metric)",
            len(a_by_id), len(b_by_id), len(results),
            sum(1 for r in results if r.metric is not None),
        )
        return results

    def to_dicts(self, metrics: list[PlayerMetric]) -> list[dict]:
        return [
            {
                "rank": m.rank,
                "player_id": m.player_id,
                "player_name": m.player_name,
                "value_a": m.value_a,
                "value_b": m.value_b,
                "metric": round(m.metric, 2) if m.metric is not None else None,
            }
            for m in metrics
        ]
