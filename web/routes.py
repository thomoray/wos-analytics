"""Flask routes."""
import json
import logging
import pathlib
import threading
import time
import unicodedata

from flask import Blueprint, jsonify, render_template, request, redirect, url_for

import config
from capture.adb_capture import ADBCapture
from capture import session as capture_session
from storage import directories
from storage import battle_history
from storage import settings as app_settings
from calculator.metrics import MetricsCalculator
from calculator.event_data import EVENT_CALCULATORS
from calculator.state_data import STATE_CALCULATORS
from calculator import alliance_ranking
from protocol.registry import registry, ProtocolConfig
from storage.snapshot import SnapshotStore
from storage.player_cache import PlayerCache
from storage.alliance_cache import AllianceCache
from web import scheduler

logger = logging.getLogger(__name__)
bp = Blueprint("main", __name__)

store = SnapshotStore()
calculator = MetricsCalculator()

# ------------------------------------------------------------------
# In-memory capture state (single-user local tool). This dict is display-only —
# capture_session._busy is the real "one capture at a time" gate.
# ------------------------------------------------------------------
_lock = threading.Lock()
_capture_state: dict = {
    "status": "idle",           # idle | capturing | processing | complete | error
    "session_id": None,
    "message": "",
    "result": None,
    "pcap_path": None,
}
_capture: ADBCapture | None = None


def _load_events() -> list[dict]:
    try:
        return json.loads(pathlib.Path(config.EVENTS_FILE).read_text())
    except Exception:
        return []


# ------------------------------------------------------------------
# Dashboard
# ------------------------------------------------------------------

@bp.route("/")
def index():
    sessions = store.list_sessions()[:10]
    with _lock:
        state = dict(_capture_state)
    adb_ok = ADBCapture().check_adb_connection()
    profile_count = len(PlayerCache().get_all())
    return render_template(
        "index.html",
        sessions=sessions,
        state=state,
        adb_ok=adb_ok,
        profile_count=profile_count,
        schedule=scheduler.load_config(),
        next_run=scheduler.next_run_time(),
    )


# ------------------------------------------------------------------
# Events API
# ------------------------------------------------------------------

@bp.route("/api/events")
def api_events():
    return jsonify(_load_events())


# ------------------------------------------------------------------
# Capture lifecycle
# ------------------------------------------------------------------

@bp.route("/capture/start", methods=["POST"])
def capture_start():
    # One capture at a time across the web UI, the scheduler, and the CLI.
    if not capture_session.try_acquire():
        return jsonify({"error": "A capture is already running"}), 409

    session_id = capture_session.new_session_id()
    pcap_path = pathlib.Path(config.DATA_DIR) / f"{session_id}.pcap"

    with _lock:
        _capture_state.update({
            "status": "capturing",
            "session_id": session_id,
            "message": "Starting ADB capture...",
            "result": None,
            "pcap_path": str(pcap_path),
        })

    def _do_capture():
        global _capture
        cap = ADBCapture()
        _capture = cap
        try:
            cap.root()
            iface = cap.detect_interface()
            with _lock:
                _capture_state["message"] = f"Capturing on interface {iface}..."
            cap.start_capture(iface)
        except Exception as exc:
            logger.error("Capture start error: %s", exc)
            _capture = None
            with _lock:
                _capture_state["status"] = "error"
                _capture_state["message"] = f"Capture failed to start: {exc}"
            capture_session.release()

    threading.Thread(target=_do_capture, daemon=True).start()
    return jsonify({"session_id": session_id, "status": "capturing"})


@bp.route("/capture/stop", methods=["POST"])
def capture_stop():
    with _lock:
        if _capture_state["status"] != "capturing":
            return jsonify({"error": "No capture running"}), 400
        state_copy = dict(_capture_state)
        _capture_state["status"] = "processing"
        _capture_state["message"] = "Stopping tcpdump and pulling pcap..."

    def _do_stop():
        global _capture
        cap = _capture
        session_id = state_copy["session_id"]
        pcap_path = state_copy["pcap_path"]

        try:
            with _lock:
                _capture_state["message"] = "Stopping tcpdump, pulling pcap, processing..."
            result = capture_session.stop_and_process(
                cap, session_id, pcap_path, source="manual"
            )
            with _lock:
                _capture_state["status"] = "complete"
                _capture_state["message"] = (
                    f"Done — {result['total_frames']} frames, "
                    f"{len(result['protocols_decoded'])} protocols decoded"
                )
                _capture_state["result"] = result
        except Exception as exc:
            logger.error("Stop/process error: %s", exc)
            with _lock:
                _capture_state["status"] = "error"
                _capture_state["message"] = str(exc)
            if cap:
                cap.cancel()
        finally:
            _capture = None
            capture_session.release()

    threading.Thread(target=_do_stop, daemon=True).start()
    return jsonify({"status": "processing"})


