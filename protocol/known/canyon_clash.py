"""
Decoders for the Canyon Clash protocol family:
  15937 — Overview (bracket + final result), the anchor, always present
  15941 — per-legion breakdown ("Best Legion" screen): points, tiles, stats
  15940 — full Personal Merit Ranking: every combatant across all legions

All three land in one latest-only snapshot, data/canyon_clash.json.

--- 15937 — Canyon Clash Overview ---

Fires whenever the Canyon Clash tab is open — fetched automatically as part of
the event summary, no user action needed. Response:
  fields(body) = {0: result, 1: <groups blob>, 2: <unclear 4-byte value>, 4: 1}
  groups blob = records(): one block per stat group
    tag 0 = group id (1 = participants, 2 = combatants submitted)
    tag 1 = teams blob = records(): one block per team (3 seen — your own
            Legion plus two others, not necessarily foreign alliances: a
            state can seat more than one of its own Legions in the bracket)
      tag 0 = state number   )  once a team's name resolves in-game (no
      tag 1 = alliance rid   )  more "???"), EVERY team carries these — not
                                 just yours, so they can't be used to spot
                                 "you" once opponents are revealed
      tag 2 = count (participants or combatants, per the group's tag 0)
      tag 4 = unidentified small flag (1 or 2)
      tag 5 = slot position (1/2/3) — render-order index, not a game value
    tag 3 = other teams' power = records(): {0: 1-based rank among the
            non-you slots in tag 1's iteration order, 1: raw power}. Your own
            team's power is never sent (the client already has it locally) —
            this is the only reliable "you" signal once names resolve, and
            it requires knowing your own alliance rid up front (settings.py
            "alliance_rid") to line up correctly.

Verified against in-game (2026-09-05): Canyon Clash screen showing
[FOR]HONOR 22/30, ??? 25/30, ??? 23/30 — group 1 (participants) decoded to
exactly {23, 25, 22 (you, alliance rid 1755000046)}. Group 2 (combatants)'s
power values (67,126,439 and 104,340,385) are plain raw power — no
million/billion scaling — confirmed against a known weak second Legion at
~104.3M power, well below your own alliance's 38.97B. A later capture from
the same match, once opponents resolved, showed all 3 teams carrying
state+rid (1730/1730000006 and 1800/1800000293 alongside 1755/1755000046) —
confirming tag 0/1 aren't a "you" flag, just per-team identity once known.

Once the battle concludes, the response grows two more fields, verified
2026-09-05 against the in-game "Best Legion" / "MVP" results screens:
  - each participants-group team gains tag 3 = final Canyon Clash points
    (exact match: 619,526 / 456,466 / 445,177), and tag 5 becomes the final
    rank (1/2/3) instead of an arbitrary bracket slot
  - top-level tag 3 = your own final rank; tag 7 = your own Personal Merit
    score (exact match: 910,621)
The building-type point breakdown shown in the "Point Details" popup (Frozen
Citadel/Fortress/Bastion/Ruins/Stronghold counts) is NOT sent as plain values —
it's tallied client-side from the tile-ownership list against a static
tile-type table. That table is reproduced from the wostools community planner
in `_TILE_TYPE` and `_building_breakdown()` gives an approximate breakdown
(Fortress/Bastion/Citadel counts come out exact; the Ruins/Stronghold split is
within ~1 tile). What the in-game popup calls "Ruins" is the game's cluster
(600/m) + ruins (180/m) tiles combined — which is why the Ruins point rate
looked non-linear before: 11->2,820, 14->4,620, 17->6,420 all fit
600*cluster + 180*ruins with exactly 9 ruins-type tiles per sector. What IS
decoded from protocol 15941 (the same "Best Legion" results screen) is
everything else per legion: alliance rid, final points (tag 200, matches
15937's tag 3 above exactly), participant count (tag 400), and 6-8 further
numeric stats (tags 1/2/3/4/5/6/7/8) whose meaning isn't identified yet —
exposed as a raw `stats` dict rather than guessed at. Two more tags (300, 301)
appeared only on the winning (#1) legion in one capture — maybe a bonus-reward
flag/amount — also unidentified. `records()` on protocol 5652 (Personal
Merit Ranking, confirmed present via literal player-name string matches) and
several other results-screen protocols (5232/5352/5601/5610/5751-5754/8702/
1023/etc.) desync into garbage on this codebase's generic sproto walker — a
paginated/variable-length-per-entry shape it can't parse — and are not
decoded here.

Not merged/accumulated like states.json or chiefs.json — this is a live
snapshot of a bracket that changes moment to moment, so each capture simply
replaces the last one in data/canyon_clash.json ("last complete response
wins" within a capture, same model as event_schedule.json).
"""
import logging

