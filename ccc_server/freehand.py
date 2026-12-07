"""Microsoft Freehand as an opt-in, experimental engine.

Freehand (https://github.com/microsoft/FreeHand) gives its model one shell tool
with no sandbox and no approval prompts, so CCC keeps it off until the user
turns it on in Settings. The switch lives in its own state file: the existing
``disabled_engines`` list would read a new engine as enabled for everyone.

Turns run over ACP (``freehand acp``) through the shared bridge in
``ccc_server/acp.py``. Freehand has no ACP call to change a session's model,
and its ``--model``/``--effort`` flags only shape *new* sessions. So CCC makes
each session in a short-lived process started with those flags, then the
shared long-lived process attaches to it with ``session/load``.

CCC lists the sessions it started (from its own ACP transcripts). Sessions
started in a terminal are not listed.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path

from ccc_server import core as _core


_FREEHAND_SID_RE = re.compile(r"\d{8}-\d{6}-[0-9a-f]{6}")
_FREEHAND_OFF_ERROR = "Freehand is off. Turn it on in Settings > Engines."
_FREEHAND_CREATE_TIMEOUT_S = 45

_FREEHAND_OPT_IN_LOCK = threading.Lock()
_FREEHAND_ROW_CACHE = {}  # transcript path -> {"key": [mtime_ns, size], "summary"}
_FREEHAND_ROW_CACHE_LOCK = threading.Lock()
_FREEHAND_ROW_CACHE_SOURCE = [None]  # cache file already merged in
_FREEHAND_TEXT_LIMIT = 4000


def _freehand_opt_in_file():
    return _core.COMMAND_CENTER_STATE_DIR / "experimental-engines.json"


def _freehand_read_opt_ins():
    try:
        data = json.loads(_freehand_opt_in_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _freehand_enabled():
    """True only after the user switched Freehand on. Any doubt reads as off."""
    return _freehand_read_opt_ins().get("freehand") is True


def _freehand_set_enabled(enabled):
    if not isinstance(enabled, bool):
        return {"ok": False, "error": "enabled must be true or false"}
    with _FREEHAND_OPT_IN_LOCK:
        data = _freehand_read_opt_ins()
        data["freehand"] = enabled
        try:
            _freehand_opt_in_file().parent.mkdir(parents=True, exist_ok=True)
            _core._write_json_atomic(_freehand_opt_in_file(), data)
        except OSError as exc:
            return {"ok": False, "error": f"could not save the setting: {exc}"}
    if not enabled:
        # Drop the idle agent process; a running turn is left to finish.
        try:
            _core._acp_close_idle_conn("freehand")
        except Exception:
            pass
    return {"ok": True, "engine": "freehand", "enabled": enabled}


def _resolve_freehand_bin():
    """Availability for spawning: reports "off" until the user opts in."""
    return _core._acp_resolve_bin("freehand")


def _locate_freehand_bin():
    """Is the CLI installed, whether or not the engine is switched on?"""
    return _core._acp_locate_bin("freehand")


def _freehand_home():
    return Path(os.path.expanduser(os.environ.get("FREEHAND_HOME") or "~/.freehand"))


def _freehand_read_json(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _freehand_auth_present():
    """(True/False/None, source) for the engine health row, from Freehand's own
    files. None means CCC cannot tell (a gateway, a local server, Copilot or
    Google sign-in may need nothing it can see), so it is not reported as
    signed out. Mirrors Freehand's own pre-session check; key values are never
    returned or logged."""
    config = _freehand_home() / "config.json"
    settings = _freehand_read_json(config)
    if config.exists() and not settings:
        return None, "check-failed"
    provider = str(settings.get("provider") or "openai-responses")
    mode = str(settings.get("auth") or "auto")
    if (provider not in ("openai-responses", "anthropic") or mode in ("none", "google")
            or settings.get("api_base")):
        return None, "no-probe-implemented"
    store = _freehand_read_json(_freehand_home() / "auth.json")
    if provider == "openai-responses" and mode in ("auto", "chatgpt"):
        accounts = store.get("accounts")
        active = accounts.get(str(store.get("active"))) if isinstance(accounts, dict) else None
        if isinstance(active, dict) and active.get("refresh_token") and active.get("plan_usage"):
            return True, "freehand-login"
    if mode in ("auto", "api_key"):
        default_env = "ANTHROPIC_API_KEY" if provider == "anthropic" else "OPENAI_API_KEY"
        name = str(settings.get("api_key_env") or default_env)
        saved = store.get("api_keys")
        if os.environ.get(name) or (isinstance(saved, dict) and saved.get(name)):
            return True, "freehand-api-key"
    return False, "freehand-login"


def _is_freehand_sid(sid):
    return bool(_FREEHAND_SID_RE.fullmatch(str(sid or "")))


def _freehand_session_config(sid):
    """The model/effort Freehand saved for a session (read-only)."""
    if not _is_freehand_sid(sid):
        return {}
    return _freehand_read_json(_freehand_home() / "sessions" / sid / "config.json")


def _freehand_policy_error(sid):
    """Model-policy refusal for an existing session's saved model, else None."""
    return _core._model_policy_error(_freehand_session_config(sid).get("model"))