@bp.route("/capture/status")
def capture_status():
    with _lock:
        state = dict(_capture_state)
    state["busy"] = capture_session.is_busy()
    return jsonify(state)


# ------------------------------------------------------------------
# History
# ------------------------------------------------------------------

@bp.route("/history")
def history():
    sessions = store.list_sessions()
    return render_template("history.html", sessions=sessions)


# ------------------------------------------------------------------
# Discovery report
# ------------------------------------------------------------------

@bp.route("/discovery/<session_id>")
def discovery(session_id):
    report = store.load_discovery(session_id)
    meta = store.load_meta(session_id)
    if report is None:
        return "Discovery report not found", 404
    registered = {str(p.protocol_id): p.name for p in registry.list_registered()}
    return render_template(
        "discovery.html",
        report=report,
        meta=meta,
        registered=registered,
        session_id=session_id,
    )


# ------------------------------------------------------------------
# Dataset viewer — browse a single decoded protocol dataset as a plain
# ranked table, without the Calculator's requirement of a second dataset
# to divide against.
# ------------------------------------------------------------------

@bp.route("/datasets")
def datasets():
    all_datasets = store.get_all_datasets()
    sessions = store.list_sessions()
    return render_template("datasets.html", datasets=all_datasets, sessions=sessions)


@bp.route("/dataset/<session_id>/<int:protocol_id>")
def dataset_view(session_id, protocol_id):
    dataset = store.load_dataset(session_id, protocol_id)
    if dataset is None:
        return "Dataset not found", 404

    cfg = registry.get_config(protocol_id)
    entity_label = cfg.entity_label if cfg else "Player"

    # Player and Alliance rids live in separate ID spaces with separate
    # caches — resolve from whichever one this protocol's ids actually are.
    entity_cache = AllianceCache() if entity_label == "Alliance" else PlayerCache()
    records = []
    for r in dataset.records:
        name = r.get("player_name") or ""
        if not name:
            cached = entity_cache.get_name(r["player_id"])
            if cached:
                name = cached
        records.append({**r, "player_name": name})

    meta = store.load_meta(session_id)
    q = request.args.get("q", "").strip()
    return render_template(
        "dataset_view.html",
        dataset=dataset,
        records=records,
        meta=meta,
        session_id=session_id,
        protocol_id=protocol_id,
        entity_label=entity_label,
        q=q,
    )


# ------------------------------------------------------------------
# Alliance browser — everything learned about alliances from Alliance
# Detail (5138) and Alliance Roster (5123) captures.
# ------------------------------------------------------------------

@bp.route("/alliances")
def alliances():
    entries = sorted(
        AllianceCache().get_all(),
        key=lambda e: e.get("values", {}).get("320201", {}).get("value", 0),
        reverse=True,
    )
    return render_template("alliances.html", entries=entries)


@bp.route("/alliance/<int:alliance_id>")
def alliance_detail(alliance_id):
    entry = AllianceCache().get(alliance_id)
    if entry is None:
        return "Alliance not found — view its detail page in-game while capturing to learn it", 404

    player_cache = PlayerCache()
    leader_rid = entry.get("leader_rid")
    leader_cached_name = player_cache.get_name(leader_rid) if leader_rid else None

    roster = directories.load_roster(alliance_id)
    members = []
    if roster:
        for m in roster["members"]:
            members.append({
                "rid": m["rid"],
                "rank": m.get("rank", 0),
                "name": player_cache.get_name(m["rid"]) or "",
            })
        members.sort(key=lambda m: (-m["rank"], m["name"].lower() or "~", m["rid"]))

    return render_template(
        "alliance_detail.html",
        entry=entry,
        alliance_id=alliance_id,
        leader_cached_name=leader_cached_name,
        members=members,
        roster_captured_at=roster["captured_at"] if roster else None,
    )