from protocol.frame_decoder import RawFrame
from protocol.sproto_decoder import fields, number, records
from storage import settings as app_settings

logger = logging.getLogger(__name__)

WIRE_PROTOCOL_ID = 15937
RESULTS_PROTOCOL_ID = 15941  # per-legion breakdown on the "Best Legion" results screen
MERIT_PROTOCOL_ID = 15940    # full Personal Merit Ranking (all combatants, all legions)

_GROUP_KEYS = {1: "participants", 2: "combatants"}

# 15940 per-player stat tags. Verified 2026-09-06 against the in-game "Personal
# Merit Ranking" screen (tooltips confirm the icon labels): 100 = Merit,
# 101 = Defeated Squads, 102 = Defeats, 103 = Assists, 104 = a unix timestamp
# (battle end / last update). Tags < 100 (1/2/3/5/6/7/8) are a sparser
# secondary breakdown, not identified — kept raw.
_MERIT_TAGS = {100: "merit", 101: "defeated_squads", 102: "defeats",
               103: "assists", 104: "updated_at"}

# 15941 per-legion tags with a confirmed meaning; everything else lands in
# the generic "stats" dict below, unlabeled.
_POINTS_TAG = 200
_PARTICIPANTS_TAG = 400


def _decode(frame: RawFrame, my_alliance_rid: int) -> dict | None:
    top = fields(frame.body)
    if number(top.get(0, 0)) != 0:
        return None
    groups_blob = top.get(1)
    if not isinstance(groups_blob, (bytes, bytearray)):
        return None

    out: dict = {"participants": [], "combatants": [], "your_state": None, "your_alliance_rid": None}

    for group in records(groups_blob):
        key = _GROUP_KEYS.get(number(group.get(0), default=0))
        if key is None:
            continue
        teams_blob = group.get(1)
        if not isinstance(teams_blob, (bytes, bytearray)):
            continue

        other_power: dict[int, int | None] = {}
        power_blob = group.get(3)
        if isinstance(power_blob, (bytes, bytearray)):
            for p in records(power_blob):
                rank = number(p.get(0), default=0)
                if rank:
                    other_power[rank] = number(p.get(1), default=None)

        teams = []
        other_rank = 0
        for team in records(teams_blob):
            state = number(team.get(0), default=None)
            rid = number(team.get(1), default=None)
            # A team only lacks a rid while its identity is still "???" in-game
            # (no opponent resolved yet) — once resolved, every team carries
            # one, so "has a rid" can't tell you apart from an opponent
            # anymore. Fall back to that old signal only when alliance_rid
            # isn't configured, since it's still correct for early captures.
            is_you = (rid == my_alliance_rid) if my_alliance_rid else (state is not None and rid is not None)
            power = None
            if is_you:
                out["your_state"] = state or out["your_state"]
                out["your_alliance_rid"] = rid or out["your_alliance_rid"]
            else:
                other_rank += 1
                power = other_power.get(other_rank)
            teams.append({
                "slot": number(team.get(5), default=0),
                "is_you": is_you,
                "state": state,
                "alliance_rid": rid,
                # Absent once the battle concludes — the results screen
                # replaces "how many joined" with the final points below.
                "count": number(team.get(2), default=None),
                "power": power,
                # Only present once the battle has concluded — the final
                # Canyon Clash score for this team (tag 5 also becomes the
                # final rank at that point, vs. an arbitrary bracket slot
                # beforehand).
                "points": number(team.get(3), default=None),
            })
        out[key] = teams

    if not out["participants"] and not out["combatants"]:
        return None
    # Battle-results-only fields (absent during matchmaking): your own final
    # rank and Personal Merit score. Verified 2026-09-05 against the in-game
    # "Best Legion"/"MVP" results screens: rank 3, merit 910,621.
    out["your_final_rank"] = number(top.get(3), default=None)
    out["your_personal_merit"] = number(top.get(7), default=None)
    return out