def _freehand_launch_flags(model, effort):
    """CLI flags (they go before ``acp``) for one new session."""
    flags = []
    if model:
        settings = _freehand_read_json(_freehand_home() / "config.json")
        gateway = settings.get("gateway")
        configured = settings.get("provider") or "openai-responses"
        # A gateway, OpenAI-compatible service or Copilot serves models from
        # many vendors; only the two first-party routes follow the model name.
        if not (isinstance(gateway, dict) and gateway.get("api_base")) and configured in (
            "openai-responses", "anthropic",
        ):
            wanted = None
            if model.startswith("claude-"):
                wanted = "anthropic"
            elif model.startswith("gpt-"):
                wanted = "openai-responses"
            if wanted and wanted != configured:
                flags += ["--provider", wanted]
        flags += ["--model", model]
    if effort:
        flags += ["--effort", effort]
    return flags


def _freehand_create_session(binary, cwd, flags):
    """session/new in a throwaway process so launch flags apply to it alone."""
    requests = (
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": 1, "clientCapabilities": {}}},
        {"jsonrpc": "2.0", "id": 2, "method": "session/new",
         "params": {"cwd": cwd, "mcpServers": []}},
    )
    try:
        proc = subprocess.run(
            [binary, *flags, "acp"],
            input="".join(json.dumps(item) + "\n" for item in requests),
            capture_output=True, text=True, cwd=cwd,
            timeout=_FREEHAND_CREATE_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "Freehand did not create a session in time"}
    except OSError as exc:
        return {"ok": False, "error": f"could not launch Freehand: {exc}"}
    for line in proc.stdout.splitlines():
        try:
            message = json.loads(line)
        except ValueError:
            continue
        if not isinstance(message, dict) or message.get("id") != 2:
            continue
        error = message.get("error")
        if error:
            return {"ok": False, "error": str((error or {}).get("message") or "session/new failed")}
        sid = str((message.get("result") or {}).get("sessionId") or "")
        if _is_freehand_sid(sid):
            return {"ok": True, "session_id": sid}
        return {"ok": False, "error": "Freehand returned an unexpected session id"}
    detail = (proc.stderr or "").strip().splitlines()
    return {"ok": False, "error": detail[-1][:300] if detail else "Freehand exited without creating a session"}