# ------------------------------------------------------------------
# Event schedule — the in-game Events calendar (protocol 9901). Activity
# names aren't on the wire, so they're kept in an editable map.
# ------------------------------------------------------------------

@bp.route("/events")
def events():
    from protocol.known.event_schedule import load_names, activity_status

    data = store.load_event_schedule()
    names = load_names()
    now = time.time()
    rows = []
    if data:
        # One row per phase — a multi-phase activity (e.g. one running now plus
        # one scheduled later) shows up once per phase, mirroring the in-game
        # calendar, so its id appears more than once.
        for a in data.get("activities", []):
            phases = a.get("phases") or [[a.get("start"), a.get("end")]]
            for i, phase in enumerate(phases, 1):
                start, end = (phase + [None, None])[:2]
                rows.append({
                    "activity_id": a["activity_id"],
                    "name": names.get(a["activity_id"], ""),
                    "phase": i,
                    "phase_count": len(phases),
                    "start": start,
                    "end": end,
                    "status": activity_status(now, start, end),
                })
        rows.sort(key=lambda r: (r["start"] or 0, r["activity_id"], r["phase"]))
    return render_template(
        "events.html",
        rows=rows,
        captured_at=data.get("captured_at") if data else None,
        session_id=data.get("session_id") if data else None,
    )


@bp.route("/calendar")
def calendar_update():
    """The observed-schedule snapshot for the Calendar app — copy into that
    project's Claude to reconcile data/events.json. Served from the markdown the
    pipeline writes on every capture; rebuilt only if it's stale."""
    from calsync.observe import UPDATE_MD, current_markdown

    return render_template("calendar_update.html", markdown=current_markdown(store), path=str(UPDATE_MD))


@bp.route("/events/name", methods=["POST"])
def events_name():
    from protocol.known.event_schedule import set_name

    d = request.get_json() or {}
    try:
        activity_id = int(d["activity_id"])
    except (KeyError, ValueError, TypeError):
        return jsonify({"error": "bad activity_id"}), 400
    set_name(activity_id, str(d.get("name", "")).strip())
    return jsonify({"status": "ok"})


# ------------------------------------------------------------------
# States — the world-map state directory (protocol 10920), accumulated
# across captures into data/states.json.
# ------------------------------------------------------------------

@bp.route("/states")
def states():
    rows = directories.load_states()
    rows.sort(key=lambda r: r.get("state", 0))
    return render_template("states.html", rows=rows)


# ------------------------------------------------------------------
# Chiefs — player profiles seen via protocol 1010, accumulated into
# data/chiefs.json.
# ------------------------------------------------------------------

# WOS power-breakdown slots (order the profile "power details" popup uses).
POWER_SLOTS = {
    "1": "Building", "2": "Tech", "4": "Hero", "5": "Chief Gear",
    "6": "Chief Charm", "7": "Troop", "8": "Pet", "9": "War Academy", "10": "Widget",
}


@bp.route("/chiefs")
def chiefs():
    rows = directories.load_chiefs()
    rows.sort(key=lambda r: -(r.get("power") or 0))
    return render_template("chiefs.html", rows=rows, power_slots=POWER_SLOTS)


# ------------------------------------------------------------------
# Canyon Clash — live bracket snapshot from protocol 15937. Latest-only,
# like the Events calendar: each capture replaces data/canyon_clash.json.
# ------------------------------------------------------------------

@bp.route("/svs")
def svs():
    data = store.load_svs()
    if data:
        data["your_alliance_rid"] = app_settings.get("alliance_rid") or 0
        if data.get("prep_ranking"):
            pc = PlayerCache()
            for r in data["prep_ranking"]:
                r["player_name"] = pc.get_name(r["player_id"]) or ""
        if data.get("prep_alliance_ranking"):
            ac = AllianceCache()
            for r in data["prep_alliance_ranking"]:
                e = ac.get(r["alliance_rid"])
                r["name"] = (e or {}).get("alliance_name") or ""
                r["tag"] = (e or {}).get("tag") or ""
    return render_template("svs.html", data=data)


@bp.route("/arena")
def arena():
    data = store.load_arena()
    if data:
        pc = PlayerCache()
        for r in data["ranking"]:
            r["player_name"] = pc.get_name(r["player_id"]) or ""
    return render_template("arena.html", data=data)


