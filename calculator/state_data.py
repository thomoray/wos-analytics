"""Static definitions for State-category calculators — alliance-level A/B
rankings (see calculator/alliance_ranking.py), distinct from the per-event
point planners in event_data.py: these join two captured alliance datasets
instead of letting the user hand-enter planned quantities.
"""

STATE_CALCULATORS = [
    {
        "id": "svs-preparation",
        "name": "SVS Preparation Calculator",
        "description": (
            "Ranks alliances by Alliance Power relative to State of Power's "
            "Preparation stage points: (Alliance Power ÷ Preparation Points) × 1000."
        ),
    },
]