# Tile num (1-31, within any sector) -> building type, from the community
# tile map at wostools.net/canyon-clash-planner (sector S/F layout; sector I
# swaps nums 22-23 from cluster to ruins, which doesn't change the merged
# "ruins" count, only the points estimate). "cluster" and "ruins" are shown
# as one "Ruins" row in the in-game Point Details popup; "outpost" is shown
# as "Stronghold". Rates per minute: citadel/fortress/bastion 1800, cluster
# 600, ruins 180, outpost 60, plus a flat 50,000 to whoever holds the citadel
# at the hour's end. Reproduces the in-game per-type counts to within ~1 tile
# (community map isn't perfect, and the map keeps flipping as the snapshot is
# taken), so the breakdown below is labelled approximate.
_TILE_TYPE = {
    **{n: "ruins" for n in (2, 3, 4, 9, 10, 11, 12, 25, 26)},
    **{n: "cluster" for n in (13, 21, 22, 23, 29)},
    **{n: "outpost" for n in (5, 6, 7, 8, 14, 15, 16, 17, 18, 19, 20, 27, 28, 30, 31)},
    1: "bastion",
    24: "fortress",
}
_TYPE_RATE = {"citadel": 1800, "fortress": 1800, "bastion": 1800,
              "cluster": 600, "ruins": 180, "outpost": 60}


def _building_breakdown(tiles: list[int]) -> dict:
    """Approximate Frozen Citadel / Fortress / Bastion / Ruins / Stronghold
    counts + points-per-minute for a legion's held tiles, via the community
    tile map. `ruins` merges the game's cluster+ruins tiles like the in-game
    Point Details popup does."""
    types: dict[str, int] = {}
    for tile in tiles:
        t = "citadel" if tile == 1 else _TILE_TYPE.get(tile % 100)
        if t:
            types[t] = types.get(t, 0) + 1
    ruins_ct = types.get("cluster", 0) + types.get("ruins", 0)
    per_minute = sum(types.get(t, 0) * rate for t, rate in _TYPE_RATE.items())
    return {
        "frozen_citadel": types.get("citadel", 0),
        "fortress": types.get("fortress", 0),
        "bastion": types.get("bastion", 0),
        "ruins": ruins_ct,
        "stronghold": types.get("outpost", 0),
        "points_per_minute": per_minute,
    }


def _tile_list(blob) -> list[int]:
    """The tile-id array in a 15941 legion block: a 1-byte element-size marker
    (0x04) then packed 4-byte little-endian ids. `records()` mis-parses it, so
    read it directly. len(list) == the legion's total occupied-building count
    (verified 2026-09-05: 22 / 33 / 39 for the three legions, exact).

    IDs run x01–x31 within three ~31-tile zones (100s / 200s / 300s, one home
    zone per legion) plus a single central tile id 1 = the Frozen Citadel
    (only ever held by one legion — the overall winner). Within a zone the
    low IDs are Fortress/Bastion, a mid band is Ruins, the high band is
    Stronghold — the exact cut needs more than one battle's data to pin."""
    if not isinstance(blob, (bytes, bytearray)) or len(blob) < 5:
        return []
    body = blob[1:]
    return sorted(int.from_bytes(body[i:i + 4], "little") for i in range(0, len(body) - 3, 4))