@bp.route("/lineups")
def lineups():
    from protocol.known.hero_lineup import load_hero_names

    pc = PlayerCache()
    hero_names = load_hero_names()
    rows = sorted(directories.load_lineups(), key=lambda r: r.get("captured_at", 0), reverse=True)
    for r in rows:
        r["player_name"] = pc.get_name(r["player_id"]) or ""
        for h in r["heroes"]:
            h["hero_name"] = hero_names.get(h["hero_id"], "")
    # Only offer the name editor for hero ids we've scouted but can't name
    # (research/heroes.json is the source for everything else) — normally empty.
    unnamed = sorted({h["hero_id"] for r in rows for h in r["heroes"]}
                     - set(hero_names))
    return render_template("lineups.html", rows=rows, unnamed_ids=unnamed)


@bp.route("/lineups/hero-name", methods=["POST"])
def lineups_hero_name():
    from protocol.known.hero_lineup import set_hero_name

    try:
        hero_id = int(request.form["hero_id"])
    except (KeyError, ValueError):
        return "bad hero_id", 400
    set_hero_name(hero_id, request.form.get("name", "").strip())
    return redirect(url_for("main.lineups"))


# ------------------------------------------------------------------
# Battle history — accumulating archive of event battles (SVS, Canyon
# Clash, Alliance Mobilization) with editable per-battle intel notes.
# ------------------------------------------------------------------

@bp.route("/battles")
def battles():
    return render_template("battles.html", battles=battle_history.load_battles())


@bp.route("/battles/<battle_id>", methods=["GET", "POST"])
def battle_detail(battle_id):
    if request.method == "POST":
        if not battle_history.set_notes(battle_id, request.form.get("notes", "").strip()):
            return "Battle not found", 404
        return redirect(url_for("main.battle_detail", battle_id=battle_id))
    battle = battle_history.get_battle(battle_id)
    if battle is None:
        return "Battle not found", 404
    return render_template("battle_detail.html", b=battle)


@bp.route("/alliance-mobilization")
def alliance_mobilization():
    data = store.load_alliance_mobilization()
    if data:
        data["your_alliance_rid"] = app_settings.get("alliance_rid") or 0
        alliance_cache = AllianceCache()
        player_cache = PlayerCache()
        for row in data.get("alliance_ranking", []):
            if not row.get("name"):
                entry = alliance_cache.get(row["alliance_rid"]) if row.get("alliance_rid") else None
                row["name"] = (entry or {}).get("alliance_name") or ""
                row["tag"] = row.get("tag") or (entry or {}).get("tag") or ""
        for row in data.get("personal_ranking", []):
            row["player_name"] = player_cache.get_name(row["player_id"]) or ""
    return render_template("alliance_mobilization.html", data=data)


@bp.route("/canyon-clash")
def canyon_clash():
    data = store.load_canyon_clash()
    if data:
        alliance_cache = AllianceCache()

        def _label(team):
            rid = team.get("alliance_rid")
            entry = alliance_cache.get(rid) if rid else None
            team["alliance_name"] = (entry or {}).get("alliance_name") or ""
            team["alliance_tag"] = (entry or {}).get("tag") or ""

        for group in ("participants", "combatants"):
            for team in data.get(group, []):
                _label(team)
        for legion in data.get("legions", []):
            _label(legion)

        merit = data.get("merit_ranking", [])
        if merit:
            player_cache = PlayerCache()
            for row in merit:
                _label(row)
                row["player_name"] = player_cache.get_name(row["player_id"]) or ""

    stat_keys = sorted(
        {k for legion in (data or {}).get("legions", []) for k in legion["stats"]},
        key=int,
    )
    return render_template("canyon_clash.html", data=data, stat_keys=stat_keys)


# ------------------------------------------------------------------
# Event point calculators — per-event stage calculators built from a
# community spreadsheet, grouped by category (events.json is the source
# of truth for Solo vs Alliance, not any assumption baked into the data).
# ------------------------------------------------------------------

def _event_category(event_id: str) -> str:
    events = _load_events()
    match = next((e for e in events if e["id"] == event_id), None)
    return match["category"] if match else "Other"


@bp.route("/calculators")
def calculators():
    grouped: dict[str, list[dict]] = {}
    for calc in EVENT_CALCULATORS:
        category = _event_category(calc["event_id"])
        grouped.setdefault(category, []).append({**calc, "kind": "event"})
    for calc in STATE_CALCULATORS:
        grouped.setdefault("State", []).append({**calc, "kind": "state"})
    return render_template("calculators.html", grouped=grouped)