def spawn_session_freehand(
    prompt, name=None, cwd=None, repo_path=None, worktree=False, model=None,
    parent_session_id=None, effort=None,
):
    """Start a Freehand session and send its first prompt."""
    routed = _core._control_plane_engine_call(
        "freehand", "spawn", {
            "prompt": prompt,
            "name": name,
            "cwd": cwd,
            "repo_path": repo_path,
            "worktree": bool(worktree),
            "model": model,
            "parent_session_id": parent_session_id,
            "effort": effort,
        },
        idempotency_key=_core._take_control_plane_action_id(),
    )
    if routed is not None:
        return routed

    def refused(error, code="freehand_spawn_failed"):
        return {"ok": False, "error": error, "code": code, "via": "freehand-acp"}

    if not _freehand_enabled():
        return refused(_FREEHAND_OFF_ERROR, "engine_off")
    prompt = _core._strip_ccc_session_state_instruction(prompt)
    resolved = _resolve_freehand_bin()
    if not resolved["available"]:
        return refused(resolved["reason"], resolved.get("code"))
    model = _core._spawn_model_for_engine("freehand", model) or ""
    blocked = _core._model_policy_error(model)
    if blocked:
        return refused(blocked, "model_blocked")
    ctx = _core._spawn_repo_context(cwd=cwd, repo_path=repo_path)
    spawn_cwd = ctx["cwd"]
    repo_for_logs = ctx["repo_path"]
    session_name = _core._slugify(name or prompt) or "unnamed"
    timestamp = time.strftime("%Y%m%dT%H%M%S")
    worktree_path = None
    worktree_branch = None
    if worktree:
        try:
            worktree_path, worktree_branch = _core._create_worktree_for_spawn(spawn_cwd, session_name)
            spawn_cwd = worktree_path
        except RuntimeError as exc:
            return refused(f"worktree creation failed: {exc}")
    # session/load requires exactly the folder Freehand saved (resolved).
    spawn_cwd = os.path.realpath(spawn_cwd)
    created = _freehand_create_session(
        resolved["bin"], spawn_cwd, _freehand_launch_flags(model, effort),
    )
    if not created.get("ok"):
        return refused(created["error"])
    sid = created["session_id"]
    saved = _freehand_session_config(sid)
    # A blank pick resolves to Freehand's own default, which the policy must
    # cover too.
    blocked = _core._model_policy_error(saved.get("model"))
    if blocked:
        return refused(blocked, "model_blocked")
    model_used = str(saved.get("model") or model)
    effort_used = str(saved.get("reasoning_effort") or effort or "")
    with _core._ACP_LOCK:
        state = _core._acp_session("freehand", sid, create=True, cwd=spawn_cwd)
        state["model"] = model_used
    sent = _core._acp_prompt("freehand", sid, prompt, cwd=spawn_cwd)
    if not sent.get("ok"):
        return refused(sent.get("error") or "Freehand did not accept the prompt", sent.get("code"))
    _core._spawned_sessions.append({
        "pid": None, "name": session_name, "log": None,
        "prompt": prompt[:200], "started": timestamp, "proc": None,
        "log_fh": None, "fifo": None, "stdin_fd": None,
        "engine": "freehand", "session_id": sid, "cwd": spawn_cwd,
        "repo_path": repo_for_logs, "model": model_used,
        "reasoning_effort": effort_used,
        "parent_session_id": parent_session_id or "",
    })
    _core._record_spawn_to_registry(
        pid=None, name=session_name,
        log_path=_core._acp_transcript_path("freehand", sid),
        cwd=spawn_cwd, spawned_at=timestamp, command_summary=prompt[:200],
        fifo=None, engine="freehand", session_id=sid, model=model_used,
        repo_path=repo_for_logs, parent_session_id=parent_session_id,
        reasoning_effort=effort_used,
    )
    response = {
        "ok": True, "pid": None, "session_id": sid, "name": session_name,
        "spawn_id": sid, "via": "freehand-acp",
    }
    if worktree_path:
        response["worktree_path"] = worktree_path
        response["worktree_branch"] = worktree_branch
    return response


def _freehand_row_cache():
    """The summary cache, seeded once from disk so a restart re-reads nothing."""
    source = _core.COMMAND_CENTER_STATE_DIR / "freehand-rows-cache.json"
    if _FREEHAND_ROW_CACHE_SOURCE[0] != source:
        _FREEHAND_ROW_CACHE.clear()
        for key, value in _freehand_read_json(source).items():
            if isinstance(value, dict) and isinstance(value.get("summary"), dict):
                _FREEHAND_ROW_CACHE[key] = value
        _FREEHAND_ROW_CACHE_SOURCE[0] = source
    return _FREEHAND_ROW_CACHE