def _decode_legion_breakdown(frame: RawFrame, my_alliance_rid: int) -> list[dict] | None:
    top = fields(frame.body)
    if number(top.get(0, 0)) != 0:
        return None
    legions_blob = top.get(1)
    if not isinstance(legions_blob, (bytes, bytearray)):
        return None

    out = []
    for legion in records(legions_blob):
        rid = number(legion.get(0), default=None)
        tiles = _tile_list(legion.get(2))
        stats_blob = legion.get(1)
        stats: dict[str, int | None] = {}
        points = participants = None
        if isinstance(stats_blob, (bytes, bytearray)):
            for s in records(stats_blob):
                stat_tag = number(s.get(0), default=None)
                value = number(s.get(1), default=None)
                if stat_tag == _POINTS_TAG:
                    points = value
                elif stat_tag == _PARTICIPANTS_TAG:
                    participants = value
                elif stat_tag is not None:
                    stats[str(stat_tag)] = value
        out.append({
            "alliance_rid": rid,
            "is_you": rid == my_alliance_rid if my_alliance_rid else False,
            "points": points,
            "participants": participants,
            "stats": stats,
            # Map tiles this legion holds at battle end. IDs run x01–x31 within
            # three ~31-tile zones (100s / 200s / 300s, one home zone per
            # legion) plus a central tile id 1 = the Frozen Citadel.
            # _building_breakdown() turns them into the in-game "Point Details"
            # counts via the community tile-type map.
            "tiles_held": tiles,
            "occupied_buildings": len(tiles),
            "holds_citadel": 1 in tiles,
            "building_breakdown": _building_breakdown(tiles),
        })
    out.sort(key=lambda l: (l["points"] is None, -(l["points"] or 0)))
    return out or None


def _decode_merit_ranking(frame: RawFrame) -> list[dict] | None:
    top = fields(frame.body)
    if number(top.get(0, 0)) != 0:
        return None
    blob = top.get(1)
    if not isinstance(blob, (bytes, bytearray)):
        return None

    out = []
    for rank, rec in enumerate(records(blob), start=1):
        pid = number(rec.get(0), default=None)
        if not pid:
            continue
        stats: dict[int, int | None] = {}
        stats_blob = rec.get(2)
        if isinstance(stats_blob, (bytes, bytearray)):
            for s in records(stats_blob):
                st = number(s.get(0), default=None)
                if st is not None:
                    stats[st] = number(s.get(1), default=None)
        row = {
            "rank": rank,
            "player_id": pid,
            "alliance_rid": number(rec.get(1), default=None),
            "extra_stats": {str(k): v for k, v in sorted(stats.items()) if k < 100},
        }
        for tag, name in _MERIT_TAGS.items():
            row[name] = stats.get(tag)
        out.append(row)
    return out or None


def decode_canyon_clash(frames: list[RawFrame]) -> dict | None:
    """Return the last complete Canyon Clash overview (15937, + 15941's
    per-legion breakdown when present) seen in this capture."""
    my_alliance_rid = number(app_settings.get("alliance_rid"), default=0)
    result = None
    legions = None
    merit_ranking = None
    for frame in frames:
        if not frame.is_response:
            continue
        try:
            if frame.protocol_type == WIRE_PROTOCOL_ID:
                decoded = _decode(frame, my_alliance_rid)
                if decoded:
                    result = decoded  # last complete response wins
            elif frame.protocol_type == RESULTS_PROTOCOL_ID:
                decoded = _decode_legion_breakdown(frame, my_alliance_rid)
                if decoded:
                    legions = decoded
            elif frame.protocol_type == MERIT_PROTOCOL_ID:
                decoded = _decode_merit_ranking(frame)
                if decoded:
                    merit_ranking = decoded
        except Exception as exc:
            logger.debug("canyon_clash decode failed (%d): %s", frame.protocol_type, exc)

    if result is None:
        return None
    result["legions"] = legions or []
    result["merit_ranking"] = merit_ranking or []
    logger.info(
        "Canyon Clash: %d participants, %d legion rows, %d merit-ranking rows",
        len(result["participants"]), len(result["legions"]), len(result["merit_ranking"]),
    )
    return result
