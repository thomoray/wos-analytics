# WOS Analytics

A local analytics tool for **Whiteout Survival** that captures alliance ranking and event score data directly from game network traffic, then runs an event calculator.

**Formula:** `(Alliance Power / Event Score) × 1000` per player

---

## How it works

The game communicates with its server over TCP port 30101 using a binary protocol (sproto). This tool uses ADB + tcpdump on a MuMu emulator to intercept that traffic as a `.pcap` file, decodes the player records, and stores them locally as JSON. A browser-based UI lets you start/stop captures, view discovery reports for unknown protocols, and run the calculator across any two datasets.

No external APIs. No cloud. Everything stays on your machine.

---

## Requirements

- Python 3.10+
- [MuMu Player](https://www.mumuglobal.com/) with ADB enabled
- `adb` accessible (MuMu ships its own — see Settings below)

---

## Setup

```bash
pip install -r requirements.txt
python run.py
```

Open `http://localhost:5000` in your browser.

---

## ADB Path

MuMu ships its own `adb.exe`. Go to **⚙ Settings** in the app and either type the path or click a preset:

```
C:\Program Files\Netease\MuMuPlayer-12.0\shell\adb.exe
```

The setting is saved to `data/settings.json` and used for all future captures.

### Which emulator (multiple instances)

**Settings → ADB Configuration → Device.** Leave it on **Auto-detect** — the tool
picks the emulator that has a live game connection on port 30101. Only choose a
specific device if auto-detect grabs the wrong one. A dropped/kicked game session
(the "logged in on another device" dialog) has no port-30101 connection, so
auto-detect skips it.

### Troubleshooting: empty captures / "No ADB device detected"

- **`adb devices` is empty after an emulator restart.** The adb server drops its
  TCP connections when MuMu restarts and doesn't always reconnect. Fix:
  ```
  <adb.exe> kill-server
  <adb.exe> connect 127.0.0.1:16384
  ```
  (16384 is MuMu instance 1; instance 2 is usually 16416, +32 per instance — check
  MuMu's settings). Then reload the Settings page.
- **Capture runs but the pcap is ~24 bytes (0 packets).** tcpdump filters
  `tcp port 30101` and caught nothing — either the wrong emulator was targeted
  (see above), or the game wasn't sending traffic during the window. Keep the
  target screen open and scrolling for the whole capture.
- **Game only shows connections on `:443` (TLS), never `:30101`.** That game
  session is disconnected/kicked — relaunch the game app (not just the emulator)
  and get fully back in-world before capturing.

---

## Capturing data

1. Make sure your MuMu emulator is running and the game is open
2. Go to the **Dashboard** and click **Start Capture** — tcpdump starts on the device
3. Navigate to whatever ranking, score, or profile screens you care about in-game and
   scroll through all entries
4. Click **Stop** — the pcap is pulled from the device and processed automatically

Processing scans the capture for **every** known protocol. For each one found it writes:

- a per-session history file `data/{session-id}_{protocol-id}.json` (used by **Compare**), and
- a merged "latest" file `data/latest/{wire-protocol-id}.json` holding the current state of
  every category of that protocol (e.g. all 8 King of Icefield stage tabs live in
  `data/latest/12803.json`), updated in place — a capture only touches the categories it saw.

Session files are named `capture-{YYYYMMDD-HHMMSS}`.

### From the command line

```bash
python -m capture --duration 60          # capture 60s, then process
python -m capture --reprocess X.pcap      # re-run processing on an existing pcap
```

### On a schedule

Go to **Schedule** to run a fixed-duration capture automatically every N minutes / hours /
days. The emulator must be running with the relevant screens open — a scheduled run only
records whatever traffic is flowing at the time. An enabled schedule survives a restart
(`data/schedule.json`).

---

## Discovering new event protocols

The game uses different protocol IDs for each event type. Built-in protocols:

| Protocol ID | Data |
|-------------|------|
| 5404 | Alliance Power Rankings |
| 20479 | Labyrinth Rankings |
| 1029 | Member Profiles (your alliance) |
| 1023 | Profile Lookup (players outside your alliance — name resolution) |

For new events (SVS prep score, King of Icefield score, etc.):

1. Run a capture while navigating to the event's score screen
2. Open the **Discovery report** for that session
3. Look for unknown protocol IDs that appeared when you opened that screen — the hex preview shows player name strings, which helps confirm the right one
4. Click **Register** and give it a name (e.g. *King of Icefield Score*)
5. Future captures will automatically decode that protocol

---

## Event schedule

Open the **Events** screen in-game during a capture and the **Events** page shows the
decoded calendar (protocol 9901) — activity id, start/end (UTC, matching the in-game
calendar), phase count, status. The game doesn't transmit event *names*, so type them into
the Name column; they're saved to `data/activity_names.json` and reused on every future
capture.

Other timestamps in the app (capture times, next scheduled run) are shown in the server's
local time.

---

## Calendar updates

The **Calendar** page turns each capture's event schedule into an observed-schedule
snapshot — activity name (from `data/activity_names.json`), UTC window, and the computed
**rotation day** (rot1 grid anchored in `data/rotation.json`, default `2026-08-24`, 28-day
cycle). It's written to `data/calendar_update.md` (+ `.json`) on every capture.

Workflow: capture daily → copy `data/calendar_update.md` into the *Whiteout Survival -
Calendar* project's Claude → it reconciles that project's `data/events.json` (adds new
events, confirms rotation windows, flags drift). wos-analytics never touches `events.json`
itself.

---

## State directory

The **States** page lists every state seen on the zoomed-out World Map (protocol 10920):
state number, name, President, Leading Emblems, founding date. It **accumulates** into
`data/states.json` — each capture merges the states it panned over and leaves the rest, so
you only need to scan new areas of the map going forward.

---

## Canyon Clash

The **Canyon Clash** page shows the last captured bracket snapshot (protocol 15937) —
participant counts, combatants-submitted counts, and the other slots' power, per group of
3. It's **latest-only** (`data/canyon_clash.json`), not accumulated: each capture replaces
it with whatever the bracket looked like at capture time. "You" is identified via the
**Alliance rid** field under Settings (set it once — it's how the app tells you apart from
opponents even after their names resolve, since every team carries a rid once revealed).
The other slots aren't necessarily foreign alliances — a state can seat more than one of
its own Legions in the same bracket.

After a battle the snapshot also carries the result: each team's final points and rank,
your own Personal Merit score, a per-legion breakdown (protocol 15941 — points, participant
count, the map tiles each legion holds at battle end, plus unlabelled stats), and the full
**Personal Merit Ranking** (protocol 15940 — every combatant across all legions, with
Merit / Defeated Squads / Defeats / Assists, all confirmed against the in-game tooltips).
The "Point Details" building-type counts (Frozen Citadel / Fortress / Bastion / Ruins /
Stronghold) are reconstructed from the tile list against the wostools community tile map —
Citadel/Fortress/Bastion come out exact, the Ruins/Stronghold split is within ~1 tile.

---

## Battle History

The **Battle History** page is an accumulating archive of event battles — SVS,
Canyon Clash, Alliance Mobilization. Every capture of a matchup or a result adds
to or updates a battle record (`data/battle_history.json`, one row per
`{event}-{date}`). Open a battle for its details and a free-text **intel / notes**
box — opponent-state analysis, top alliances, notable players — that's yours to
edit and is never overwritten by a re-decode.

---

## SVS

The **SVS** page shows the current State-vs-State matchup and phase schedule
(protocol 13052 — the push sent when the match goes live), plus the
Preparation-phase Personal **and** Alliance Point Rankings (protocol 13041 —
the request's tag 0 picks the board) and your alliance's prep total + rank
(protocol 13040). **Latest-only** (`data/svs.json`), but fields merge — a
prep-ranking capture keeps the matchup and vice versa. The Alliance ranking is
also written as an Alliance dataset so the **SVS Preparation Calculator** can
join it against Alliance Power. Battle-phase ranking isn't decoded yet.

---

## Arena of Glory

The **Arena** page shows the last captured Arena of Glory ranking (protocol
8451) — a cross-state PvP bracket (several states share one board), with each
player's Arena Points and hero power. **Latest-only** (`data/arena.json`).
Names resolve from the profile cache (the board fires a `1023` lookup per
player).

The **Lineups** page decodes the per-player Defensive Lineup (protocol 8457) —
which 5 heroes a player defends with, plus levels, skill levels and gear
(set + levels). Hero ids aren't named on the wire; the id → name map is derived
from `research/heroes.json` if present (each skill icon is
`hero_skill_icon_<hero_id*10+n>.png`), with `data/hero_names.json` for user
overrides via the inline editor. Gear enchant values and star grades aren't
fully decoded. Lineups accumulate in `data/hero_lineups.json`, keyed by player id.

---

## Alliance Mobilization

The **Alliance Mobilization** page shows the last captured event Leaderboard
(protocols 10159 / 10160 / 10161) — the top ~20 alliances by Alliance Points and
the top ~60 players by Personal Points (with missions done/total), plus your own
alliance and personal rank. **Latest-only** (`data/alliance_mobilization.json`) —
open both Leaderboard tabs in-game and capture; points tick up live, so record
the capture time with the numbers. Alliance names/tags are scanned out of the
`5139` lookups that accompany the Leaderboard.

---

## Running the calculator

**Compare** joins any two per-session datasets on player ID and shows `(A / B) × 1000` —
e.g. Alliance Power vs event score, from different sessions.

**Calculators** are per-event point planners. Where a stage has a `capture_protocol_id`,
"Load my current scores" pulls your latest captured score for that stage from the merged
`data/latest/` files (set your in-game name under **⚙ Settings** first).

**State calculators** (new "State" category on the Calculators page) rank *alliances*
instead of players — pick a captured Alliance Power dataset, confirm which alliances to
include, then pick a second captured dataset (e.g. an SVS stage's alliance score) and get
`(Points ÷ Power) × 1000` per alliance — higher means scoring more than their power
suggests. Re-picking the second capture recalculates against
whichever alliances are still checked, so you can refresh mid-event without redoing the
alliance list. See `calculator/alliance_ranking.py`.

---

## Project structure

```
capture/        ADB wrapper and interface detection
pcap/           PCAP/PCAPNG parser and TCP stream reassembly
protocol/       Frame decoder, sproto decoder, protocol registry, discovery logger
  known/        Built-in decoders (power rankings, labyrinth, member profiles)
storage/        JSON snapshot store, player cache, settings
calculator/     Metric formula engine
web/            Flask app, routes, processing pipeline, HTML templates
data/           Runtime data (gitignored) — snapshots, cache, settings
events.json     All WOS event definitions (used by the event calculators)
config.py       Port, capture duration, known protocol IDs, defaults
run.py          Entry point
```

---

## Data storage

All data is stored locally under `data/` (gitignored):

| File | Contents |
|------|----------|
| `{session-id}_meta.json` | Session metadata (source, timestamp, protocols) |
| `{session-id}_{protocol-id}.json` | Decoded player records for a protocol (per capture) |
| `{session-id}_discovery.json` | All protocol IDs seen in the capture |
| `latest/{wire-protocol-id}.json` | Merged current state per wire protocol, all categories |
| `event_schedule.json` | Latest decoded Events calendar (protocol 9901) |
| `activity_names.json` | Your activity-id → event-name map for the Events page |
| `states.json` | Accumulated state directory (protocol 10920), keyed by state number |
| `chiefs.json` | Chief profiles seen via protocol 1010, keyed by player id |
| `alliance_rosters.json` | Per-alliance member lists (protocol 5123), keyed by alliance rid |
| `hero_lineups.json` | Scouted Arena defensive lineups (protocol 8457), keyed by player id |
| `hero_names.json` | Your editable hero id → name map for the Lineups page |
| `canyon_clash.json` | Latest Canyon Clash bracket snapshot (protocol 15937) |
| `alliance_mobilization.json` | Latest Alliance Mobilization Leaderboard (protocols 10159–10161) |
| `svs.json` | Latest SVS matchup + schedule (protocol 13052) |
| `arena.json` | Latest Arena of Glory ranking (protocol 8451) |
| `battle_history.json` | Accumulating archive of event battles + your intel notes |
| `rotation.json` | Rotation-cycle anchor (rot1 date + cycle length) |
| `calendar_update.md` / `.json` | Observed event schedule for the Calendar project's AI |
| `player_cache.json` | Persistent player name/value cache across sessions |
| `protocols.json` | User-registered protocol IDs |
| `settings.json` | App settings (ADB path, ADB device, player name) |
| `schedule.json` | Scheduled-capture config (interval, last run) |
