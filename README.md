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

---

## Capturing data

1. Make sure your MuMu emulator is running and the game is open
2. Go to the **Dashboard** and select an event (e.g. *King of Icefield*) and phase
3. Click **Start Capture** — tcpdump starts on the device
4. Navigate to the ranking or score screen in-game and scroll through all entries
5. Click **Stop** — the pcap is pulled from the device and decoded automatically

Session files are named `{event-id}-{YYYYMMDDHHmmss}` (e.g. `king-of-icefield-20260828-143022`).

---

## Discovering new event protocols

The game uses different protocol IDs for each event type. Built-in protocols:

| Protocol ID | Data |
|-------------|------|
| 5404 | Alliance Power Rankings |
| 20479 | Labyrinth Rankings |
| 1029 | Member Profiles |

For new events (SVS prep score, King of Icefield score, etc.):

1. Run a capture while navigating to the event's score screen
2. Open the **Discovery report** for that session
3. Look for unknown protocol IDs that appeared when you opened that screen — the hex preview shows player name strings, which helps confirm the right one
4. Click **Register** and give it a name (e.g. *King of Icefield Score*)
5. Future captures will automatically decode that protocol

---

## Running the calculator

Go to **Calculator**, select:
- **Dataset A** — e.g. Alliance Power capture
- **Dataset B** — e.g. event score capture

The table shows each player's rank, both values, and the computed metric `(A / B) × 1000`. Power and score captures can be from different sessions — players are matched by their stable in-game ID.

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
events.json     All WOS event definitions (used to populate event selector)
config.py       Port, known protocol IDs, defaults
run.py          Entry point
```

---

## Data storage

All data is stored locally under `data/` (gitignored):

| File | Contents |
|------|----------|
| `{session-id}_meta.json` | Session metadata (event, phase, timestamp) |
| `{session-id}_{protocol-id}.json` | Decoded player records for a protocol |
| `{session-id}_discovery.json` | All protocol IDs seen in the capture |
| `player_cache.json` | Persistent player name/value cache across sessions |
| `protocols.json` | User-registered protocol IDs |
| `settings.json` | App settings (ADB path, etc.) |
