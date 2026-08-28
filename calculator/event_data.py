"""
Point-value data for event calculators, transcribed from a community-maintained
spreadsheet (source: user-provided Google Sheet, King of Icefield / Hall of
Chief / State of Power / Alliance Showdown point tables).

Each event has one or more STAGES. Each stage has one or more GROUPS of
line items. A "flat" group is a plain list of {label, points} rows — the
user enters a quantity for each and points = quantity * points_per_unit.
A "tiered" group (troop tiers, charm levels, chief gear rarity, pet
advancement) works the same way — quantity per row — but is visually kept
separate since it represents a fixed progression rather than independent
actions.

Known data-quality notes carried over from the source sheet (see the actual
extraction conversation for full detail — summarized here for maintainers):
  - Troop-tier point values are NOT shared across events/stages; each stage
    with a troop table has its own values, transcribed separately below.
  - The sheet's own "Speedups Days/Hours/Minutes" sub-tables used an
    inconsistent conversion constant in places; this calculator instead
    asks directly for total minutes of each speedup type, using the
    stage's own per-minute rate — mathematically equivalent, avoids the
    inconsistency entirely.
  - "Charms Level" / "Chief Gear" / "Pet Advancement" reference tables and
    the flat "Raise Chief Charm/Gear Score" rows are kept as independent
    line items — the source sheet never states a relationship between
    them, so none is assumed here.
"""

# Reusable tiered tables (identical across every stage that references them)
CHARMS_LEVEL = [
    {"label": "Level 1", "points": 625},
    {"label": "Level 2", "points": 1250},
    {"label": "Level 3", "points": 3125},
    {"label": "Level 4", "points": 8750},
    {"label": "Level 5", "points": 11250},
    {"label": "Level 6", "points": 12500},
    {"label": "Level 7", "points": 12500},
    {"label": "Level 8", "points": 13000},
    {"label": "Level 9", "points": 14000},
    {"label": "Level 10", "points": 15000},
    {"label": "Level 11", "points": 16000},
]

CHIEF_GEAR_RARITY = [
    {"label": "Uncommon", "points": 1125},
    {"label": "Uncommon 1★", "points": 1875},
    {"label": "Rare", "points": 3000},
    {"label": "Rare 1★", "points": 4500},
    {"label": "Rare 2★", "points": 5100},
    {"label": "Rare 3★", "points": 5440},
    {"label": "Epic", "points": 3230},
    {"label": "Epic 1★", "points": 3230},
    {"label": "Epic 2★", "points": 3225},
    {"label": "Epic 3★", "points": 3225},
    {"label": "Epic T1", "points": 3440},
    {"label": "Epic T1 1★", "points": 3440},
    {"label": "Epic T1 2★", "points": 4085},
    {"label": "Epic T1 3★", "points": 4085},
    {"label": "Mythic (all level)", "points": 6250},
    {"label": "Legendary (all level)", "points": 9560},
]

PET_ADVANCEMENT = [
    {"label": "Level 10", "points": 500},
    {"label": "Level 20", "points": 1000},
    {"label": "Level 30", "points": 2000},
    {"label": "Level 40", "points": 3000},
    {"label": "Level 50", "points": 4500},
    {"label": "Level 60", "points": 6750},
    {"label": "Level 70", "points": 10000},
    {"label": "Level 80", "points": 12000},
    {"label": "Level 90", "points": 14500},
    {"label": "Level 100", "points": 17500},
]


def _speedups(construction=30, research=30, training=30):
    """Speedups group: user enters total MINUTES per type (avoids the source
    sheet's inconsistent day/hour/minute conversion constants)."""
    return {
        "title": "Speedups (minutes)",
        "items": [
            {"label": "Construction speedup minutes", "points": construction},
            {"label": "Research speedup minutes", "points": research},
            {"label": "Training/Promotion speedup minutes", "points": training},
        ],
    }


def _troops(title, values):
    """values: list of 11 points-per-unit for T1..T11 (or fewer tiers)."""
    return {
        "title": title,
        "items": [{"label": f"T{i + 1}", "points": p} for i, p in enumerate(values)],
    }


