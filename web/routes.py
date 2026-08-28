"""Flask routes."""
import json
import logging
import pathlib
import threading
import time
import unicodedata
from datetime import datetime

from flask import Blueprint, jsonify, render_template, request, redirect, url_for

import config
from capture.adb_capture import ADBCapture
from storage import settings as app_settings
from calculator.metrics import MetricsCalculator
from calculator.event_data import EVENT_CALCULATORS
from protocol.registry import registry, ProtocolConfig
from storage.snapshot import SnapshotStore
from storage.player_cache import PlayerCache
from storage.alliance_cache import AllianceCache

logger = logging.getLogger(__name__)
bp = Blueprint("main", __name__)

store = SnapshotStore()
calculator = MetricsCalculator()

# Sentinel event_id for the dedicated "capture player profiles" flow — not a
# real game event, so it's exempt from the profiles-first gate below.
MEMBER_PROFILES_EVENT_ID = "member-profiles"

# ------------------------------------------------------------------
# In-memory capture state (single-user local tool)
# ------------------------------------------------------------------
_lock = threading.Lock()
_capture_state: dict = {
    "status": "idle",           # idle | capturing | processing | complete | error
    "session_id": None,
    "event_id": None,
    "event_name": None,
    "phase": None,
    "message": "",
    "result": None,
    "pcap_path": None,
}
_capture: ADBCapture | None = None
_capture_thread: threading.Thread | None = None


def _load_events() -> list[dict]:
    try:
        return json.loads(pathlib.Path(config.EVENTS_FILE).read_text())
    except Exception:
        return []


def _make_session_id(event_id: str) -> str:
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    return f"{event_id}-{ts}"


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
        member_profiles_event_id=MEMBER_PROFILES_EVENT_ID,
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
    global _capture, _capture_thread

    with _lock:
        if _capture_state["status"] == "capturing":
            return jsonify({"error": "Capture already running"}), 400

    data = request.get_json() or {}
    event_id = data.get("event_id", "unknown")
    phase = data.get("phase") or None

    if event_id != MEMBER_PROFILES_EVENT_ID and not PlayerCache().get_all():
        return jsonify({
            "error": (
                "No player profiles captured yet. Run a Player Profiles capture "
                "first (tap into a few players' profile cards in-game) so names "
                "can be resolved for ranking captures."
            )
        }), 400

    if event_id == MEMBER_PROFILES_EVENT_ID:
        event_name = "Member Profiles"
    else:
        # Resolve event name from events.json
        events = _load_events()
        event_name = next((e["name"] for e in events if e["id"] == event_id), event_id)

    session_id = _make_session_id(event_id)
    pcap_path = pathlib.Path(config.DATA_DIR) / f"{session_id}.pcap"

    with _lock:
        _capture_state.update({
            "status": "capturing",
            "session_id": session_id,
            "event_id": event_id,
            "event_name": event_name,
            "phase": phase,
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
            with _lock:
                _capture_state["status"] = "error"
                _capture_state["message"] = f"Capture failed to start: {exc}"
            logger.error("Capture start error: %s", exc)

    _capture_thread = threading.Thread(target=_do_capture, daemon=True)
    _capture_thread.start()

    return jsonify({"session_id": session_id, "status": "capturing"})


@bp.route("/capture/stop", methods=["POST"])
def capture_stop():
    global _capture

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
            cap.stop_capture()
            cap.pull_pcap(pcap_path)

            with _lock:
                _capture_state["message"] = "Processing PCAP..."

            from web.pipeline import process_capture
            result = process_capture(
                session_id=session_id,
                pcap_path=pcap_path,
                event_id=state_copy["event_id"],
                event_name=state_copy["event_name"],
                phase=state_copy["phase"],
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

    threading.Thread(target=_do_stop, daemon=True).start()
    return jsonify({"status": "processing"})


@bp.route("/capture/status")
def capture_status():
    with _lock:
        return jsonify(dict(_capture_state))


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

    return render_template(
        "alliance_detail.html",
        entry=entry,
        alliance_id=alliance_id,
        leader_cached_name=leader_cached_name,
    )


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
        grouped.setdefault(category, []).append(calc)
    return render_template("calculators.html", grouped=grouped)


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


@bp.route("/calculator/<event_id>")
def calculator_view(event_id):
    calc = next((c for c in EVENT_CALCULATORS if c["event_id"] == event_id), None)
    if calc is None:
        return "Calculator not found", 404
    category = _event_category(event_id)

    has_capture_support = any(s.get("capture_protocol_id") for s in _calc_stages(calc))
    matching_sessions = []
    if has_capture_support:
        matching_sessions = [s for s in store.list_sessions() if s.event_id == event_id]

    return render_template(
        "calculator_view.html",
        calc=calc,
        category=category,
        has_capture_support=has_capture_support,
        matching_sessions=matching_sessions,
    )


@bp.route("/calculator/<event_id>/current-score")
def calculator_current_score(event_id):
    """Look up the configured player's captured score for each stage of this
    event that has a capture_protocol_id, for one specific session."""
    calc = next((c for c in EVENT_CALCULATORS if c["event_id"] == event_id), None)
    if calc is None:
        return jsonify({"error": "Calculator not found"}), 404

    session_id = request.args.get("session_id", "").strip()
    if not session_id:
        return jsonify({"error": "session_id is required"}), 400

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

    scores = {}
    for stage in _calc_stages(calc):
        pid = stage.get("capture_protocol_id")
        if not pid:
            continue
        dataset = store.load_dataset(session_id, pid)
        if dataset is None:
            continue
        rec = next((r for r in dataset.records if r["player_id"] == rid), None)
        if rec:
            scores[stage["name"]] = rec["value"]

    return jsonify({"player_name": player_name, "rid": rid, "scores": scores})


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
# Settings
# ------------------------------------------------------------------

@bp.route("/settings", methods=["GET", "POST"])
def settings():
    saved = False
    if request.method == "POST":
        updates = {}
        if "adb_path" in request.form:
            updates["adb_path"] = request.form.get("adb_path", "").strip() or config.ADB_PATH
        if "player_name" in request.form:
            updates["player_name"] = request.form.get("player_name", "").strip()
        if updates:
            app_settings.save(updates)
        saved = True

    current = app_settings.all_settings()
    # Test current ADB path
    adb_ok = ADBCapture(adb_path=current.get("adb_path")).check_adb_connection()
    return render_template("settings.html", settings=current, adb_ok=adb_ok, saved=saved)