def _freehand_summary_for(sid, path, stat):
    """(summary, was_read) for one transcript, re-read only when it changes."""
    key = [stat.st_mtime_ns, stat.st_size]
    with _FREEHAND_ROW_CACHE_LOCK:
        cached = _freehand_row_cache().get(str(path))
    if cached and cached.get("key") == key:
        return cached["summary"], False
    summary = _freehand_transcript_summary(path)
    for field in ("first", "last_prompt", "reply"):
        summary[field] = summary[field][:_FREEHAND_TEXT_LIMIT]
    saved = _freehand_session_config(sid)
    session = _freehand_read_json(_freehand_home() / "sessions" / sid / "session.json")
    summary["cwd"] = str(session.get("cwd") or "")
    summary["model"] = str(saved.get("model") or "")
    summary["effort"] = str(saved.get("reasoning_effort") or "")
    with _FREEHAND_ROW_CACHE_LOCK:
        _freehand_row_cache()[str(path)] = {"key": key, "summary": summary}
    return summary, True


def _freehand_save_row_cache():
    with _FREEHAND_ROW_CACHE_LOCK:
        data = dict(_freehand_row_cache())
        try:
            _core._write_json_atomic(_FREEHAND_ROW_CACHE_SOURCE[0], data)
        except OSError:
            pass  # the cache only saves work; rows are already built


def _freehand_transcript_summary(path):
    """Row facts from one CCC-owned ACP transcript."""
    summary = {"first": "", "last_prompt": "", "reply": "", "last_type": ""}
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            for raw in handle:
                try:
                    event = json.loads(raw)
                except ValueError:
                    continue
                kind = event.get("type") if isinstance(event, dict) else None
                if kind == "user_text":
                    text = str(event.get("text") or "")
                    summary["first"] = summary["first"] or text
                    summary["last_prompt"] = text
                elif kind == "assistant":
                    for block in event.get("blocks") or ():
                        if isinstance(block, dict) and block.get("kind") == "text":
                            summary["reply"] = str(block.get("text") or "")
                if kind in ("user_text", "assistant", "result"):
                    summary["last_type"] = kind
    except OSError:
        pass
    return summary


def _freehand_session_detail(sid):
    """/api/session/<id> for a Freehand session: the shape compute_session_detail
    returns, from CCC's ACP transcript and the live turn state. ``ccc spawn
    --wait`` and friends poll this to learn when a turn has ended."""
    path = _core._acp_transcript_path("freehand", sid)
    turns, reply = [], ""
    try:
        mtime = path.stat().st_mtime
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            for raw in handle:
                try:
                    event = json.loads(raw)
                except ValueError:
                    continue
                kind = event.get("type") if isinstance(event, dict) else None
                if kind == "user_text":
                    reply = ""  # only the current turn's answer counts
                elif kind == "assistant":
                    for block in event.get("blocks") or ():
                        if isinstance(block, dict) and block.get("kind") == "text":
                            reply = str(block.get("text") or "")
                else:
                    continue
                turns = (turns + [event])[-3:]
    except OSError:
        return {"ok": False, "error": "session not found", "session_id": sid}, 404
    snapshot = _core._acp_session_snapshot("freehand", sid) or {}
    working = snapshot.get("status") == "active"
    return {
        "ok": True,
        "session_id": sid,
        "state": "working" if working else "idle",
        "ended_blocked": False,
        "is_live": working,
        "mtime": mtime,
        "folder_label": "Freehand",
        "sidecar_in_flight": False,
        "question_text": "",
        "soft_block": None,
        "last_assistant_text": reply[:2000],
        "turns": turns,
    }, 200


