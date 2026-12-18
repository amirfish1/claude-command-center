"""Idea tickets (experimental, opt-in ``idea_tickets`` flag).

Every session the user starts from the CCC UI gets a WatchTower ticket after
its first reply, so the work has a handle that outlives any one session.

- CCC records ticket associations and session history. With takeover-capable
  WatchTower, supervision and normal ticket completion belong to WatchTower;
  the bridge only imports legacy ownership and mirrors presentation state.
- After the first reply, Jev (TypeSafe System One) labels the session an idea
  or a small bug. With no Jev key it falls back to an idea; the sidebar row
  menu moves it.
- Continuations and child sessions inherit their origin's ticket through
  the session graph. Comments are reserved for substantive progress.

State lives in ``~/.claude/command-center/idea-tickets.json``::

    {"schema": 2, "sessions": {root_sid: {"ref", "at"} | {"skip": reason}},
     "session_state": {sid: {"at", ...}},
     "tickets":  {ref: {"queue", "closed": bool}},
     "pending":  {sid: {"at"}},
     "archived_before_ticket": {sid: true}}

Schema one remains readable until an explicit migration, after all graph
writers have adopted the new schema. Migration is never a dashboard boot effect.

Only sessions recorded in ``pending`` at UI spawn time (``note_ui_spawn``,
called from the one place every spawn route tags its origin) get a NEW ticket
on their own. Older sessions can be selected from the row menu
(``file_ticket``), or explicitly backfilled when their launch is known to be
from the dashboard or a terminal.

Rows read it through ``idea_ticket_rows_map()`` (one mtime-cached file read
per list build, a dict lookup per row). Every ``wt`` call runs on a daemon
thread, never on a request or list path.
"""

from __future__ import annotations

import json
import hashlib
import os
import re
import subprocess
import threading
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

try:
    import fcntl
except ImportError:  # Windows: in-process lock only
    fcntl = None

from ccc_server import core as _core
from ccc_server import local_overrides as _local_overrides
from ccc_server.archive_preview import ticket_activity
from ccc_server.session_graph import codex_rollout_exec_meta

FLAG = "idea_tickets"
STATE_FILE_NAME = "idea-tickets.json"
QUEUES = {"idea": "IDEAS", "small_bug": "SMALL-BUGS"}
QUEUE_TYPES = {"IDEAS": "feature", "SMALL-BUGS": "bug"}
# Not a queue: moving a session here detaches it from its ticket.
OTHER = "OTHER"

JEV_API_URL = "https://api.typesafe.ai/v1/systemone"
JEV_MODEL = "jev-latest"
JEV_KEY_ENV = "JEV_API_KEY"
JEV_TIMEOUT_S = 8

_lock = threading.Lock()
_archive_lock = threading.Lock()
_inflight = set()
_queues_ready = set()
_state_read_lock = threading.Lock()
_state_cache = {"key": None, "data": None}
_flock_depth = threading.local()
_handoff_effect_locks = {}
_handoff_effect_locks_guard = threading.Lock()
# A claim older than this belongs to a filer that died mid-`wt take`.
CLAIM_STALE_S = 300

_FILED_RE = re.compile(r"^FILED:\s+(\S+)", re.M)
_EDITED_RE = re.compile(r"^EDITED:\s+(\S+)", re.M)
# Session-scoped env vars that would make `wt` record the server's own
# session as the ticket's submitter (and notify it on every change).
_SESSION_ENV_VARS = ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID")


def _enabled():
    try:
        return bool(_core._feature_flag(FLAG))
    except Exception:
        return False


def _state_path():
    return Path(_core.COMMAND_CENTER_STATE_DIR) / STATE_FILE_NAME


def _empty_state():
    return {"sessions": {}, "tickets": {}, "pending": {}}


def _graph():
    graph = getattr(_core, "_session_graph", None)
    if graph is None:
        from ccc_server.session_graph import _SessionGraph
        graph = _SessionGraph(_state_path().parent / "session-graph.json")
        graph.load()
    return graph


def _project_state(raw):
    """Compatibility projection; only roots are stored in idea-tickets.json."""
    if raw.get("schema") != 2:
        return raw
    graph = _graph()
    graph.sync_from_disk()
    # Activity writes share this file with lineage, but do not change ticket
    # inheritance. The graph revision covers both local and imported links
    # and ticket membership; object identity also invalidates a replaced graph.
    key = (id(raw), graph, graph.parent_revision())
    if _state_cache.get("projection_key") == key:
        return _state_cache["projection"]
    data = json.loads(json.dumps(raw))
    sessions = data["sessions"]
    links = graph.lineage_snapshot()
    members = graph.ticket_sessions()
    extras = data.get("session_state") or {}
    for sid in links:
        if sid not in members:
            continue
        if sid in sessions and not _auto_skip(sessions[sid]):
            continue
        chain, current = set(), sid
        while current not in chain:
            chain.add(current)
            entry = sessions.get(current) or {}
            if entry.get("ref"):
                link = links[sid]
                sessions[sid] = {**extras.get(sid, {}), "ref": entry["ref"],
                                 "kind": link["kind"], "from": link["parent"],
                                 "at": link.get("at") or extras.get(sid, {}).get("at") or entry.get("at", 0)}
                break
            if entry.get("skip") == "other":
                break
            current = (links.get(current) or {}).get("parent")
            if not current:
                break
    for ticket in data["tickets"].values():
        ticket["sessions"] = []
    def order(pair):
        sid, entry = pair
        seen = set()
        while sid in links and sid not in seen:
            seen.add(sid)
            sid = links[sid]["parent"]
        return (entry.get("at", 0), len(seen))
    for sid, entry in sorted(sessions.items(), key=order):
        ticket = data["tickets"].get(entry.get("ref"))
        if ticket is not None:
            ticket["sessions"].append(sid)
    _state_cache.update(projection_key=key, projection=data)
    return data


def load_state():
    """Read the ticket state once per file and lineage revision."""
    # The preview and full archive can both miss just after a restart or a
    # peer write. They share the same JSON parse and lineage projection, and
    # cannot observe another reader publishing a key ahead of its data.
    with _state_read_lock:
        path = _state_path()
        try:
            st = path.stat()
            key = (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_ctime_ns, st.st_size)
        except OSError:
            return _empty_state()
        if _state_cache["key"] == key and _state_cache["data"] is not None:
            return _project_state(_state_cache["data"])
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
        if not isinstance(data, dict):
            data = _empty_state()
        data.setdefault("sessions", {})
        data.setdefault("tickets", {})
        data.setdefault("pending", {})
        _state_cache.update(key=key, data=data)
        return _project_state(data)


def _invalidate_state_cache():
    with _state_read_lock:
        _state_cache["key"] = None


def _save_state(data):
    data = json.loads(json.dumps(data))
    if data.get("schema") == 2:
        _compact_state(data)
    path = _state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".json.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")
    tmp.replace(path)
    _invalidate_state_cache()


def _compact_state(data):
    graph = _graph()
    extras = data.setdefault("session_state", {})
    for sid, entry in list(data["sessions"].items()):
        origin = entry.get("from")
        if not entry.get("ref") or not origin:
            continue
        if entry.get("kind") == "continued":
            graph.add_continuation(origin, sid, entry.get("at", 0))
        elif graph.parent_of(sid) != origin:
            graph.add_historical_spawn(origin, sid, entry.get("at", 0))
        graph.note_ticket_session(sid)
        extras[sid] = {k: v for k, v in entry.items() if k not in ("ref", "kind", "from")}
        del data["sessions"][sid]
    if not graph.save():
        raise OSError("Could not persist ticket lineage to session graph")
    for ticket in data["tickets"].values():
        ticket.pop("sessions", None)


def migrate_lineage(*, writers_ready=False):
    """Explicit maintenance step, only after every graph writer is upgraded.

    Old workers rewrite the whole graph, dropping fields they don't know.
    The caller must verify their adoption before allowing this migration.
    """
    if not writers_ready:
        raise ValueError("Verify all session graph writers have adopted schema two first")
    with _file_lock():
        backup = _state_path().with_suffix(".pre-graph.json")
        if _state_path().exists() and not backup.exists():
            backup.write_bytes(_state_path().read_bytes())
        _mutate(lambda data: data.update(schema=2))