# ------------------------------------------------------------------
# State calculators — alliance-level A/B rankings (e.g. SVS Preparation:
# Alliance Power ÷ Preparation Stage points). See calculator/alliance_ranking.py.
# ------------------------------------------------------------------

@bp.route("/state-calculator/<calc_id>")
def state_calculator_view(calc_id):
    calc = next((c for c in STATE_CALCULATORS if c["id"] == calc_id), None)
    if calc is None:
        return "Calculator not found", 404
    datasets = alliance_ranking.list_alliance_datasets(store)
    return render_template("state_calculator.html", calc=calc, datasets=datasets)


def _int_arg(args, name):
    try:
        return int(args.get(name, ""))
    except (TypeError, ValueError):
        return None


@bp.route("/api/state-calculator/alliances")
def api_state_calculator_alliances():
    session_id = request.args.get("session_id", "").strip()
    protocol_id = _int_arg(request.args, "protocol_id")
    if not session_id or protocol_id is None:
        return jsonify({"error": "session_id and protocol_id are required"}), 400

    dataset = store.load_dataset(session_id, protocol_id)
    if dataset is None:
        return jsonify({"error": "Dataset not found"}), 404

    alliances = alliance_ranking.enrich_alliances(dataset, AllianceCache())
    return jsonify({
        "protocol_name": dataset.protocol_name,
        "captured_at": dataset.captured_at,
        "alliances": alliances,
    })


@bp.route("/api/state-calculator/score")
def api_state_calculator_score():
    args = request.args
    power = store.load_dataset(args.get("power_session", "").strip(), _int_arg(args, "power_protocol"))
    points = store.load_dataset(args.get("points_session", "").strip(), _int_arg(args, "points_protocol"))
    if power is None or points is None:
        return jsonify({"error": "One or both captures could not be loaded."}), 404

    include_raw = args.get("include", "").strip()
    try:
        include_ids = {int(x) for x in include_raw.split(",") if x} if include_raw else None
    except ValueError:
        return jsonify({"error": "bad include list"}), 400

    rows = alliance_ranking.compute_scores(power, points, AllianceCache(), include_ids)
    return jsonify({
        "power_protocol_name": power.protocol_name,
        "points_protocol_name": points.protocol_name,
        "rows": rows,
    })


def _normalize_name(name: str) -> str:
    """Fold accents/stylized Unicode (e.g. "Cookiê" -> "cookie") so a plainly
    typed display name still matches decorated in-game names."""
    stripped = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))
    return stripped.strip().lower()


def _calc_stages(calc: dict) -> list[dict]:
    """Flatten an event calculator's stages regardless of whether it uses
    the plain `stages` shape or the `variants` (e.g. Hall of Chief) shape."""
    if calc.get("variants"):
        return [s for v in calc["variants"] for s in v["stages"]]
    return calc.get("stages", [])


def _latest_categories(protocol_ids) -> dict:
    """{protocol_id: LatestCategory} for the given ids, reading each underlying
    per-wire-protocol file only once (KOI's 8 stage ids share one file)."""
    by_wire: dict[int, set] = {}
    for pid in protocol_ids:
        by_wire.setdefault(registry.wire_protocol_id(pid), set()).add(pid)
    out = {}
    for wire_id, pids in by_wire.items():
        latest = store.load_latest(wire_id)
        if latest:
            out.update({pid: latest.categories[str(pid)]
                        for pid in pids if str(pid) in latest.categories})
    return out


@bp.route("/calculator/<event_id>")
def calculator_view(event_id):
    calc = next((c for c in EVENT_CALCULATORS if c["event_id"] == event_id), None)
    if calc is None:
        return "Calculator not found", 404
    category = _event_category(event_id)

    capture_pids = [s["capture_protocol_id"] for s in _calc_stages(calc) if s.get("capture_protocol_id")]
    has_capture_support = bool(capture_pids)
    latest_cats = list(_latest_categories(capture_pids).values())
    capture_available = bool(latest_cats)
    latest_capture_at = max((c.captured_at for c in latest_cats), default=None)

    return render_template(
        "calculator_view.html",
        calc=calc,
        category=category,
        has_capture_support=has_capture_support,
        capture_available=capture_available,
        latest_capture_at=latest_capture_at,
    )