def find_freehand_conversations(
    repo_path=None, include_old=True, repo_only=True, progress=None, limit=None,
    resolve_pr_states=True, resolve_worktree_dirty=True,
):
    """Sidebar rows for the Freehand sessions CCC started, newest first.

    Listed from CCC's own transcripts, so history stays readable while the
    engine is off. Transcripts are re-read only when (mtime, size) changes.
    """
    directory = _core._ACP_TRANSCRIPT_DIR / "freehand"
    entries = []
    try:
        with os.scandir(directory) as scan:
            for item in scan:
                if not item.name.endswith(".jsonl") or not _is_freehand_sid(item.name[:-6]):
                    continue
                try:
                    entries.append((item.name[:-6], Path(item.path), item.stat()))
                except OSError:
                    continue
    except OSError:
        return []
    cutoff = _core._session_scan_cutoff_ts(include_old)
    entries = [e for e in entries if not cutoff or e[2].st_mtime >= cutoff]
    entries.sort(key=lambda e: e[2].st_mtime, reverse=True)
    if not entries:
        return []

    repo = Path(repo_path).resolve() if repo_path else None
    if repo_only and repo is None:
        repo = Path(_core.resolve_repo_path(repo_path)).resolve()

    def loaded(loader, default):
        try:
            return loader()
        except Exception:
            return default

    # One read each, never per session.
    pins = loaded(_core._load_repo_pins, {})
    names = loaded(_core._load_session_name_overrides, {})
    auto_titles = loaded(_core._auto_titled_session_ids, {}) or {}
    archived, trashed = loaded(_core._load_conversation_lifecycle_sets, (set(), set()))
    verified = set(loaded(_core._load_verified_conversations, []))
    registry = loaded(lambda: _core._spawn_registry_entries_by_session(engine="freehand"), {})
    git_top_cache = {}

    rows = []
    changed = False
    for sid, path, stat in entries:
        summary, was_read = _freehand_summary_for(sid, path, stat)
        changed = changed or was_read
        spawned = registry.get(sid) or {}
        cwd = summary["cwd"] or str(spawned.get("cwd") or "")
        pinned = pins.get(sid) or ""
        if repo_only:
            if pinned:
                if pinned != str(repo):
                    continue
            elif not cwd or not _core._codex_cwd_matches_repo(cwd, repo, git_top_cache):
                continue
        first = _core._strip_ccc_session_state_instruction(summary["first"]).strip()
        folder_path = pinned or cwd
        folder_label = "Freehand"
        if folder_path:
            folder_label = _core._resolve_dir_case(_core._find_git_root(folder_path) or folder_path)
        worktree_label = None
        marker = folder_label.find("-wt-")
        if marker > 0:
            worktree_label = folder_label[marker + 4:]
            folder_label = folder_label[:marker]
        rows.append({
            "id": sid, "session_id": sid, "source": "freehand", "engine": "freehand",
            "timestamp": "", "branch": "", "git_branch": "",
            "first_message": first[:200], "original_ask": first,
            "display_name": (
                names.get(sid) or auto_titles.get(sid) or spawned.get("name")
                or first[:80] or "Freehand session"
            ),
            "ai_title": None, "name_overridden": bool(names.get(sid)),
            "last_prompt": _core._strip_ccc_session_state_instruction(summary["last_prompt"]).strip()[:200],
            "last_assistant_text": summary["reply"],
            "last_event_type": {"result": "result", "assistant": "assistant"}.get(summary["last_type"], "user"),
            "size": stat.st_size, "modified": stat.st_mtime, "mtime": stat.st_mtime,
            "modified_human": time.strftime("%Y-%m-%d %H:%M", time.localtime(stat.st_mtime)),
            "jsonl_path": str(path),
            "folder_label": folder_label, "folder_path": folder_path,
            "worktree_label": worktree_label, "session_cwd": cwd,
            "session_cwd_exists": bool(cwd and Path(cwd).is_dir()),
            "archived": sid in archived, "trashed": sid in trashed, "verified": sid in verified,
            "model": summary["model"] or str(spawned.get("model") or ""),
            "reasoning_effort": summary["effort"],
            "parent_session_id": str(spawned.get("parent_session_id") or ""),
            "spawn_pid": sid,
        })
        if limit and len(rows) >= limit:
            break
    if changed:
        _freehand_save_row_cache()
    return rows