@contextmanager
def _file_lock():
    """Cross-process lock on the state file. The list build also runs in the
    archive-refresh subprocess, which sweeps the same pending sessions, so an
    in-process lock alone lets two processes overwrite each other's writes."""
    depth = getattr(_flock_depth, "n", 0)
    if fcntl is None or depth:
        _flock_depth.n = depth + 1
        try:
            yield
        finally:
            _flock_depth.n = depth
        return
    path = _state_path().with_suffix(".lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        _flock_depth.n = 1
        try:
            yield
        finally:
            _flock_depth.n = 0
            fcntl.flock(fh, fcntl.LOCK_UN)


def _mutate(fn):
    """Apply ``fn(state)`` under both locks and persist. Returns fn's result."""
    with _file_lock(), _lock:
        _invalidate_state_cache()  # another process may have written
        data = json.loads(json.dumps(load_state()))
        result = fn(data)
        _save_state(data)
        return result


@contextmanager
def handoff_effect_lock(ref):
    """Serialize legacy sends and ownership transfers across server processes.

    Keep this separate from the state lock: a delivery can take seconds, and
    the state writer must remain available while it is in flight.
    """
    token = hashlib.sha256(str(ref).encode("utf-8")).hexdigest()
    with _handoff_effect_locks_guard:
        local_lock = _handoff_effect_locks.setdefault(token, threading.RLock())
    with local_lock:
        target = _state_path().parent / "handoff-locks" / (token + ".lock")
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a") as fh:
            if fcntl is not None:
                fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                yield
            finally:
                if fcntl is not None:
                    fcntl.flock(fh, fcntl.LOCK_UN)


def _watchtower_owned(ref):
    _invalidate_state_cache()
    ticket = load_state()["tickets"].get(ref) or {}
    return (ticket.get("handoff") or {}).get("owner") == "watchtower"


def _claim(sid, *, over_skip=False):
    """Atomically reserve ``sid`` for filing. False when another thread or
    process already filed or is filing it."""
    def _try(d):
        entry = d["sessions"].get(sid)
        if isinstance(entry, dict):
            if entry.get("ref"):
                return False
            if entry.get("filing") and time.time() - int(entry.get("at") or 0) < CLAIM_STALE_S:
                return False
            if entry.get("skip") and not over_skip:
                return False
        d["sessions"][sid] = {"filing": os.getpid(), "at": int(time.time())}
        return True
    return _mutate(_try)


def ticket_for_session(sid):
    """``{"ref", "queue", "sessions"}`` for a ticketed session, else None."""
    data = load_state()
    entry = data["sessions"].get(str(sid or ""))
    ref = entry.get("ref") if isinstance(entry, dict) else None
    ticket = data["tickets"].get(ref) if ref else None
    if not ticket:
        return None
    return {
        "ref": ref,
        "queue": ticket.get("queue") or "",
        "sessions": list(ticket.get("sessions") or []),
        "closed": bool(ticket.get("closed")),
    }


def session_explicitly_archived(data, sid):
    return bool((data["sessions"].get(sid) or {}).get("explicitly_archived")
                or (data.get("archived_before_ticket") or {}).get(sid))


def idea_ticket_rows_map(*, data=None, moved_since=None):
    """Project ticket rows, optionally limited to moves on or after a cutoff."""
    if not _enabled():
        return {}
    data = load_state() if data is None else data
    out = {}
    for sid, entry in data["sessions"].items():
        ref = entry.get("ref") if isinstance(entry, dict) else None
        ticket = data["tickets"].get(ref) if ref else None
        if not ticket:
            continue
        if moved_since is not None and ticket_activity(entry) < moved_since:
            continue
        out[sid] = {
            "ref": ref,
            "queue": ticket.get("queue") or "",
            "sessions": len(ticket.get("sessions") or []),
            "closed": bool(ticket.get("closed")),
            "explicitly_archived": session_explicitly_archived(data, sid),
            "moved_at": entry.get("moved_at", 0),
            # A review applies only to this session's existing transcript.
            # The UI invalidates it when newer activity arrives.
            "ready_to_close_reviewed_at": entry.get("ready_to_close_reviewed_at", 0),
        }
        h = ticket.get("handoff")
        if isinstance(h, dict) and h.get("state"):
            out[sid]["handoff"] = {k: h.get(k) for k in
                                   ("state", "auto", "at", "question", "nudges", "session",
                                    "waiting_on", "owner", "supervision_state", "delivery_state",
                                    "sync_error")}
    # UI spawns still waiting for their first reply: no ticket yet, but the
    # row belongs in Ideas now rather than in Other.
    if moved_since is None or moved_since <= 0:
        for sid in (data.get("pending") or {}):
            if sid not in out:
                out[sid] = {"ref": "", "queue": "IDEAS", "sessions": 1,
                            "closed": False, "pending": True,
                            "explicitly_archived": session_explicitly_archived(data, sid)}
    return out


# ── wt plumbing ────────────────────────────────────────────────────────────

def _wt_env():
    env = dict(os.environ)
    for name in _SESSION_ENV_VARS:
        env.pop(name, None)
    return env


def _wt(args, *, cwd=None, timeout=30):
    """Run ``wt`` and return (returncode, stdout). (-1, "") when unavailable."""
    wt = _core._wt_cli_path()
    if not wt:
        return -1, ""
    run_cwd = cwd if cwd and os.path.isdir(cwd) else None
    try:
        proc = subprocess.run(
            [wt] + list(args), capture_output=True, text=True,
            timeout=timeout, cwd=run_cwd, env=_wt_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return -1, ""
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def _ensure_queue(queue):
    # Idea queues are records, not work: drain stays off so no worker claims
    # a ticket. `wt drain off` also creates the queue on first use.
    if queue in _queues_ready:
        return
    rc, _ = _wt(["drain", "off", queue])
    if rc == 0:
        _queues_ready.add(queue)


# ── classification ─────────────────────────────────────────────────────────

def _jev_key():
    try:
        from ccc_server import vault as _vault
        for name in ("jev-api-key", "jev_api_key", "jev"):
            value = _vault.vault_get_value(name)
            if value:
                return value
        for entry in _vault.vault_list_entries():
            if str(entry.get("env_var") or "") == JEV_KEY_ENV:
                value = _vault.vault_get_value(entry.get("name"))
                if value:
                    return value
    except Exception:
        pass
    return os.environ.get(JEV_KEY_ENV) or None


def classify(text, *, key=None, opener=None):
    """``"idea"`` or ``"small_bug"`` for a session's opening message.

    Jev answers a two-way choice. No key, a failed call, or an unexpected
    answer falls back to ``"idea"``; the row menu moves a wrong label.
    """
    key = key if key is not None else _jev_key()
    if not key or not str(text or "").strip():
        return "idea"
    body = json.dumps({
        "model": JEV_MODEL,
        "state": {"first_message": str(text)[:4000]},
        "questions": {
            "kind": {
                "type": "choice",
                "instructions": (
                    "This is the opening message of a coding-agent session. "
                    "Is the user reporting a specific defect to fix, or "
                    "exploring, designing or building something?"
                ),
                "criteria": {
                    "small_bug": "A concrete bug, regression or broken behavior to fix.",
                    "idea": "A feature, design question, exploration, research or anything else.",
                },
            },
        },
    }).encode("utf-8")
    req = urllib.request.Request(
        JEV_API_URL, data=body, method="POST",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    try:
        open_fn = opener or urllib.request.urlopen
        with open_fn(req, timeout=JEV_TIMEOUT_S) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        choice = (((payload or {}).get("answers") or {}).get("kind") or {}).get("choice")
    except Exception:
        return "idea"
    return choice if choice in QUEUES else "idea"


# ── session metadata ───────────────────────────────────────────────────────

def _spawn_meta(sid):
    """Read launch evidence from the registry and the spawn marker."""
    via = parent = cwd = ""
    try:
        entry = _core._spawn_registry_entry_for_session(sid) or {}
    except Exception:
        entry = {}
    via = str(entry.get("spawned_via") or "")
    parent = str(entry.get("parent_session_id") or "")
    cwd = str(entry.get("cwd") or entry.get("repo_path") or "")
    try:
        marker = json.loads((Path(_core.SPAWN_MARKERS_DIR) / f"{sid}.json").read_text())
    except (OSError, ValueError):
        marker = {}
    if not isinstance(marker, dict):
        marker = {}
    marker_via = str(marker.get("spawned_via") or "")
    parent = parent or str(marker.get("parent_session_id") or "")
    cwd = cwd or str(marker.get("cwd") or marker.get("repo_path") or "")
    launch_tags = {value.strip().lower() for value in (
        via, marker_via, str(marker.get("kind") or ""), str(entry.get("kind") or ""),
    )}
    return via or marker_via, parent, cwd, launch_tags


def _plugin_side_call(*, row=None, cwd="", jsonl=None):
    """Recognize disposable checker sessions by provenance, never their title."""
    row = row or {}
    cwd = str(row.get("session_cwd") or row.get("folder_path") or row.get("cwd") or cwd)
    if cwd:
        return bool(re.fullmatch(r"(?:te-side|wt-model)-[A-Za-z0-9_-]+", Path(cwd).name))
    slug = str(row.get("slug") or (Path(jsonl).parent.name if jsonl else ""))
    if re.search(r"-(?:te-side|wt-model)-[A-Za-z0-9_-]+$", slug):
        return True
    # CLI side calls need not have a spawn registry entry. Claude records cwd
    # on events; Codex records it in session_meta.payload. Keep this bounded.
    if jsonl:
        try:
            with open(jsonl, encoding="utf-8") as fh:
                for _ in range(20):
                    line = fh.readline(65536)
                    if not line:
                        break
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(event, dict):
                        continue
                    payload = event.get("payload") if event.get("type") == "session_meta" else {}
                    if not isinstance(payload, dict):
                        payload = {}
                    event_cwd = event.get("cwd") or (payload or {}).get("cwd")
                    if event_cwd:
                        return _plugin_side_call(cwd=str(event_cwd))
        except OSError:
            pass
    return False


def _first_user_text(jsonl_path):
    try:
        with open(jsonl_path, "r") as fh:
            for i, line in enumerate(fh):
                if i >= 200:
                    break
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if ev.get("type") != "user" or ev.get("isMeta"):
                    continue
                text = str(_core._extract_user_prompt_text(ev) or "").strip()
                if text:
                    return text
    except OSError:
        pass
    return ""


def _title_from(text):
    for line in str(text or "").splitlines():
        line = line.strip().lstrip("#").strip()
        if line:
            return line[:80]
    return "Untitled session"


def _opening_text(sid, jsonl=None):
    text = _first_user_text(jsonl) if jsonl else ""
    if not text and jsonl and Path(jsonl).name.startswith("rollout-"):
        try:
            event = _core._codex_first_prompt_event(jsonl, 4001) or {}
            text = str(event.get("text") or "").strip()
        except (AttributeError, OSError):
            pass
    if text:
        return text
    # Antigravity's transcript is outside Claude's project JSONL tree and
    # wraps user input in USER_REQUEST/metadata tags.
    try:
        transcript = _core._antigravity_transcript_path(sid)
        if transcript:
            with open(transcript, encoding="utf-8") as fh:
                for i, line in enumerate(fh):
                    if i >= 200:
                        break
                    try:
                        ev = json.loads(line)
                    except ValueError:
                        continue
                    if ev.get("type") == "USER_INPUT":
                        text = _core._antigravity_user_text(ev.get("content"))
                        if text:
                            return text
    except (AttributeError, OSError):
        pass
    return ""


# ── lifecycle ──────────────────────────────────────────────────────────────

def note_ui_spawn(session_id, via):
    """Spawn-time entry point: remember a session the user started from the
    UI, so its first reply can file a ticket. Any engine."""
    sid = str(session_id or "").strip()
    if not sid or str(via or "") != "ui" or not _enabled():
        return
    state = load_state()
    entry = state["sessions"].get(sid) or {}
    if sid in state["pending"] or entry.get("ref") or entry.get("filing") or entry.get("skip") == "other":
        return
    def _mark(d):
        existing = d["sessions"].get(sid) or {}
        if existing.get("ref") or existing.get("filing") or existing.get("skip") == "other":
            return
        # A fast first reply may have recorded an automatic skip before the
        # launch route supplied its explicit UI origin. Preserve manual Other.
        d["sessions"].pop(sid, None)
        d["pending"].setdefault(sid, {"at": int(time.time())})
    _mutate(_mark)


SWEEP_MAX_PER_CALL = 5


_AUTO_SKIP_PREFIX = "not a UI spawn"


def _auto_skip(entry):
    """True for a skip ``attach_or_file`` recorded on its own (no lineage
    yet), as opposed to a user's move to Other."""
    return (isinstance(entry, dict) and not entry.get("ref")
            and str(entry.get("skip") or "").startswith(_AUTO_SKIP_PREFIX))


# Inputs used by archive sweep, retitle, autopilot, and watchdog.
ARCHIVE_EFFECT_FIELDS = (
    "session_id", "id", "continued_from_session_id", "parent_session_id",
    "last_assistant_preview", "last_assistant_text", "last_event_type", "first_message",
    "session_cwd", "folder_path", "cwd", "slug",
    "display_name", "ai_title", "auto_titled", "name_overridden",
    "mtime", "modified", "last_interacted", "archived", "trashed", "recently_unarchived",
    "state", "codex_state", "sidecar_status", "sidecar_in_flight", "pending_spawn",
    "pending_tool", "needs_approval", "question_waiting", "stale_tool_call", "session_state",
)


def archive_effect_row(row):
    return {field: row[field] for field in ARCHIVE_EFFECT_FIELDS if field in row}


def sweep_rows(rows, *, data=None):
    """List-build entry point for engines without a Stop hook (Codex etc.):
    queue ticket creation after a reply, or inherit a continuation's ticket
    as soon as its origin is known.

    Candidacy is a dict lookup per row: a pending UI spawn, or a session whose
    continuation origin or parent already has a ticket. Known sessions are
    skipped, and at most SWEEP_MAX_PER_CALL threads start per call.
    """
    if not _enabled():
        return 0
    data = load_state() if data is None else data
    known, pending = data["sessions"], data["pending"]

    def _ticketed(sid):
        entry = known.get(sid) if sid else None
        return isinstance(entry, dict) and bool(entry.get("ref"))

    started = 0
    for row in rows or []:
        sid = str(row.get("session_id") or row.get("id") or "")
        if not sid or sid in _inflight:
            continue
        # Task-tool subagents ("agent-…") are helpers inside a session, not
        # sessions of their own; they don't join the ticket's log.
        if sid.startswith("agent-"):
            continue
        continuing = _ticketed(row.get("continued_from_session_id"))
        child = _ticketed(row.get("parent_session_id"))
        if sid in known:
            # An automatic skip was recorded before the session's lineage was
            # ticketed (the parent joined its idea later, or the parent link
            # was learned later); a user's move to Other is never undone.
            if not (_auto_skip(known.get(sid)) and (continuing or child)):
                continue
        elif not (sid in pending or continuing or child):
            continue
        # "Has replied": Claude rows carry a reply preview; Codex rows only
        # record that the last event was a turn result.
        if not (continuing or row.get("last_assistant_preview") or row.get("last_assistant_text")
                or row.get("last_event_type") == "result"):
            continue
        # Historical rows that cannot join a ticket need no provenance
        # parsing. Keep the checker guard before every filing/inheritance
        # effect, including pending spawns and automatic-skip retries.
        if _plugin_side_call(row=row):
            continue
        queued = on_turn_end(
            sid,
            continued_from=str(row.get("continued_from_session_id") or ""),
            parent=str(row.get("parent_session_id") or ""),
            text=str(row.get("first_message") or ""),
            retry_skip=sid in known,
        )
        if queued.get("queued"):
            started += 1
            if started >= SWEEP_MAX_PER_CALL:
                break
    _sweep_titles(rows, data)
    return started


def _row_title(row):
    """The session's own short title, or "" when it only has a raw opener."""
    name = str(row.get("display_name") or row.get("ai_title") or "").strip()
    if not name or name.startswith("\U0001f9f5"):
        return ""
    if not (row.get("auto_titled") or row.get("name_overridden") or row.get("ai_title")):
        return ""
    first = str(row.get("first_message") or "").strip()
    if first and first.startswith(name.rstrip(".").rstrip()):
        return ""
    return name[:80]


def _sweep_titles(rows, data):
    """Give a ticket its session's title once one exists: the opener's first
    line ("Can we fix this ...") is a poor handle. Only the session that
    started the ticket names it: a continuation or child is one step of a
    longer topic, and its title would rename the whole topic (CCC-263). A dict
    lookup per row; at most SWEEP_MAX_PER_CALL ``wt edit`` threads per call."""
    sessions, tickets = data["sessions"], data["tickets"]
    started = 0
    for row in rows or []:
        sid = str(row.get("session_id") or row.get("id") or "")
        entry = sessions.get(sid) if sid else None
        if not isinstance(entry, dict) or entry.get("kind") != "started":
            continue
        ref = entry.get("ref")
        ticket = tickets.get(ref) if ref else None
        if not ticket or ticket.get("closed") or ticket.get("title_src") in ("session", "owner"):
            continue
        title = _row_title(row)
        if not title or title == ticket.get("title") or ("title", ref) in _inflight:
            continue
        with _lock:
            _inflight.add(("title", ref))
        threading.Thread(target=_retitle, args=(ref, title), daemon=True).start()
        started += 1
        if started >= SWEEP_MAX_PER_CALL:
            break


def _retitle(ref, title):
    try:
        rc, _ = _wt(["edit", ref, "--title", title])
        if rc == 0:
            def _record(d):
                t = d["tickets"].get(ref)
                if t is not None:
                    t["title"], t["title_src"] = title, "session"
            _mutate(_record)
    except Exception as exc:
        _core._log_activity("idea", "IDEA_TICKET_ERR", f"retitle {ref} {exc}")
    finally:
        with _lock:
            _inflight.discard(("title", ref))

def on_turn_end(session_id, *, continued_from="", parent="", text="", retry_skip=False):
    """Stop-hook entry point. Returns at once; the work runs on a thread.
    ``continued_from`` / ``parent`` are lineage hints from a list row.
    ``retry_skip`` lets an automatic skip try again (its lineage got a ticket)."""
    sid = str(session_id or "").strip()
    if not sid or not _enabled():
        return {"queued": False, "reason": "disabled"}
    if sid.startswith("agent-"):
        return {"queued": False, "reason": "subagent"}
    known = load_state()["sessions"]
    if sid in known and not (retry_skip and _auto_skip(known.get(sid))):
        return {"queued": False, "reason": "known"}
    with _lock:
        if sid in _inflight:
            return {"queued": False, "reason": "inflight"}
        _inflight.add(sid)
    threading.Thread(
        target=_attach_or_file_safe, args=(sid, continued_from, parent, text), daemon=True,
    ).start()
    return {"queued": True}


def _attach_or_file_safe(sid, continued_from="", parent="", text=""):
    try:
        attach_or_file(sid, continued_from_hint=continued_from, parent_hint=parent,
                       text_hint=text)
    except Exception as exc:
        try:
            _core._log_activity("idea", "IDEA_TICKET_ERR", f"{sid} {exc}")
        except Exception:
            pass
    finally:
        with _lock:
            _inflight.discard(sid)


_AUTOMATED_LAUNCHES = {
    "ui-automated", "worker", "watchtower", "watchtower-model",
    "routine", "scheduled", "verifier", "reviewer", "subagent",
}
_WORKER_LAUNCHES = {"worker", "watchtower", "watchtower-model", "routine", "scheduled"}
_AUTOMATED_CODEX_ORIGINATORS = {"watchtower_app_worker", "codex_exec"}


def _automated_launch(sid, launch_tags, transcript):
    if launch_tags & _AUTOMATED_LAUNCHES:
        return True
    origins = getattr(_core, "_wt_read_session_origins", None)
    if origins and sid in origins():
        return True
    # Rollouts start with stable session_meta, before any AGENTS.md blocks or
    # prompts. Legacy queue drains and one-shot judges often have no marker.
    return bool(transcript and Path(transcript).name.startswith("rollout-") and
                codex_rollout_exec_meta(transcript)["originator"] in _AUTOMATED_CODEX_ORIGINATORS)


def _automated_origin(origin, state):
    """True when ``origin`` (a continuation source or spawn parent) was itself
    an automated launch. Its continuation or helper is the same automation's
    work, even when the hand-off went through the UI spawn route (CCC-739:
    a WatchTower worker's long-run continuation filed an IDEAS ticket)."""
    if not origin:
        return False
    entry = state["sessions"].get(origin)
    if isinstance(entry, dict) and str(entry.get("skip") or "").startswith("automated launch"):
        return True
    _via, _parent, _cwd, tags = _spawn_meta(origin)
    return _automated_launch(origin, tags, _session_transcript_path(origin))


def attach_or_file(sid, *, classify_fn=None, continued_from_hint="", parent_hint="",
                   text_hint=""):
    """Give ``sid`` its ticket: inherit from a continuation origin or parent,
    file a new one for a UI-started session, or record a skip."""
    jsonl = _session_transcript_path(sid)
    continued_from = ""
    if jsonl:
        try:
            continued_from = _core._continued_from_session_id_from_transcript(jsonl) or ""
        except Exception:
            continued_from = ""
    via, parent, cwd, launch_tags = _spawn_meta(sid)
    if _plugin_side_call(cwd=cwd, jsonl=jsonl):
        def _skip_side_call(d):
            d["pending"].pop(sid, None)
            if not (d["sessions"].get(sid) or {}).get("ref"):
                d["sessions"][sid] = {"skip": "plugin side call", "at": int(time.time())}
        _mutate(_skip_side_call)
        return {"ok": True, "skipped": True, "reason": "plugin side call"}
    continued_from = continued_from or str(continued_from_hint or "")
    parent = parent or str(parent_hint or "")

    state = load_state()
    for origin, kind in ((continued_from, "continued"), (parent, "child")):
        origin_ticket = ticket_for_session(origin) if origin else None
        if origin_ticket:
            return _attach(sid, origin_ticket["ref"], kind, origin)
    if sid not in state["pending"]:
        def _skip(d):
            # Never overwrite a ticket another process filed meanwhile.
            if sid not in d["sessions"] and sid not in d["pending"]:
                d["sessions"][sid] = {
                    "skip": f"not a UI spawn (spawned_via={via or 'unknown'})",
                    "at": int(time.time())}
        _mutate(_skip)
        return {"ok": True, "skipped": True}
    if sid in state["sessions"]:
        return {"ok": True, "known": True}

    pending = state["pending"][sid]
    reason = ""
    if _automated_launch(sid, launch_tags, jsonl):
        reason = "automated launch"
    elif _automated_origin(continued_from, state) or _automated_origin(parent, state):
        reason = "automated launch (continues automated session)"
    elif pending.get("backfill") and via not in {"ui", "terminal"}:
        reason = f"{_AUTO_SKIP_PREFIX} (no owner launch evidence for backfill)"
    if reason:
        def _skip_filing(d):
            if d["pending"].get(sid) != pending or sid in d["sessions"]:
                return
            d["pending"].pop(sid, None)
            d["sessions"][sid] = {"skip": reason, "at": int(time.time())}
        _mutate(_skip_filing)
        return {"ok": True, "skipped": True, "reason": reason}
    text = _opening_text(sid, jsonl) or str(text_hint or "")
    if not _claim(sid):
        return {"ok": True, "known": True}
    label = (classify_fn or classify)(text)
    return _file_new(sid, QUEUES.get(label, "IDEAS"), text, cwd, label=label)


def _file_new(sid, queue, text, cwd, *, label="", owner_followup=False):
    """File a fresh ticket for ``sid`` (already claimed) in ``queue``."""
    _ensure_queue(queue)
    rc, out = _wt([
        # `add`, not `take`: a claim makes WT rename the claiming session to
        # "IDEAS#N: <title>" on every claim and close. The queue's drain is
        # off, so the open ticket is never picked up by a worker.
        "add", "-q", queue,
        "--readiness", "needs-spec", "--type", QUEUE_TYPES[queue],
        "--title", _title_from(text),
        "--text", f"Started in CCC session {sid}.\n\n{text[:2000]}",
    ], cwd=cwd)
    m = _FILED_RE.search(out or "")
    if rc != 0 or not m:
        def _release(d):
            if (d["sessions"].get(sid) or {}).get("filing"):
                d["sessions"].pop(sid, None)
        _mutate(_release)
        _core._log_activity("idea", "IDEA_TICKET_FAIL", f"{sid} rc={rc}")
        return {"ok": False, "error": "wt take failed"}
    ref = m.group(1)

    def _record(d):
        d["tickets"][ref] = {"queue": queue, "sessions": [sid], "closed": False,
                             "title": _title_from(text), "task_brief": text[:2000],
                             "repo_path": cwd or ""}
        if owner_followup:
            # The session name still describes the previous ticket.
            d["tickets"][ref]["title_src"] = "owner"
        d["sessions"][sid] = {"ref": ref, "kind": "started", "at": int(time.time())}
        d["pending"].pop(sid, None)
    _mutate(_record)
    from . import takeover_bridge
    takeover_bridge.request_publish()
    _restamp_rows()
    _core._log_activity("idea", "IDEA_TICKET", f"{sid} -> {ref} ({label or queue})")
    return {"ok": True, "ref": ref, "queue": queue}


def file_ticket(sid, queue):
    """Row-menu entry point for a session with no ticket (started before the
    flag, or outside the UI): file one in the queue the user picked."""
    jsonl = _session_transcript_path(sid)
    _via, _parent, cwd, launch_tags = _spawn_meta(sid)
    if _automated_launch(sid, launch_tags, jsonl) or _plugin_side_call(cwd=cwd, jsonl=jsonl):
        return {"ok": False, "error": "Automated sessions cannot start idea tickets."}
    text = _opening_text(sid, jsonl)
    if not _claim(sid, over_skip=True):
        ticket = ticket_for_session(sid)
        return ({"ok": True, "ref": ticket["ref"], "queue": ticket["queue"]} if ticket
                else {"ok": False, "error": "ticket is being filed"})
    return _file_new(sid, queue, text, cwd)


def backfill(session_ids):
    """One-off backfill for sessions that predate the flag. Files (or, for a
    continuation or child of an already-ticketed session, attaches) each one
    in order on a single thread, so pass them oldest first and lineage joins
    the origin's ticket instead of opening a new one."""
    data = load_state()
    todo = []
    for raw in session_ids or []:
        sid = str(raw or "").strip()
        entry = data["sessions"].get(sid)
        if (not sid or sid.startswith("agent-") or sid in todo
                or (entry and not _auto_skip(entry))):
            continue
        todo.append(sid)
    if not todo or not _enabled():
        return {"ok": True, "queued": 0}

    def _mark(d):
        for sid in todo:
            if _auto_skip(d["sessions"].get(sid)):
                d["sessions"].pop(sid, None)
            if sid not in d["sessions"]:
                d["pending"].setdefault(sid, {"at": int(time.time()), "backfill": True})
    _mutate(_mark)

    def _run():
        for sid in todo:
            with _lock:
                if sid in _inflight:
                    continue
                _inflight.add(sid)
            _attach_or_file_safe(sid)
    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "queued": len(todo)}


_CONTINUED_RELABEL_MARKER_NAME = "idea-tickets-continued-relabel-done"
_CONTINUED_RELABEL_MAX = 500


def _session_transcript_path(sid):
    """Claude .jsonl or codex rollout path for a recorded session."""
    try:
        path = _core._find_session_jsonl(sid)
        if path:
            return path
    except Exception:
        pass
    try:
        rollout = _core._resolve_codex_rollout_path(sid)
        return Path(rollout) if rollout else None
    except Exception:
        return None


def relabel_continued_once():
    """Re-label recorded ``child`` sessions that are really continuations.

    The origin-marker scan used to read only Claude-format ``type:"user"``
    events, so codex successors attached as ``child`` and were skipped in
    cluster lead election. Any child whose transcript carries the "Origin
    session id:" marker pointing at a session on the SAME ticket becomes
    ``continued`` -- which is lead-eligible. Runs once per machine (marker
    file); transcript reads are bounded by _CONTINUED_RELABEL_MAX.
    """
    if not _enabled():
        return
    marker = Path(_core.COMMAND_CENTER_STATE_DIR) / _CONTINUED_RELABEL_MARKER_NAME
    if marker.exists():
        return
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(str(int(time.time())))
    except OSError:
        return
    data = load_state()
    children = [sid for sid, e in (data.get("sessions") or {}).items()
                if isinstance(e, dict) and e.get("kind") == "child"]
    relabeled = []
    for sid in children[:_CONTINUED_RELABEL_MAX]:
        path = _session_transcript_path(sid)
        if not path:
            continue
        try:
            origin = _core._continued_from_session_id_from_transcript(path) or ""
        except Exception:
            origin = ""
        if not origin:
            continue
        entry = data["sessions"].get(sid) or {}
        origin_entry = data["sessions"].get(origin) or {}
        if origin_entry.get("ref") and origin_entry.get("ref") == entry.get("ref"):
            relabeled.append(sid)
    if not relabeled:
        return

    def _apply(d):
        for sid in relabeled:
            e = d["sessions"].get(sid)
            if isinstance(e, dict) and e.get("kind") == "child":
                e["kind"] = "continued"
    _mutate(_apply)
    _core._log_activity("idea", "IDEA_TICKET_RELABEL",
                        f"child->continued {len(relabeled)}")


def _restamp_rows():
    # The sidebar serves cached rows; restamp so the new ticket shows at once.
    try:
        _core._restamp_archive_serve_cache_after_mutation()
    except Exception:
        pass


def _attach(sid, ref, kind, origin):
    def _record(d):
        if (d["sessions"].get(sid) or {}).get("ref"):
            return  # another process got there first
        ticket = d["tickets"].setdefault(ref, {"queue": "", "sessions": [], "closed": False})
        if sid not in ticket["sessions"]:
            ticket["sessions"].append(sid)
        d["sessions"][sid] = {"ref": ref, "kind": kind, "from": origin, "at": int(time.time())}
        d["pending"].pop(sid, None)
    _mutate(_record)
    from . import takeover_bridge
    takeover_bridge.request_publish()
    _restamp_rows()
    return {"ok": True, "ref": ref, "kind": kind}


def note_explicit_archive(session_ids, archived):
    """Keep the owner's put-away action separate from automatic completion."""
    if not _enabled():
        return

    def record(data):
        # Filing and graph inheritance can both happen after the archive.
        # Keep the marker outside the ticket entry until there is a ticket.
        before_ticket = data.setdefault("archived_before_ticket", {})
        for sid in session_ids:
            entry = data["sessions"].get(sid) or {}
            if entry.get("ref"):
                entry["explicitly_archived"] = bool(archived)
                before_ticket.pop(sid, None)
            elif archived:
                before_ticket[sid] = True
            else:
                before_ticket.pop(sid, None)

    _mutate(record)


def resume_after_owner_input(sid, owner_text):
    """Accepted human input reopens completed work, including a closed ticket.

    A spawned session is new work, not the closed topic that launched it, and
    a WatchTower-supervised ticket is never reopened from here. Both get their
    own ticket, or My work keeps hiding them under the closed one (CCC-915).
    """
    ticket = ticket_for_session(sid)
    if ticket and ticket.get("closed") and _start_own_ticket(sid, ticket, owner_text):
        ticket = None
    archived = sid in _core._load_archived_conversations(sweep=False)
    if not archived and not (ticket and ticket.get("closed")):
        return
    changed, _, _, _ = _core._set_conversations_archived([sid], False, source="composer")
    if sid not in changed:
        on_archive(sid, False)
    _restamp_rows()


def _start_own_ticket(sid, ticket, owner_text):
    """Move ``sid`` off a closed ticket it cannot reopen. True when it applies."""
    entry = load_state()["sessions"].get(sid) or {}
    if entry.get("kind") != "child" and not _watchtower_owned(ticket["ref"]):
        return False
    _via, _parent, cwd, tags = _spawn_meta(sid)
    origins = getattr(_core, "_wt_read_session_origins", None)
    if (tags & _WORKER_LAUNCHES or (origins and sid in origins())
            or _plugin_side_call(cwd=cwd)):
        return False  # a queue worker or routine stays in its own lane
    with _lock:
        if sid in _inflight:
            return True
        _inflight.add(sid)

    def _run():
        try:
            # Queued input may not have reached the transcript yet.
            text = str(owner_text or "").strip() or f"Follow up on {ticket['ref']}"
            _file_new(sid, ticket.get("queue") or "IDEAS", text, cwd,
                      owner_followup=True, label=f"owner input after {ticket['ref']} closed")
        except Exception as exc:
            _core._log_activity("idea", "IDEA_TICKET_ERR", f"own ticket {sid} {exc}")
        finally:
            with _lock:
                _inflight.discard(sid)

    threading.Thread(target=_run, daemon=True).start()
    return True


def on_archive(session_id, archived):
    """Archiving a ticket's latest session closes it; unarchiving reopens it.
    Earlier-session archive events stay in CCC's local lifecycle log."""
    sid = str(session_id or "").strip()
    if not sid or not _enabled():
        return
    ticket = ticket_for_session(sid)
    if not ticket:
        return
    threading.Thread(
        target=_archive_worker, args=(sid, ticket, bool(archived)), daemon=True,
    ).start()


def _archive_worker(sid, ticket, archived):
    # Group archive/unarchive calls arrive once per member and can run in
    # parallel. Serialize the external transition, then re-read state instead
    # of trusting the pre-thread snapshot (every unarchive saw closed=True).
    with _archive_transition_lock():
        _archive_worker_locked(sid, ticket, archived)


@contextmanager
def _archive_transition_lock():
    # Separate from the state lock: a slow wt command must not block filing
    # or state writes. The file lock also covers another dashboard process.
    with _archive_lock:
        lock_path = _state_path().with_suffix(".archive.lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        with open(lock_path, "a") as fh:
            if fcntl is not None:
                fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                yield
            finally:
                if fcntl is not None:
                    fcntl.flock(fh, fcntl.LOCK_UN)


def _archive_worker_locked(sid, ticket, archived):
    with handoff_effect_lock(ticket["ref"]):
        if _watchtower_owned(ticket["ref"]):
            # Archiving a conversation must not force-close supervised work.
            return
        return _legacy_archive_worker_locked(sid, ticket, archived)


def _legacy_archive_worker_locked(sid, ticket, archived):
    _invalidate_state_cache()
    current = ticket_for_session(sid)
    if not current or current["ref"] != ticket["ref"]:
        return
    ref = current["ref"]
    latest = current["sessions"][-1] if current["sessions"] else sid
    try:
        # A newer action can overtake a queued worker; never apply the stale
        # action after its session has already changed lifecycle state again.
        load_archived = getattr(_core, "_load_archived_conversations", None)
        if callable(load_archived) and (sid in load_archived(sweep=False)) != archived:
            return
        if archived and sid == latest and not current["closed"]:
            rc, _ = _wt(["close", ref, "--force", "--no-code",
                         "--summary", f"Session {sid} archived in CCC."])
            if rc == 0:
                _mutate(lambda d: d["tickets"][ref].__setitem__("closed", True))
        elif not archived and current["closed"]:
            rc, _ = _wt(["reopen", ref, "--reason", f"Session {sid} unarchived in CCC."])
            if rc == 0:
                _mutate(lambda d: d["tickets"][ref].__setitem__("closed", False))
    except Exception as exc:
        _core._log_activity("idea", "IDEA_TICKET_ERR", f"archive {sid} {exc}")


def note_manual_move(session_id):
    """Keep an explicitly moved session inside the destination's time window."""
    moved_at = time.time()

    def record(data):
        entry = data["sessions"].get(session_id)
        if isinstance(entry, dict) and entry.get("ref"):
            entry["moved_at"] = moved_at

    _mutate(record)
    return moved_at


def move_ticket(session_id, queue):
    """Move a session's ticket to IDEAS or SMALL-BUGS, or to OTHER (detach it,
    see ``detach_ticket``). Synchronous: the row menu waits for the new ref so
    the sidebar regroups at once."""
    sid = str(session_id or "").strip()
    queue = str(queue or "").strip().upper()
    if queue == OTHER:
        return detach_ticket(sid)
    if queue not in QUEUE_TYPES:
        return {"ok": False, "error": "queue must be IDEAS, SMALL-BUGS or OTHER"}
    ticket = ticket_for_session(sid)
    if not ticket:
        return file_ticket(sid, queue) if sid else {"ok": False, "error": "no session"}
    old = ticket["ref"]
    if ticket["queue"] == queue:
        return {"ok": True, "ref": old, "queue": queue}
    _ensure_queue(queue)
    rc, out = _wt(["edit", old, "--queue", queue])
    m = _EDITED_RE.search(out or "")
    new = m.group(1) if m else old
    if rc != 0:
        return {"ok": False, "error": "wt edit failed"}

    def _record(d):
        t = d["tickets"].pop(old, None) or {"sessions": [sid], "closed": False}
        t["queue"] = queue
        d["tickets"][new] = t
        for s in t.get("sessions") or []:
            if isinstance(d["sessions"].get(s), dict):
                d["sessions"][s]["ref"] = new
    _mutate(_record)
    return {"ok": True, "ref": new, "queue": queue}


def detach_ticket(session_id):
    """Drag to the Other tab: the session is neither an idea nor a small bug.
    Close its CCC-owned ticket and mark every session on it skipped, so the
    sweep never re-files it and continuations stop inheriting it. Dragging it
    back to Ideas / Small bugs files a fresh ticket (``file_ticket``)."""
    sid = str(session_id or "").strip()
    if not sid:
        return {"ok": False, "error": "no session"}
    ticket = ticket_for_session(sid)
    if ticket and not ticket["closed"]:
        rc, _ = _wt(["close", ticket["ref"], "--force", "--no-code",
                     "--summary", f"Session {sid} moved to Other in CCC."])
        if rc != 0:
            return {"ok": False, "error": "wt close failed"}
    now = int(time.time())

    def _record(d):
        sids = set(ticket["sessions"] if ticket else []) | {sid}
        if ticket:
            d["tickets"].pop(ticket["ref"], None)
        for s in sids:
            d["sessions"][s] = {"skip": "other", "at": now}
            d["pending"].pop(s, None)
    _mutate(_record)
    return {"ok": True, "ref": "", "queue": OTHER}



# ── Autopilot and handoff ──────────────────────────────────────────────────
#
# A ticketed session that ends a turn is in one of three places: done (its
# footer says closure is met), waiting on the owner (a question, a decision
# or a user-owned action), or waiting on an agent (work remains that the
# agent itself owns). The owner only needs to see the middle case. Done
# tickets close and archive themselves; agent-owned tails are handed off:
# CCC tells the session it owns the ticket and watches it until the ticket
# closes, or blocks on a question with the regular "needs input" route.
#
# WT's reconciler never treats an ambient (non-WT-spawned) claimer as dead,
# so CCC is the watchdog for handed-off sessions: it nudges a stalled one a
# few times, then blocks the ticket on the owner.

AUTOPILOT_QUIET_S = 120
# Older sessions are left alone: turning the autopilot on must not act on a
# whole backlog in one burst.
AUTOPILOT_MAX_AGE_S = 2 * 86400
AUTOPILOT_MAX_PER_CALL = 3
HANDOFF_WATCH_EVERY_S = 60
CLOSED_SYNC_EVERY_S = 300
CLOSED_SYNC_MAX_PER_PASS = 50
HANDOFF_STALL_S = 20 * 60
HANDOFF_MAX_NUDGES = 3
HANDOFF_QUEUE = "SMALL-BUGS"
_ACTIVE_HANDOFF = ("running", "blocked", "waiting")

_NONE_STEP_RE = re.compile(
    r"^(?:none|nothing|no action(?: is)?(?: needed| required)?|n/?a|not applicable)?"
    r"\s*[.!]?\s*(?:[—–(:-].*)?$", re.I | re.S)
_OWNER_WORDS = ("agent", "user", "external", "owner", "human")
_BUSY_STATES = ("working", "running", "thinking", "tool")
_watch = {"at": 0.0, "running": False}
_closed_sync = {"at": 0.0, "running": False}


def _is_none(text):
    return bool(_NONE_STEP_RE.match(str(text or "").strip()))


def _owner_re(names):
    words = "|".join(map(re.escape, (*_OWNER_WORDS, *names)))
    return re.compile(
        rf"\bowner\s*[:=]\s*({words})\b"
        rf"|^\s*\(?({words})\)?\s*[:\u2014\u2013-]", re.I)


def _action_owner(action):
    """'agent' | 'user' | 'external' for a remaining action ('' unknown)."""
    if not isinstance(action, dict):
        return ""
    names = _local_overrides.owner_names()
    owner = str(action.get("owner") or "").strip().lower()
    if not owner:
        m = _owner_re(names).search(str(action.get("text") or ""))
        owner = (m.group(1) or m.group(2)).lower() if m else ""
    return "user" if owner in ("owner", "human", *names) else owner


def attention(session_state):
    """Classify a session's last footer: 'needs_you', 'done', 'handoff' or ''.

    '' means there is no valid footer to act on. Work that only waits on an
    external party (a scheduled release, a vendor) counts as done: routine
    jobs pick that up, so the owner's list shouldn't keep it.
    """
    ss = session_state if isinstance(session_state, dict) else {}
    if not _is_none(ss.get("next_step_user")):
        return "needs_you"
    comp = ss.get("completion")
    if not isinstance(comp, dict) or not comp.get("valid"):
        return ""
    if comp.get("ready_to_close"):
        return "done"
    try:
        decision = float((comp.get("decision_dependency") or {}).get("score") or 0)
    except (TypeError, ValueError):
        decision = 0.0
    if decision > 0:
        return "needs_you"
    if any(isinstance(c, dict) and c.get("blocking") for c in comp.get("caveats") or []):
        # A blocking caveat without an action or decision is a judgment call
        # the agent couldn't make on its own.
        if not comp.get("remaining_actions"):
            return "needs_you"
    owners = [_action_owner(a) for a in comp.get("remaining_actions") or []]
    if "user" in owners:
        return "needs_you"
    closure_met = bool((comp.get("scope") or {}).get("closure_met"))
    if owners and all(o == "external" for o in owners) and closure_met:
        return "done"
    if not owners and closure_met:
        return "done"
    return "handoff"


def _row_busy(row):
    if not isinstance(row, dict):
        return False
    for key in ("state", "codex_state"):
        if str(row.get(key) or "").lower() in _BUSY_STATES:
            return True
    if row.get("last_event_type") == "user":
        return True  # a turn was sent and hasn't answered yet
    if str(row.get("sidecar_status") or "").lower() in ("running", "queued", "starting"):
        return True
    return any(row.get(k) for k in ("sidecar_in_flight", "pending_spawn", "pending_tool",
                                    "needs_approval", "question_waiting", "stale_tool_call"))


def _row_mtime(row):
    for key in ("mtime", "modified", "last_interacted"):
        try:
            value = float(row.get(key) or 0)
        except (TypeError, ValueError):
            value = 0.0
        if value:
            return value
    return 0.0


def _autopilot_allowed():
    # The list also builds inside the archive-refresh subprocess; only the
    # serving process may inject into sessions or start the watchdog.
    import sys
    return "--archive-refresh-worker" not in sys.argv


def _ticket_views(rows, data):
    """ref -> {"lead": row, "rows": [member rows]} for ticketed rows."""
    sessions = data["sessions"]
    views = {}
    for row in rows or []:
        sid = str(row.get("session_id") or row.get("id") or "")
        entry = sessions.get(sid) if sid else None
        ref = entry.get("ref") if isinstance(entry, dict) else None
        if not ref:
            continue
        view = views.setdefault(ref, {"lead": None, "rows": []})
        view["rows"].append(row)
        if entry.get("kind") == "child":
            continue
        lead = view["lead"]
        if lead is None or _row_mtime(row) > _row_mtime(lead):
            view["lead"] = row
    return views


def autopilot_rows(rows, *, now=None, data=None):
    """List-build entry point: close+archive done tickets, hand off agent
    tails, and tick the handoff watchdog. Cheap dict work per row; wt calls
    and injects run on daemon threads, at most AUTOPILOT_MAX_PER_CALL."""
    if not _enabled():
        return 0
    _tick_closed_sync(time.time() if now is None else now)
    if not _autopilot_allowed():
        return 0
    from . import takeover_bridge
    # WatchTower supervises unfinished work (handoffs) on its own clock, but
    # it never closes a ticket whose session already reported closure met.
    # CCC still closes those from the footer, so done work doesn't pile up.
    done_only = takeover_bridge.available()
    now = time.time() if now is None else now
    data = load_state() if data is None else data
    views = _ticket_views(rows, data)
    started = 0
    for ref, view in views.items():
        ticket = data["tickets"].get(ref) or {}
        lead = view["lead"]
        if not lead or ticket.get("closed") or ("autopilot", ref) in _inflight:
            continue
        if (ticket.get("handoff") or {}).get("state") in _ACTIVE_HANDOFF:
            continue
        lead_sid = str(lead.get("session_id") or lead.get("id") or "")
        lead_mtime = _row_mtime(lead)
        if lead_mtime <= float(ticket.get("autopilot_mtime") or 0):
            continue  # already acted on this turn (or the owner undid it)
        if lead.get("archived") or lead.get("trashed") or lead.get("recently_unarchived"):
            continue
        if any(_row_busy(r) for r in view["rows"]):
            continue
        newest = max(_row_mtime(r) for r in view["rows"])
        if now - newest < AUTOPILOT_QUIET_S or now - lead_mtime > AUTOPILOT_MAX_AGE_S:
            continue
        verdict = attention(lead.get("session_state"))
        if verdict == "done":
            if done_only and (ticket.get("handoff") or {}).get("owner") == "watchtower":
                continue  # supervised: WatchTower's normal close gates own it
            target = _autopilot_done
        elif verdict == "handoff" and not done_only:
            target = _autopilot_handoff
        else:
            continue
        with _lock:
            _inflight.add(("autopilot", ref))
        did = str((lead.get("session_state") or {}).get("did") or "").strip()
        threading.Thread(target=target, args=(ref, lead_sid, lead_mtime, did),
                         daemon=True).start()
        started += 1
        if started >= AUTOPILOT_MAX_PER_CALL:
            break
    if not done_only:
        _tick_watchdog(views, data, now)
    return started


def _tick_closed_sync(now):
    """Throttled: a direct ``wt close`` never tells CCC, so a ticket closed
    that way would read as open here forever. One ``wt ls`` per queue per
    pass, on a daemon thread; never a wt call on the list path itself."""
    if _closed_sync["running"] or now - _closed_sync["at"] < CLOSED_SYNC_EVERY_S:
        return
    _closed_sync.update(running=True, at=now)
    threading.Thread(target=_closed_sync_safe, daemon=True).start()


def _closed_sync_safe():
    try:
        sync_closed_tickets()
    except Exception as exc:
        _core._log_activity("idea", "IDEA_TICKET_ERR", f"closed sync {exc}")
    finally:
        _closed_sync["running"] = False


def sync_closed_tickets():
    """Mark tickets WatchTower closed behind CCC's back; returns the count.
    Absence from a queue's active list is only a hint (a ticket can move
    queues), so each candidate is confirmed by ref before it flips."""
    by_queue = {}
    for ref, ticket in load_state()["tickets"].items():
        if not ticket.get("closed") and ticket.get("queue"):
            by_queue.setdefault(ticket["queue"], []).append(ref)
    closed = []
    for queue, refs in by_queue.items():
        rc, out = _wt(["ls", "-q", queue, "--status", "active",
                       "--limit", "1000", "--json"], timeout=20)
        try:
            rows = json.loads(out) if rc == 0 else None
        except (TypeError, ValueError):
            rows = None
        if not isinstance(rows, list):
            continue  # queue unreadable: unknown is not closed
        active = {str(r.get("ref")) for r in rows if isinstance(r, dict)}
        for ref in refs:
            if ref in active or len(closed) >= CLOSED_SYNC_MAX_PER_PASS:
                continue
            if (_find(ref) or {}).get("status") == "closed":
                closed.append(ref)
    if closed:
        def _record(d):
            for ref in closed:
                if ref in d["tickets"]:
                    d["tickets"][ref]["closed"] = True
        _mutate(_record)
        _restamp_rows()
        _core._log_activity("idea", "IDEA_TICKET_SYNC", f"closed {' '.join(closed)}")
    return len(closed)


def _mark_autopilot(ref, mtime, **extra):
    def _record(d):
        t = d["tickets"].get(ref)
        if t is not None:
            t["autopilot_mtime"] = max(float(t.get("autopilot_mtime") or 0), float(mtime))
            t.update(extra)
    _mutate(_record)


def _close_and_archive(ref, sid, summary, source):
    """Close the ticket with ``summary``, then archive its session group."""
    rc, _ = _wt(["close", ref, "--force", "--no-code", "--summary", summary[:1500]])
    if rc != 0:
        state = (_find(ref) or {}).get("status")
        if state != "closed":
            _core._log_activity("idea", "IDEA_TICKET_ERR", f"{source} close {ref} rc={rc}")
            return False
    _mutate(lambda d: d["tickets"].get(ref, {}).__setitem__("closed", True))
    _archive_group(sid, source)
    return True


def _archive_group(sid, source):
    try:
        _core._set_conversations_archived([sid], True, source=source)
    except Exception as exc:
        _core._log_activity("idea", "IDEA_TICKET_ERR", f"{source} archive {sid} {exc}")
    _restamp_rows()


def _autopilot_done(ref, sid, mtime, did):
    with handoff_effect_lock(ref):
        if _watchtower_owned(ref):
            with _lock:
                _inflight.discard(("autopilot", ref))
            return
        return _legacy_autopilot_done(ref, sid, mtime, did)


def _legacy_autopilot_done(ref, sid, mtime, did):
    try:
        _mark_autopilot(ref, mtime)
        summary = (did or f"Session {sid} reported the work complete.") + \
            " (Closed by CCC autopilot: the session's footer met its closure criteria.)"
        if _close_and_archive(ref, sid, summary, "autopilot-done"):
            _core._log_activity("idea", "AUTOPILOT_DONE", f"{ref} {sid}")
    except Exception as exc:
        _core._log_activity("idea", "IDEA_TICKET_ERR", f"autopilot-done {ref} {exc}")
    finally:
        with _lock:
            _inflight.discard(("autopilot", ref))


def _autopilot_handoff(ref, sid, mtime, did):
    try:
        _mark_autopilot(ref, mtime)
        handoff(sid, auto=True)
    except Exception as exc:
        _core._log_activity("idea", "IDEA_TICKET_ERR", f"autopilot-handoff {ref} {exc}")
    finally:
        with _lock:
            _inflight.discard(("autopilot", ref))


def _owner_brief_guidance():
    # Older WatchTower installations still support the original handoff.
    try:
        from watchtower.workers import OWNER_BRIEF_GUIDANCE
    except ImportError:
        return ""
    return OWNER_BRIEF_GUIDANCE + "\n"


def _handoff_prompt(ref, auto):
    why = ("CCC's autopilot handed this session off: your last turn ended with "
           "work you own still remaining." if auto else
           "The owner clicked Hand off: they are not watching this session.")
    return (
        f"[CCC handoff] {why} You now own WatchTower ticket {ref}. Drive the "
        "remaining work to a verified, delivered close on your own: finish your "
        "remaining actions, wait for deploys or CI with background waits (never "
        "a long foreground poll), and verify the result.\n\n"
        f"When it is done, close the ticket:\n"
        f"  wt close {ref} --summary \"<what shipped and how it was verified>\" "
        "--commit <SHA>   (or --no-code when nothing was committed)\n\n"
        "If you truly need the owner (a decision, access, or approval), ask once "
        "and end your turn:\n"
        f"  wt block {ref} --kind input --wait-on owner --question "
        "\"<one self-contained question>\"\n"
        + _owner_brief_guidance() +
        "The answer will be sent back to this session. Work that only waits on a "
        "routine job (a scheduled release) does not need the owner: close the "
        "ticket and name that job in the summary. Work scheduled for a later "
        "date: file a follow-up ticket (or schedule it) and close this one.\n\n"
        "Do not take outward-facing or irreversible steps the owner has not "
        "already approved in this session (messages to clients or vendors, "
        "payments, deletions, public posts): block and ask instead."
    )


def _inject(sid, text, source):
    try:
        result = _core._inject_text_into_session(sid, text, mode="send", source=source)
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:200]}
    if isinstance(result, dict):
        return result if "ok" in result else {**result, "ok": True}
    return {"ok": bool(result)}


def _set_handoff(ref, **fields):
    handoff, _changed = _update_handoff(ref, fields)
    return handoff


def _update_handoff(ref, fields, *, completed=False):
    """Persist a changed handoff under the state lock; report actual changes.

    Status synchronization repeatedly observes identical records. Rewriting
    them invalidates both the ticket projection and the archive response,
    even though the sidebar has nothing new to display.
    """
    with _file_lock(), _lock:
        data = load_state()
        ticket = data["tickets"].get(ref)
        if ticket is None:
            return None, False
        previous = ticket.get("handoff") or {}
        handoff = dict(previous)
        handoff.update(fields)
        if handoff == previous and (not completed or ticket.get("closed") is True):
            return handoff, False
        # Never mutate the projected/cache-owned state on the no-op path.
        data = json.loads(json.dumps(data))
        ticket = data["tickets"][ref]
        ticket["handoff"] = handoff
        if completed:
            ticket["closed"] = True
        _save_state(data)
        return handoff, True


def handoff(session_id, *, auto=False):
    """Delegate supervision to WatchTower, retaining older-install compatibility.

    Once delegated, unavailable delivery never reactivates CCC supervision.
    """
    sid = str(session_id or "").strip()
    if not sid:
        return {"ok": False, "error": "no session"}
    if not _enabled():
        return {"ok": False, "error": "idea_tickets is off"}
    ticket = ticket_for_session(sid)
    if not ticket:
        filed = file_ticket(sid, HANDOFF_QUEUE)
        if not filed.get("ok"):
            return filed
        ticket = ticket_for_session(sid)
        if not ticket:
            return {"ok": False, "error": "ticket not recorded"}
    ref = ticket["ref"]
    if ticket["closed"]:
        return {"ok": False, "error": f"{ref} is already closed"}
    with handoff_effect_lock(ref):
        from . import takeover_bridge
        if _watchtower_owned(ref) or takeover_bridge.available():
            return takeover_bridge.adopt(sid, ref, auto=auto)
        return _legacy_handoff(sid, ref, auto=auto)


def _legacy_handoff(sid, ref, *, auto=False):
    current = load_state()["tickets"].get(ref, {}).get("handoff") or {}
    if current.get("state") in _ACTIVE_HANDOFF and current.get("session") == sid:
        return {"ok": True, "ref": ref, "already": True}
    sent = _inject(sid, _handoff_prompt(ref, auto), "handoff")
    if not sent.get("ok"):
        _core._log_activity("idea", "HANDOFF_FAIL", f"{ref} {sid} {sent.get('error')}")
        return {"ok": False, "error": sent.get("error") or "inject failed", "ref": ref}
    now = int(time.time())
    _set_handoff(ref, state="running", session=sid, auto=bool(auto), at=now,
                 nudges=0, nudged_at=0, question="")
    _core._log_activity("idea", "HANDOFF", f"{ref} {sid} auto={bool(auto)}")
    _restamp_rows()
    return {"ok": True, "ref": ref}


def takeback(session_id):
    """Stop watching: the owner manages the session again."""
    ticket = ticket_for_session(str(session_id or "").strip())
    if not ticket:
        return {"ok": False, "error": "no ticket"}
    ref = ticket["ref"]
    with handoff_effect_lock(ref):
        if _watchtower_owned(ref):
            from . import takeover_bridge
            return takeover_bridge.cancel(str(session_id).strip(), ref)
        return _legacy_takeback(ref)


def _legacy_takeback(ref):
    _set_handoff(ref, state="taken_back", taken_back_at=int(time.time()))
    _wt(["comment", ref, "Taken back by the owner; CCC stopped watching.", "--by", "system"])
    _restamp_rows()
    return {"ok": True, "ref": ref}


def answer(session_id, text):
    """Answer a blocked handoff: record it on the ticket and send it to the
    session (WT can't resume an unclaimed ticket's session itself)."""
    text = str(text or "").strip()
    ticket = ticket_for_session(str(session_id or "").strip())
    if not ticket or not text:
        return {"ok": False, "error": "no ticket" if not ticket else "empty answer"}
    ref = ticket["ref"]
    with handoff_effect_lock(ref):
        if _watchtower_owned(ref):
            from . import takeover_bridge
            return takeover_bridge.answer(str(session_id).strip(), ref, text)
        return _legacy_answer(ticket, text)


def _legacy_answer(ticket, text):
    ref = ticket["ref"]
    h = load_state()["tickets"].get(ref, {}).get("handoff") or {}
    target = h.get("session") or ticket["sessions"][-1]
    _wt(["answer", ref, text])
    sent = _inject(target, (
        f"[CCC handoff] The owner answered your question on {ref}:\n\n{text}\n\n"
        f"Continue driving {ref} to a verified close (wt close {ref} ... when done, "
        f"or wt block {ref} --kind input --wait-on owner --question ... if stuck again).\n" + _owner_brief_guidance()),
        "handoff-answer")
    if not sent.get("ok"):
        return {"ok": False, "error": sent.get("error") or "inject failed", "ref": ref}
    _set_handoff(ref, state="running", at=int(time.time()), nudges=0, nudged_at=0,
                 question="", session=target)
    _restamp_rows()
    return {"ok": True, "ref": ref}


def _find(ref):
    rc, out = _wt(["find", ref, "--json"], timeout=20)
    if rc != 0:
        return None
    try:
        data = json.loads(out[out.index("{"):]) if "{" in out else None
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _tick_watchdog(views, data, now):
    """Throttled: one background pass over handed-off tickets per minute."""
    active = {ref: t["handoff"] for ref, t in data["tickets"].items()
              if not t.get("closed")
              and (t.get("handoff") or {}).get("state") in _ACTIVE_HANDOFF}
    if not active or _watch["running"] or now - _watch["at"] < HANDOFF_WATCH_EVERY_S:
        return
    snap = {}
    for ref in active:
        view = views.get(ref) or {}
        h_sid = active[ref].get("session")
        row = next((r for r in view.get("rows") or []
                    if str(r.get("session_id") or r.get("id") or "") == h_sid), None)
        snap[ref] = {
            "busy": any(_row_busy(r) for r in view.get("rows") or []),
            "mtime": max([_row_mtime(r) for r in view.get("rows") or []] or [0]),
            "session_state": (row or view.get("lead") or {}).get("session_state"),
            "seen": row is not None,
        }
    _watch["at"], _watch["running"] = now, True
    threading.Thread(target=_watchdog_pass, args=(active, snap), daemon=True).start()


def _watchdog_pass(active, snap):
    try:
        for ref, h in active.items():
            try:
                _watch_one(ref, h, snap.get(ref) or {})
            except Exception as exc:
                _core._log_activity("idea", "IDEA_TICKET_ERR", f"watchdog {ref} {exc}")
    finally:
        _watch["running"] = False


def _watch_one(ref, h, info, *, now=None):
    with handoff_effect_lock(ref):
        from . import takeover_bridge
        if _watchtower_owned(ref) or takeover_bridge.available():
            return
        return _legacy_watch_one(ref, h, info, now=now)


def _legacy_watch_one(ref, h, info, *, now=None):
    now = time.time() if now is None else now
    sid = h.get("session") or ""
    item = _find(ref)
    if item is None:
        return
    if item.get("status") == "closed":
        _mutate(lambda d: d["tickets"].get(ref, {}).__setitem__("closed", True))
        _set_handoff(ref, state="closed", closed_at=int(now))
        if sid:
            _archive_group(sid, "handoff-closed")
        _core._log_activity("idea", "HANDOFF_CLOSED", f"{ref} {sid}")
        return
    if item.get("needs_input") or item.get("status") == "awaiting_answer":
        question = str(item.get("block_question") or "").strip()
        # A block that waits on another ticket, a worker or an outside party
        # is not the owner's to answer: show it as waiting, no Answer chip,
        # and don't nudge (the session parked on purpose).
        wait = item.get("wait") if isinstance(item.get("wait"), dict) else {}
        on = str(wait.get("on") or "owner")
        state = "blocked" if on == "owner" else "waiting"
        waiting_on = "" if on == "owner" else str(
            wait.get("ref") or wait.get("actor") or on)
        if (h.get("state"), h.get("question"), h.get("waiting_on") or "") != (
                state, question, waiting_on):
            _set_handoff(ref, state=state, question=question, waiting_on=waiting_on)
            _restamp_rows()
        return
    if h.get("state") in ("blocked", "waiting"):
        # Answered outside CCC (wt answer, the WT dashboard): back to running.
        _set_handoff(ref, state="running", question="", at=int(now), nudges=0)
        return
    if info.get("busy") or not info.get("seen"):
        return
    since = max(float(info.get("mtime") or 0), float(h.get("at") or 0),
                float(h.get("nudged_at") or 0))
    if now - since < HANDOFF_STALL_S:
        return
    # Idle long enough. If the session's own footer says done or asks the
    # owner, act on that instead of nudging blindly.
    ss = info.get("session_state") or {}
    verdict = attention(ss)
    if verdict == "done" and float(info.get("mtime") or 0) > float(h.get("at") or 0):
        did = str(ss.get("did") or "").strip()
        summary = (did or f"Session {sid} reported the work complete.") + \
            " (Closed by CCC after handoff: the session's footer met its closure criteria.)"
        if _close_and_archive(ref, sid, summary, "handoff-done"):
            _set_handoff(ref, state="closed", closed_at=int(now))
        return
    if verdict == "needs_you" and float(info.get("mtime") or 0) > float(h.get("at") or 0):
        question = str(ss.get("next_step_user") or "").strip() or \
            "The handed-off session is waiting on the owner; see its last reply."
        _block(ref, question)
        return
    nudges = int(h.get("nudges") or 0)
    if nudges >= HANDOFF_MAX_NUDGES:
        did = str(ss.get("did") or "").strip()
        _block(ref, f"The handed-off session stopped {nudges} times without closing {ref}."
               + (f" Its last update: {did}" if did else "")
               + " Answer with guidance, or take it back.")
        return
    sent = _inject(sid, (
        f"[CCC handoff] Reminder: you own {ref} and it is still open. Continue "
        "the remaining work now. Close it with wt close when verified, or "
        f"wt block {ref} --kind input --wait-on owner --question \"...\" if you "
        "need the owner.\n" + _owner_brief_guidance()), "handoff-nudge")
    if sent.get("ok"):
        _set_handoff(ref, nudges=nudges + 1, nudged_at=int(now))
        _core._log_activity("idea", "HANDOFF_NUDGE", f"{ref} {sid} #{nudges + 1}")


def _block(ref, question):
    rc, _ = _wt(["block", ref, "--force", "--kind", "input", "--wait-on", "owner",
                 "--question", question[:1500]])
    if rc == 0:
        _set_handoff(ref, state="blocked", question=question[:1500])
        _restamp_rows()
        _core._log_activity("idea", "HANDOFF_BLOCKED", ref)