@bp.route("/calculator/<event_id>/current-score")
def calculator_current_score(event_id):
    """Look up the configured player's most recently captured score for each
    stage of this event that has a capture_protocol_id, from the merged
    per-wire-protocol "latest" files."""
    calc = next((c for c in EVENT_CALCULATORS if c["event_id"] == event_id), None)
    if calc is None:
        return jsonify({"error": "Calculator not found"}), 404

    player_name = app_settings.get("player_name") or ""
    if not player_name:
        return jsonify({"error": "Set your display name under Settings first."}), 400

    cache = PlayerCache()
    target = _normalize_name(player_name)
    rid = next(
        (int(e["player_id"]) for e in cache.get_all()
         if _normalize_name(e.get("player_name", "")) == target),
        None,
    )
    if rid is None:
        return jsonify({"error": f'"{player_name}" not found in the player cache yet.'}), 404

    stages = _calc_stages(calc)
    cats = _latest_categories(s["capture_protocol_id"] for s in stages if s.get("capture_protocol_id"))
    scores = {}
    as_of = None
    for stage in stages:
        cat = cats.get(stage.get("capture_protocol_id"))
        if cat is None:
            continue
        rec = next((r for r in cat.records if r["player_id"] == rid), None)
        if rec:
            scores[stage["name"]] = rec["value"]
            as_of = max(as_of or 0, cat.captured_at)

    return jsonify({"player_name": player_name, "rid": rid, "scores": scores, "as_of": as_of})


# ------------------------------------------------------------------
# Results / calculator
# ------------------------------------------------------------------

@bp.route("/results")
def results():
    datasets = store.get_all_datasets()
    sessions = store.list_sessions()

    # Get selected datasets from query params
    session_a = request.args.get("session_a")
    proto_a = request.args.get("proto_a")
    session_b = request.args.get("session_b")
    proto_b = request.args.get("proto_b")

    metrics = None
    dataset_a = dataset_b = None
    error = None

    if session_a and proto_a and session_b and proto_b:
        try:
            dataset_a = store.load_dataset(session_a, int(proto_a))
            dataset_b = store.load_dataset(session_b, int(proto_b))
            if dataset_a and dataset_b:
                metric_list = calculator.calculate(dataset_a, dataset_b)
                metrics = calculator.to_dicts(metric_list)
            else:
                error = "One or both selected datasets could not be loaded."
        except Exception as exc:
            error = str(exc)

    return render_template(
        "results.html",
        datasets=datasets,
        sessions=sessions,
        session_a=session_a,
        proto_a=proto_a,
        session_b=session_b,
        proto_b=proto_b,
        dataset_a=dataset_a,
        dataset_b=dataset_b,
        metrics=metrics,
        error=error,
    )


@bp.route("/api/metrics")
def api_metrics():
    session_a = request.args.get("session_a")
    proto_a = request.args.get("proto_a")
    session_b = request.args.get("session_b")
    proto_b = request.args.get("proto_b")

    if not all([session_a, proto_a, session_b, proto_b]):
        return jsonify({"error": "Missing parameters"}), 400

    dataset_a = store.load_dataset(session_a, int(proto_a))
    dataset_b = store.load_dataset(session_b, int(proto_b))
    if not dataset_a or not dataset_b:
        return jsonify({"error": "Dataset not found"}), 404

    metric_list = calculator.calculate(dataset_a, dataset_b)
    return jsonify(calculator.to_dicts(metric_list))


# ------------------------------------------------------------------
# Protocol registry management
# ------------------------------------------------------------------

@bp.route("/protocols")
def protocols():
    registered = registry.list_registered()
    builtin_ids = {p.protocol_id for p in config.KNOWN_PROTOCOLS}
    return render_template("protocols.html", protocols=registered, builtin_ids=builtin_ids)