EVENT_CALCULATORS = [
    # ------------------------------------------------------------------
    # SOLO
    # ------------------------------------------------------------------
    {
        "event_id": "king-of-icefield",
        "name": "King of Icefield",
        "stages": [
            {
                "name": "Stage 1",
                "capture_protocol_id": 1280301,
                "groups": [
                    {"title": "Actions", "items": [
                        {"label": "Use 1 Fire Crystal", "points": 2000},
                        {"label": "Use 1 Fire Crystal shard (Research)", "points": 1000},
                        {"label": "Use 1 Refined Fire Crystal (FC6+)", "points": 30000},
                        {"label": "Raise Chief Charm Score by 1", "points": 70},
                    ]},
                    _speedups(30, 30, 30),
                    {"title": "Charms Level (reference)", "items": CHARMS_LEVEL},
                ],
            },
            {
                "name": "Stage 2",
                "capture_protocol_id": 1280302,
                "groups": [
                    {"title": "Actions", "items": [
                        {"label": "Use 1 Fire Crystal", "points": 2000},
                        {"label": "Use 1 Fire Crystal shard (Research)", "points": 1000},
                        {"label": "Use 1 Refined Fire Crystal (FC6+)", "points": 30000},
                        {"label": "Use 1 Mithril", "points": 40000},
                        {"label": "Play Lucky Wheel 1 time", "points": 8000},
                        {"label": "Use 1 Rare Hero Shard", "points": 350},
                        {"label": "Use 1 Epic Hero Shard", "points": 1220},
                        {"label": "Use 1 Mythic Hero Shard", "points": 3040},
                        {"label": "Use 1 Hero Gear Essence Stone", "points": 4000},
                        {"label": "Use 1 Widget of any Hero Exclusive Gear", "points": 8000},
                    ]},
                    _speedups(30, 30, 30),
                ],
            },
            {
                "name": "Stage 3",
                "capture_protocol_id": 1280303,
                "groups": [
                    {"title": "Actions", "items": [
                        {"label": "Pet Advancement Score +1", "points": 50},
                        {"label": "Use 1 Advanced Wild Mark to Refine Pet", "points": 15000},
                        {"label": "Use 1 Common Wild Mark to Refine Pet", "points": 1150},
                        {"label": "Raise Chief Charm Score by 1", "points": 70},
                        {"label": "Play Lucky Wheel 1 time", "points": 8000},
                        {"label": "Use 1 Rare Hero Shard", "points": 350},
                        {"label": "Use 1 Epic Hero Shard", "points": 1220},
                        {"label": "Use 1 Mythic Hero Shard", "points": 3040},
                    ]},
                    {"title": "Pet Advancement (reference)", "items": PET_ADVANCEMENT},
                    {"title": "Charms Level (reference)", "items": CHARMS_LEVEL},
                ],
            },
            {
                "name": "Stage 4",
                "capture_protocol_id": 1280304,
                "groups": [
                    {"title": "Actions", "items": [
                        {"label": "Use 1 Widget of any Hero Exclusive Gear", "points": 8000},
                        {"label": "Use 1 Hero Gear Essence Stone", "points": 4000},
                        {"label": "Use 1 Mithril", "points": 40000},
                        {"label": "Raise Chief Charm Score by 1", "points": 70},
                    ]},
                    _troops("Train Troops", [1, 2, 3, 5, 7, 11, 16, 23, 30, 39, 49]),
                    {"title": "Charms Level (reference)", "items": CHARMS_LEVEL},
                ],
            },
            {
                "name": "Stage 5",
                "capture_protocol_id": 1280305,
                "groups": [
                    {"title": "Actions", "items": [
                        {"label": "Use 1 Widget of any Hero Exclusive Gear", "points": 8000},
                        {"label": "Use 1 Hero Gear Essence Stone", "points": 4000},
                        {"label": "Use 1 Mithril", "points": 40000},
                        {"label": "Use 1 Fire Crystal", "points": 2000},
                        {"label": "Use 1 Fire Crystal shard (Research)", "points": 1000},
                        {"label": "Use 1 Refined Fire Crystal (FC6+)", "points": 30000},
                    ]},
                    _speedups(30, 30, 30),
                ],
            },
            {
                "name": "Stage 6",
                "capture_protocol_id": 1280306,
                "groups": [
                    {"title": "Actions", "items": [
                        {"label": "Raise Chief Gear Score by 1", "points": 36},
                    ]},
                    _troops("Train Troops", [1, 2, 3, 5, 7, 11, 16, 23, 30, 39, 49]),
                    {"title": "Chief Gear Rarity (reference)", "items": CHIEF_GEAR_RARITY},
                ],
            },
            {
                "name": "Stage 7",
                "capture_protocol_id": 1280307,
                "groups": [
                    {"title": "Actions", "items": [
                        {"label": "Pet Advancement Score +1", "points": 50},
                        {"label": "Use 1 Advanced Wild Mark to Refine Pet", "points": 15000},
                        {"label": "Use 1 Common Wild Mark to Refine Pet", "points": 1150},
                        {"label": "Use 1 Fire Crystal", "points": 2000},
                        {"label": "Use 1 Fire Crystal shard (Research)", "points": 1000},
                        {"label": "Use 1 Refined Fire Crystal (FC6+)", "points": 30000},
                        {"label": "Raise Chief Gear Score by 1", "points": 36},
                        {"label": "Gather 2,000 Meat in Wilderness", "points": 3},
                        {"label": "Gather 2,000 Wood in Wilderness", "points": 3},
                        {"label": "Gather 400 Coal in Wilderness", "points": 3},
                        {"label": "Gather 100 Iron in Wilderness", "points": 3},
                        {"label": "Use 1 Rare Hero Shard", "points": 350},
                        {"label": "Use 1 Epic Hero Shard", "points": 1220},
                        {"label": "Use 1 Mythic Hero Shard", "points": 3040},
                    ]},
                    _speedups(30, 30, 30),
                    {"title": "Pet Advancement (reference)", "items": PET_ADVANCEMENT},
                    {"title": "Chief Gear Rarity (reference)", "items": CHIEF_GEAR_RARITY},
                ],
            },
        ],
    },
    {
        "event_id": "hall-of-chief",
        "name": "Hall of Chief",
        "variants": [
            {
                "variant_id": "5-day",
                "label": "5-Day",
                "stages": [
                    {
                        "name": "Stage 1 — City Construction",
                        "groups": [{"title": "Actions", "items": [
                            {"label": "Reach 1 Power by Building", "points": 45},
                            {"label": "Reach 1 Power by Research", "points": 45},
                        ]}],
                    },
                    {
                        "name": "Stage 2 — Hero Development",
                        "groups": [{"title": "Actions", "items": [
                            {"label": "Play Lucky Wheel 1 time", "points": 90000},
                            {"label": "Use 1 Rare Hero Shard", "points": 4000},
                            {"label": "Use 1 Epic Hero Shard", "points": 14000},
                            {"label": "Use 1 Mythic Hero Shard", "points": 35000},
                            {"label": "Gather 50 Meat in Wilderness", "points": 3},
                            {"label": "Gather 50 Wood in Wilderness", "points": 3},
                            {"label": "Gather 10 Coal in Wilderness", "points": 3},
                            {"label": "Gather 2 Iron in Wilderness", "points": 3},
                        ]}],
                    },
                    {
                        "name": "Stage 3 — Train Troops",
                        "groups": [_troops("Train Troops", [90, 120, 180, 265, 385, 595, 830, 1130, 1485, 1960])],
                    },
                    {
                        "name": "Stage 4 — Beast Slay",
                        "groups": [{"title": "Actions", "items": [
                            {"label": "Call rally, hunt down 1 Polar Terror", "points": 90000},
                            {"label": "Defeat 1 Lv.1–30 Beast", "points": 30000},
                        ]}],
                    },
                    {
                        "name": "Stage 5 — Power Boost",
                        "groups": [{"title": "Actions", "items": [
                            {"label": "Reach 1 Power by Building", "points": 30},
                            {"label": "Reach 1 Power by Research", "points": 30},
                            {"label": "Reach 1 Power by Training/Promoting Troops", "points": 20},
                        ]}],
                    },
                ],
            },
            {
                "variant_id": "6-day",
                "label": "6-Day",
                "stages": [
                    {
                        "name": "Stage 1 — City Construction",
                        "groups": [{"title": "Actions", "items": [
                            {"label": "Reach 1 Power by Building", "points": 45},
                            {"label": "Reach 1 Power by Research", "points": 45},
                        ]}],
                    },
                    {
                        "name": "Stage 2 — Hero Development",
                        "groups": [{"title": "Actions", "items": [
                            {"label": "Play Lucky Wheel 1 time", "points": 90000},
                            {"label": "Use 1 Rare Hero Shard", "points": 4000},
                            {"label": "Use 1 Epic Hero Shard", "points": 14000},
                            {"label": "Use 1 Mythic Hero Shard", "points": 35000},
                            {"label": "Gather 50 Meat in Wilderness", "points": 3},
                            {"label": "Gather 50 Wood in Wilderness", "points": 3},
                            {"label": "Gather 10 Coal in Wilderness", "points": 3},
                            {"label": "Gather 2 Iron in Wilderness", "points": 3},
                        ]}],
                    },
                    {
                        "name": "Stage 3 — Train Troops",
                        "groups": [_troops("Train Troops", [90, 120, 180, 265, 385, 595, 830, 1130, 1485, 1960])],
                    },
                    {
                        "name": "Stage 4 — Gather Resources",
                        "groups": [{"title": "Actions", "items": [
                            {"label": "Gather 50 Meat in Wilderness", "points": 3},
                            {"label": "Gather 50 Wood in Wilderness", "points": 3},
                            {"label": "Gather 10 Coal in Wilderness", "points": 3},
                            {"label": "Gather 2 Iron in Wilderness", "points": 3},
                            {"label": "Reach 1 Power by Research", "points": 45},
                        ]}],
                    },
                    {
                        "name": "Stage 5 — Power Boost",
                        "groups": [{"title": "Actions", "items": [
                            {"label": "Use 1 Hero Gear Essence Stone", "points": 50000},
                            {"label": "Use 1 Widget of any Hero Exclusive Gear", "points": 100000},
                            {"label": "Reach 1 Power by Building", "points": 30},
                            {"label": "Reach 1 Power by Research", "points": 30},
                            {"label": "Reach 1 Power by Training/Promoting Troops", "points": 20},
                        ]}],
                    },
                    {
                        "name": "Stage 6 — Chief Gear Upgrade",
                        "groups": [
                            {"title": "Actions", "items": [
                                {"label": "Raise Chief Gear Score by 1", "points": 500},
                                {"label": "Reach 1 Power by Building", "points": 30},
                                {"label": "Reach 1 Power by Research", "points": 30},
                                {"label": "Reach 1 Power by Training/Promoting Troops", "points": 20},
                            ]},
                            {"title": "Chief Gear Rarity (reference)", "items": CHIEF_GEAR_RARITY},
                        ],
                    },
                ],
            },
            {
                "variant_id": "7-day",
                "label": "7-Day",
                "stages": [
                    {
                        "name": "Stage 1 — Power Boost",
                        "groups": [{"title": "Actions", "items": [
                            {"label": "Reach 1 Power by Building", "points": 30},
                            {"label": "Reach 1 Power by Research", "points": 30},
                            {"label": "Reach 1 Power by Training/Promoting Troops", "points": 20},
                        ]}],
                    },
                    {
                        "name": "Stage 2 — Hero Development",
                        "groups": [{"title": "Actions", "items": [
                            {"label": "Play Lucky Wheel 1 time", "points": 90000},
                            {"label": "Use 1 Rare Hero Shard", "points": 4000},
                            {"label": "Use 1 Epic Hero Shard", "points": 14000},
                            {"label": "Use 1 Mythic Hero Shard", "points": 35000},
                            {"label": "Gather 50 Meat in Wilderness", "points": 3},
                            {"label": "Gather 50 Wood in Wilderness", "points": 3},
                            {"label": "Gather 10 Coal in Wilderness", "points": 3},
                            {"label": "Gather 2 Iron in Wilderness", "points": 3},
                        ]}],
                    },
                    {
                        "name": "Stage 3 — Train Troops",
                        "groups": [_troops("Train Troops", [90, 120, 180, 265, 385, 595, 830, 1130, 1485, 1960])],
                    },
                    {
                        "name": "Stage 4 — Gather Resources",
                        "groups": [{"title": "Actions", "items": [
                            {"label": "Gather 50 Meat in Wilderness", "points": 3},
                            {"label": "Gather 50 Wood in Wilderness", "points": 3},
                            {"label": "Gather 10 Coal in Wilderness", "points": 3},
                            {"label": "Gather 2 Iron in Wilderness", "points": 3},
                            {"label": "Reach 1 Power by Research", "points": 45},
                        ]}],
                    },
                    {
                        "name": "Stage 5 — Power Boost",
                        "groups": [{"title": "Actions", "items": [
                            {"label": "Use 1 Hero Gear Essence Stone", "points": 50000},
                            {"label": "Use 1 Widget of any Hero Exclusive Gear", "points": 100000},
                            {"label": "Reach 1 Power by Building", "points": 30},
                            {"label": "Reach 1 Power by Research", "points": 30},
                            {"label": "Reach 1 Power by Training/Promoting Troops", "points": 20},
                        ]}],
                    },
                    {
                        "name": "Stage 6 — Chief Gear Upgrade",
                        "groups": [
                            {"title": "Actions", "items": [
                                {"label": "Raise Chief Gear Score by 1", "points": 500},
                            ]},
                            {"title": "Chief Gear Rarity (reference)", "items": CHIEF_GEAR_RARITY},
                        ],
                    },
                    {
                        "name": "Stage 7 — Hero Development",
                        "groups": [
                            {"title": "Actions", "items": [
                                {"label": "Use 1 Rare Hero Shard", "points": 4000},
                                {"label": "Use 1 Epic Hero Shard", "points": 14000},
                                {"label": "Use 1 Mythic Hero Shard", "points": 35000},
                            ]},
                            _speedups(300, 300, 300),
                        ],
                    },
                ],
            },
        ],
    },
    # ------------------------------------------------------------------
    # ALLIANCE
    # ------------------------------------------------------------------
    {
        "event_id": "svs-state-of-power",
        "name": "SVS — State Of Power",
        "stages": [
            {
                "name": "Stage 1",
                "groups": [
                    {"title": "Actions", "items": [
                        {"label": "Use 1 Fire Crystal", "points": 2000},
                        {"label": "Use 1 Fire Crystal shard (Research)", "points": 1000},
                        {"label": "Use 1 Refined Fire Crystal (FC6+)", "points": 30000},
                    ]},
                    _speedups(30, 30, 30),
                    {"title": "Charms Level (reference)", "items": CHARMS_LEVEL},
                ],
            },
            {
                "name": "Stage 2",
                "groups": [{"title": "Actions", "items": [
                    {"label": "Use 1 Fire Crystal", "points": 2000},
                    {"label": "Use 1 Fire Crystal shard (Research)", "points": 1000},
                    {"label": "Use 1 Refined Fire Crystal (FC6+)", "points": 30000},
                    {"label": "Play Lucky Wheel 1 time", "points": 8000},
                    {"label": "Use 1 Rare Hero Shard", "points": 350},
                    {"label": "Use 1 Epic Hero Shard", "points": 1220},
                    {"label": "Use 1 Mythic Hero Shard", "points": 3040},
                    {"label": "Gather 1,000 Meat in Wilderness", "points": 2},
                    {"label": "Gather 1,000 Wood in Wilderness", "points": 2},
                    {"label": "Gather 200 Coal in Wilderness", "points": 2},
                    {"label": "Gather 50 Iron in Wilderness", "points": 2},
                ]}],
            },
            {
                "name": "Stage 3",
                "groups": [
                    {"title": "Actions", "items": [
                        {"label": "Pet Advancement Score +1", "points": 50},
                        {"label": "Use 1 Advanced Wild Mark to Refine Pet", "points": 15000},
                        {"label": "Use 1 Common Wild Mark to Refine Pet", "points": 1150},
                        {"label": "Raise Chief Charm Score by 1", "points": 70},
                        {"label": "Play Lucky Wheel 1 time", "points": 8000},
                        {"label": "Use 1 Rare Hero Shard", "points": 350},
                        {"label": "Use 1 Epic Hero Shard", "points": 1220},
                        {"label": "Use 1 Mythic Hero Shard", "points": 3040},
                        {"label": "Call rally, hunt down 1 Polar Terror", "points": 30000},
                        {"label": "Defeat 1 Lv.1–10 Beast", "points": 9000},
                        {"label": "Defeat 1 Lv.11–15 Beast", "points": 9750},
                        {"label": "Defeat 1 Lv.16–20 Beast", "points": 10500},
                        {"label": "Defeat 1 Lv.21–25 Beast", "points": 11250},
                        {"label": "Defeat 1 Lv.26–30 Beast", "points": 12000},
                    ]},
                    {"title": "Pet Advancement (reference)", "items": PET_ADVANCEMENT},
                    {"title": "Charms Level (reference)", "items": CHARMS_LEVEL},
                ],
            },
            {
                "name": "Stage 4",
                "groups": [
                    {"title": "Actions", "items": [
                        {"label": "Use 1 Widget of any Hero Exclusive Gear", "points": 8000},
                        {"label": "Use 1 Hero Gear Essence Stone", "points": 4000},
                        {"label": "Use 1 Mithril", "points": 40000},
                        {"label": "Raise Chief Charm Score by 1", "points": 70},
                    ]},
                    _troops("Train Troops", [3, 4, 5, 8, 12, 18, 25, 35, 45, 60, 65]),
                ],
            },
            {
                "name": "Stage 5",
                "groups": [
                    {"title": "Actions", "items": [
                        {"label": "Pet Advancement Score +1", "points": 50},
                        {"label": "Use 1 Advanced Wild Mark to Refine Pet", "points": 15000},
                        {"label": "Use 1 Common Wild Mark to Refine Pet", "points": 1150},
                        {"label": "Use 1 Mithril", "points": 40000},
                        {"label": "Raise Chief Gear Score by 1 (excl. Charm)", "points": 36},
                        {"label": "Use 1 Hero Gear Essence Stone", "points": 4000},
                        {"label": "Use 1 Widget of any Hero Exclusive Gear", "points": 8000},
                        {"label": "Use 1 Fire Crystal", "points": 2000},
                        {"label": "Use 1 Fire Crystal shard (Research)", "points": 1000},
                        {"label": "Use 1 Refined Fire Crystal (FC6+)", "points": 30000},
                    ]},
                    _speedups(30, 30, 30),
                    {"title": "Pet Advancement (reference)", "items": PET_ADVANCEMENT},
                    {"title": "Chief Gear Rarity (reference)", "items": CHIEF_GEAR_RARITY},
                ],
            },
        ],
    },
    {
        "event_id": "alliance-showdown",
        "name": "Alliance Showdown",
        "stages": [
            {
                "name": "Stage 1 — Rise of the City",
                "groups": [{"title": "Actions", "items": [
                    {"label": "Escort 1 truck of any grade", "points": 10000},
                    {"label": "Raid 1 truck of any grade", "points": 10000},
                    {"label": "Use 1 Refined Fire Crystal (FC6+)", "points": 18750},
                    {"label": "Use 1 Fire Crystal to upgrade buildings", "points": 1250},
                    {"label": "Use 1 Fire Crystal shard (Research)", "points": 625},
                    {"label": "Gather 2,000 Meat in Wilderness", "points": 2},
                    {"label": "Gather 2,000 Wood in Wilderness", "points": 2},
                    {"label": "Gather 400 Coal in Wilderness", "points": 2},
                    {"label": "Gather 100 Iron in Wilderness", "points": 2},
                    {"label": "Use 1 Gem", "points": 1},
                ]} , _speedups(18, 18, 18)],
            },
            {
                "name": "Stage 2 — Hero Development",
                "groups": [{"title": "Actions", "items": [
                    {"label": "Escort 1 truck of any grade", "points": 10000},
                    {"label": "Raid 1 truck of any grade", "points": 10000},
                    {"label": "Use 1 Refined Fire Crystal (FC6+)", "points": 18750},
                    {"label": "Use 1 Fire Crystal to upgrade buildings", "points": 1250},
                    {"label": "Use 1 Fire Crystal shard (Research)", "points": 625},
                    {"label": "Use 1 Rare Hero Shard", "points": 210},
                    {"label": "Use 1 Epic Hero Shard", "points": 750},
                    {"label": "Use 1 Mythic Hero Shard", "points": 1875},
                    {"label": "Use 1 Gem", "points": 1},
                ]}, _speedups(18, 18, 18)],
            },
            {
                "name": "Stage 3 — Pet Training",
                "groups": [
                    {"title": "Actions", "items": [
                        {"label": "Escort 1 truck of any grade", "points": 10000},
                        {"label": "Raid 1 truck of any grade", "points": 10000},
                        {"label": "Raise Chief Charm Score by 1", "points": 45},
                        {"label": "Pet Advancement Score +1", "points": 30},
                        {"label": "Use 1 Advanced Wild Mark to Refine Pet", "points": 9370},
                        {"label": "Use 1 Common Wild Mark to Refine Pet", "points": 680},
                        {"label": "Gather 2,000 Meat in Wilderness", "points": 2},
                        {"label": "Gather 2,000 Wood in Wilderness", "points": 2},
                        {"label": "Gather 400 Coal in Wilderness", "points": 2},
                        {"label": "Gather 100 Iron in Wilderness", "points": 2},
                        {"label": "Use 1 Gem", "points": 1},
                    ]},
                    {"title": "Pet Advancement (reference)", "items": PET_ADVANCEMENT},
                ],
            },
            {
                "name": "Stage 4 — Gear Enhancement",
                "groups": [
                    {"title": "Actions", "items": [
                        {"label": "Escort 1 truck of any grade", "points": 10000},
                        {"label": "Raid 1 truck of any grade", "points": 10000},
                        {"label": "Raise Chief Charm Score by 1", "points": 45},
                        {"label": "Use 1 Widget of any Hero Exclusive Gear", "points": 3750},
                        {"label": "Use 1 Hero Gear Essence Stone", "points": 1875},
                        {"label": "Use 1 Mithril", "points": 18750},
                        {"label": "Use 1 Gem", "points": 1},
                    ]},
                    _troops("Train or Promote Troops", [1, 2, 3, 5, 7, 11, 16, 23, 30, 118, 49]),
                ],
            },
            {
                "name": "Stage 5 — Trade Dominion",
                "groups": [
                    {"title": "Actions", "items": [
                        {"label": "Escort 1 truck of any grade", "points": 10000},
                        {"label": "Raid 1 truck of any grade", "points": 10000},
                        {"label": "Raise Chief Gear Max Score by 1", "points": 22},
                        {"label": "Use 1 Refined Fire Crystal (FC6+)", "points": 18750},
                        {"label": "Use 1 Fire Crystal to upgrade buildings", "points": 1250},
                        {"label": "Use 1 Fire Crystal shard (Research)", "points": 625},
                        {"label": "Use 1 Gem", "points": 1},
                    ]},
                    _speedups(18, 18, 18),
                    {"title": "Chief Gear Rarity (reference)", "items": CHIEF_GEAR_RARITY},
                ],
            },
            {
                "name": "Stage 6 — Full-Scale Competition",
                "groups": [
                    {"title": "Actions", "items": [
                        {"label": "Escort 1 truck of any grade", "points": 10000},
                        {"label": "Raid 1 truck of any grade", "points": 10000},
                        {"label": "Use 1 Refined Fire Crystal (FC6+)", "points": 18750},
                        {"label": "Use 1 Fire Crystal to upgrade buildings", "points": 1250},
                        {"label": "Use 1 Fire Crystal shard (Research)", "points": 625},
                        {"label": "Raise Chief Gear Max Score by 1", "points": 50},
                        {"label": "Raise Chief Charm Score by 1", "points": 45},
                        {"label": "Use 1 Widget of any Hero Exclusive Gear", "points": 3750},
                        {"label": "Use 1 Hero Gear Essence Stone", "points": 1875},
                        {"label": "Use 1 Mithril", "points": 18750},
                        {"label": "Use 1 Rare Hero Shard", "points": 210},
                        {"label": "Use 1 Epic Hero Shard", "points": 750},
                        {"label": "Use 1 Mythic Hero Shard", "points": 1875},
                        {"label": "Pet Advancement Score +1", "points": 30},
                        {"label": "Use 1 Advanced Wild Mark to Refine Pet", "points": 9370},
                    ]},
                    {"title": "Speedups (minutes)", "items": [
                        {"label": "Construction/Research/Training speedup minutes", "points": 18},
                    ]},
                    {"title": "Chief Gear Rarity (reference)", "items": CHIEF_GEAR_RARITY},
                ],
            },
        ],
    },
]