@bp.route("/protocols/register", methods=["POST"])
def protocols_register():
    """Register a new protocol, or edit an existing user-registered one.

    Built-in protocols (seeded from config.KNOWN_PROTOCOLS) can't be edited
    here — edits to them wouldn't survive a restart anyway, since
    ProtocolRegistry.load_from_file() never overrides a built-in entry.
    """
    data = request.get_json() or {}
    try:
        protocol_id = int(data["protocol_id"])
        name = str(data["name"]).strip()
        value_field = str(data.get("value_field", "value")).strip() or "value"
    except (KeyError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400

    builtin_ids = {p.protocol_id for p in config.KNOWN_PROTOCOLS}
    if protocol_id in builtin_ids:
        return jsonify({"error": "Built-in protocols can't be edited here."}), 400

    # Preserve an existing decoder_class/event on edit unless the caller supplies one.
    existing = registry.get_config(protocol_id)
    if "decoder_class" in data:
        decoder_class = str(data["decoder_class"]).strip() or None
    else:
        decoder_class = existing.decoder_class if existing else None

    if "event" in data:
        event = str(data["event"]).strip() or None
    else:
        event = existing.event if existing else None

    cfg = ProtocolConfig(
        protocol_id=protocol_id,
        name=name,
        value_field=value_field,
        decoder_class=decoder_class,
        event=event,
    )
    registry.register(cfg)
    registry.save_to_file(config.PROTOCOLS_FILE)
    return jsonify({"status": "registered", "protocol_id": protocol_id})


@bp.route("/protocols/<int:protocol_id>", methods=["DELETE"])
def protocols_delete(protocol_id):
    """Remove a user-registered protocol. Built-ins can't be removed."""
    builtin_ids = {p.protocol_id for p in config.KNOWN_PROTOCOLS}
    if protocol_id in builtin_ids:
        return jsonify({"error": "Built-in protocols can't be removed."}), 400
    if registry.get_config(protocol_id) is None:
        return jsonify({"error": "Protocol not found"}), 404

    registry.unregister(protocol_id)
    registry.save_to_file(config.PROTOCOLS_FILE)
    return jsonify({"status": "removed", "protocol_id": protocol_id})


# ------------------------------------------------------------------
# Schedule — recurring automatic capture + process
# ------------------------------------------------------------------

@bp.route("/schedule", methods=["GET"])
def schedule_view():
    return render_template(
        "schedule.html",
        schedule=scheduler.load_config(),
        next_run=scheduler.next_run_time(),
        busy=capture_session.is_busy(),
    )


@bp.route("/schedule", methods=["POST"])
def schedule_save():
    f = request.form
    try:
        cfg = scheduler.ScheduleConfig(
            enabled=f.get("enabled") == "on",
            interval_value=max(1, int(f.get("interval_value", 6))),
            interval_unit=f.get("interval_unit", "hours"),
            duration_seconds=min(1800, max(10, int(f.get("duration_seconds", 120)))),
        )
    except (TypeError, ValueError):
        return "Invalid schedule settings", 400
    if cfg.interval_unit not in scheduler.INTERVAL_UNITS:
        return "Invalid interval unit", 400

    prev = scheduler.load_config()
    cfg.last_run, cfg.last_result = prev.last_run, prev.last_result
    scheduler.update_schedule(cfg)
    return redirect(url_for("main.schedule_view"))


@bp.route("/schedule/run-now", methods=["POST"])
def schedule_run_now():
    if capture_session.is_busy():
        return jsonify({"error": "A capture is already running"}), 409
    scheduler.run_now()
    return jsonify({"status": "started"})


# ------------------------------------------------------------------
# Settings
# ------------------------------------------------------------------

@bp.route("/settings", methods=["GET", "POST"])
def settings():
    saved = False
    if request.method == "POST":
        updates = {}
        if "adb_path" in request.form:
            updates["adb_path"] = request.form.get("adb_path", "").strip() or config.ADB_PATH
        if "adb_serial" in request.form:
            updates["adb_serial"] = request.form.get("adb_serial", "").strip()
        if "player_name" in request.form:
            updates["player_name"] = request.form.get("player_name", "").strip()
        if "alliance_rid" in request.form:
            raw = request.form.get("alliance_rid", "").strip()
            try:
                updates["alliance_rid"] = int(raw) if raw else 0
            except ValueError:
                return "Invalid alliance rid", 400
        if updates:
            app_settings.save(updates)
        saved = True

    current = app_settings.all_settings()
    try:
        adb_devices = ADBCapture.list_devices(adb_path=current.get("adb_path"))
    except Exception:
        adb_devices = []
    return render_template(
        "settings.html", settings=current, adb_ok=bool(adb_devices),
        adb_devices=adb_devices, saved=saved,
    )
