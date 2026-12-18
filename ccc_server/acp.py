"""Extracted from server.py (originally lines 40161-42525).

Part of the server.py decomposition; see
the private plans repo (server-py-decomposition). Names still living
in server.py are reached via `_core` at call time."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone, time as datetime_time
from pathlib import Path
import collections
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import threading
import time
import uuid

from ccc_server import core as _core
from ccc_server import grok_balance as _grok_balance

# ===========================================================================
# Generic ACP (Agent Client Protocol) engine bridge
#
# Drives ACP-speaking agent CLIs (``kimi acp`` first; new harnesses join by
# adding one ``_ACP_HARNESSES`` entry) over newline-delimited JSON-RPC 2.0 on
# stdio. One lazily-started subprocess per harness, multiplexed by sessionId.
# Design mirrors the Codex app-server layer with two latency-driven
# deviations:
#   - prompt RPCs are async (per-id pending Events) and never serialize the
#     connection: ACP's ``session/prompt`` response only lands at turn end.
#   - SSE feeds are woken directly by notification folding (Condition), not
#     by transcript mtime polling, so chunks reach the browser in ~ms.
# CCC-owned persisted artifacts (harness-agnostic):
#   - transcripts: COMMAND_CENTER_STATE_DIR/acp/<harness>/<sid>.jsonl — one
#     finalized conversation event per line; CCC's replay source, NOT the
#     harness's own session store.
#   - state snapshot: acp-<harness>-state.json — last-known registry,
#     ``"authoritative": False`` (same posture as the codex state file).
# ===========================================================================

_ACP_PROTOCOL_VERSION = 1
_ACP_TRANSCRIPT_DIR = _core.COMMAND_CENTER_STATE_DIR / "acp"
_ACP_EVENT_MAX = 500          # finalized conv events kept in memory per session
_ACP_DELTA_MAX = 400          # in-flight bubble deltas kept for late SSE attach

_ACP_HARNESSES = {
    "kimi": {
        "label": "Kimi",
        "bin_env": "CCC_KIMI_BIN",
        "bin_names": ("kimi",),
        "acp_args": ("acp",),
        "kill_env": "CCC_KIMI_ACP",
        "home_env": "KIMI_CODE_HOME",
        "home_default": "~/.kimi-code",
    },
    # ACP harness #2 (KIMI-FIXES-7): validates the generic layer against a
    # second ACP-speaking agent. GLM (Z.AI/Zhipu) via the ACP-registry
    # glm-acp-agent (npm i -g glm-acp-agent). Handshake works unauthenticated;
    # turns need ZAI_API_KEY (or `glm-acp-agent --setup`). No discovery yet —
    # sessions exist only when created through the generic _acp_* API.
    "glm": {
        "label": "GLM",
        "bin_env": "CCC_GLM_BIN",
        "bin_names": ("glm-acp-agent",),
        "acp_args": (),
        "kill_env": "CCC_GLM_ACP",
    },
    # xAI Grok Build. Official long-lived path is `grok agent stdio` (ACP).
    # --no-leader keeps CCC off the user's TUI leader socket. Always-approve
    # is per-session via `_meta.yoloMode` on session/new, session/load, and
    # session/resume, not a process flag. Omitting it on a later attach
    # drops the session back to ask mode.
    "grok": {
        "label": "Grok",
        "bin_env": "CCC_GROK_BIN",
        "bin_names": ("grok",),
        "acp_args": ("agent", "--no-leader", "stdio"),
        "kill_env": "CCC_GROK_ACP",
        "home_env": "GROK_HOME",
        "home_default": "~/.grok",
    },
    # Devin (Cognition) CLI's `devin acp` subcommand runs it as an ACP server
    # over stdio (docs.devin.ai/cli/reference/commands) -- the same protocol
    # family as Kimi/Grok above, and the same transport the Devin Desktop /
    # Devin - Next apps use for every session they drive. Verified live
    # (2026-09): initialize advertises loadSession + session/list +
    # session/delete; authenticate resolves instantly when the machine is
    # already signed in; session/load attaches to ANY session in the shared
    # sessions.db (including `devin -p` ones) and replays its history;
    # session/prompt then runs real turns. A session open in another ACP
    # host (e.g. Devin Desktop) fails load with -32015 session_locked --
    # the caller falls back to the durable queue in that case.
    #
    # Devin's ACP server falls back to env vars and the stored CLI
    # credentials when the host provides none (its own startup log says so;
    # session/list + session/load verified working with no `authenticate`).
    # The "devin-browser" `authenticate` method always drives a real browser
    # sign-in, so running it eagerly per connection popped a login tab on
    # every fresh `devin acp` process. `auth_lazy` defers the handshake
    # until the agent actually answers a request with auth-required.
    "devin": {
        "label": "Devin",
        "bin_env": "CCC_DEVIN_ACP_BIN",
        "bin_names": ("devin",),
        "acp_args": ("acp",),
        "kill_env": "CCC_DEVIN_ACP",
        "auth_method": "devin-browser",
        "auth_lazy": True,
        # `devin acp` implements session/load only — session/resume answers
        # -32601. When CCC already holds the transcript, attach via load
        # and drop the history replay instead of re-folding it.
        "no_resume": True,
        # Devin ACP state is keyed by the RAW session slug while the durable
        # archive row is `devincli-<slug>` — an overlay row here can never
        # dedupe against it, so every attached session rendered twice in the
        # sidebar (CCC-1176). The sessions.db overlay
        # (_archive_overlay_devin_cli_sessions) already covers the
        # spawn-to-snapshot gap with the canonical id.
        "archive_overlay": False,
    },
    # Microsoft Freehand (`freehand acp`). One shell tool, no sandbox and no
    # approval prompts, so `opt_in` keeps it off until the user turns it on
    # (see ccc_server/freehand.py, which also owns session creation). It has
    # session/load but no session/resume, and no sign-in handshake: a -32000
    # only means "log in" when the message says so (auth_lazy).
    "freehand": {
        "label": "Freehand",
        "bin_env": "CCC_FREEHAND_BIN",
        "bin_names": ("freehand",),
        "acp_args": ("acp",),
        "kill_env": "CCC_FREEHAND_ACP",
        "home_env": "FREEHAND_HOME",
        "home_default": "~/.freehand",
        "auth_lazy": True,
        "no_resume": True,
        "opt_in": True,
    },
}

# Harnesses whose ACP subprocess lives in the persistent worker. Dashboard
# HTTP handlers must route through _control_plane_engine_call so they do not
# start a second agent. The ACP server talks over stdio pipes to the process
# that spawned it, so it dies with that process: owned by the dashboard, every
# dashboard restart (each CCC auto-pull) cut off its running turns. Devin's
# one-shot `devin -p` CLI path still runs wherever the request lands.
_ACP_WORKER_HARNESSES = frozenset({"kimi", "grok", "devin", "freehand"})

_ACP_LOCK = threading.Condition()
_ACP_CONNS = {}          # harness -> {"proc","reader","initialized","initializing","next_id","caps","send_lock"}
_ACP_PENDING = {}        # harness -> {req_id: {"event","response","method","sid","is_active"}}
_ACP_STATE_LOADED = set()
_ACP_ENSURE_ERROR = {}   # harness -> last ensure failure reason (diagnostics)
_ACP_RECOVERY_LOCKS = {}
# A recovered Kimi session can end with a durable ``step.begin`` but no
# matching boundary when its old ACP process dies.  Briefly suppress that
# stale wire-only busy signal after an operator-approved bridge restart; the
# fresh ACP state becomes authoritative as soon as the retried prompt starts.
_KIMI_WIRE_BUSY_SUPPRESS_UNTIL = {}

# Agent-side shell tools (kimi's Bash/Glob/Grep) run through the ACP terminal
# capability: the agent sends terminal/* requests and WE execute the command
# as a local subprocess. One registry entry per live terminal, keyed by the
# terminalId we hand back from terminal/create.
_ACP_TERMINAL_SHELLS = ("bash", "sh", "zsh", "dash")
_ACP_TERMINALS = {}        # terminalId -> {"proc","buf","limit","truncated","exit","signal","exited","harness","sid","exit_event"}
_ACP_TERMINALS_LOCK = threading.Lock()
_ACP_TERMINAL_DEFAULT_LIMIT = 1024 * 1024  # retained-output cap when the agent passes no outputByteLimit
# Output of RELEASED terminals, kept briefly. Kimi's terminal-backed tool
# calls (Bash) report completion as a `tool_call_update` whose content is only
# `{type:'terminal', terminalId}` — never the text (kimi assumes the client
# already rendered the bytes in a terminal pane) — and that update lands
# AFTER the agent has already `terminal/release`d the terminal. Snapshotting
# the buffer at release is what lets the finalized tool row carry the
# command's output at all.
_ACP_TERMINAL_OUTPUT_CACHE = collections.OrderedDict()  # terminalId -> output snapshot dict
_ACP_TERMINAL_OUTPUT_CACHE_MAX = 256
# Per-tool output kept on the persisted row (and the live tool_result delta).
_ACP_TOOL_OUTPUT_PREVIEW_MAX = 1200


def _acp_harness_enabled(harness):
    cfg = _core._ACP_HARNESSES.get(harness) or {}
    kill = cfg.get("kill_env")
    if kill and os.environ.get(kill, "1").lower() in ("0", "false", "no"):
        return False
    if cfg.get("opt_in") and not _core._freehand_enabled():
        return False
    return True


def _acp_conn_error(harness):
    """Connection-unavailable message with the last ensure failure attached
    (bin missing / launch failed / handshake timeout) when known."""
    detail = _core._ACP_ENSURE_ERROR.get(harness)
    base = f"ACP {harness} connection unavailable"
    return f"{base}: {detail}" if detail else base


def _acp_resolve_bin(harness):
    """Standard resolver shape used by every engine's availability endpoint."""
    cfg = _core._ACP_HARNESSES.get(harness)
    if not cfg or not _core._acp_harness_enabled(harness):
        reason = "disabled"
        if (cfg or {}).get("opt_in") and not _core._freehand_enabled():
            reason = _core._FREEHAND_OFF_ERROR
        return {"available": False, "bin": None, "reason": reason, "code": "disabled"}
    return _core._acp_locate_bin(harness)


def _acp_locate_bin(harness):
    """Find the harness's CLI, ignoring whether the harness is switched on."""
    cfg = _core._ACP_HARNESSES.get(harness) or {}
    label = cfg.get("label") or harness
    override = os.environ.get(cfg.get("bin_env") or "", "").strip()
    if override:
        candidate = Path(os.path.expanduser(override))
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return {"available": True, "bin": str(candidate), "source": "env"}
        return {
            "available": False, "bin": None,
            "reason": f"{cfg['bin_env']} set but not executable: {override}",
            "code": "env_invalid",
        }
    for name in cfg.get("bin_names") or ():
        found = shutil.which(name)
        if found:
            return {"available": True, "bin": found, "source": "path"}
    # Server processes launched from a Finder app or a bare shell often have
    # a PATH that misses user-install dirs (launchd) and the harness's own
    # managed bin/ (e.g. ~/.kimi-code/bin/kimi). Probe both explicitly.
    candidates = []
    for name in cfg.get("bin_names") or ():
        candidates.extend(_core._iter_common_cli_candidates(name))
        home = os.environ.get(cfg.get("home_env") or "", "").strip()
        roots = []
        if home:
            roots.append(Path(os.path.expanduser(home)))
        if cfg.get("home_default"):
            roots.append(Path(os.path.expanduser(cfg["home_default"])))
        for root in roots:
            candidates.append(root / "bin" / name)
    for candidate in candidates:
        try:
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return {"available": True, "bin": str(candidate), "source": "managed"}
        except OSError:
            continue
    return {
        "available": False, "bin": None,
        "reason": f"{label} CLI not found on PATH",
        "code": "not_installed",
    }


def _acp_state_file(harness):
    return _core.COMMAND_CENTER_STATE_DIR / f"acp-{harness}-state.json"


def _acp_transcript_name(sid):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", str(sid or ""))
    return f"{safe}.jsonl"


def _acp_transcript_path(harness, sid):
    return _core._ACP_TRANSCRIPT_DIR / harness / _acp_transcript_name(sid)


def _acp_transcript_first_prompt(harness, sid):
    """Return the first user_text event from an ACP transcript, or None."""
    try:
        with _core._acp_transcript_path(harness, sid).open("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if ev.get("type") == "user_text":
                    text = str(ev.get("text") or "").strip()
                    if text:
                        return text
    except OSError:
        pass
    return None


def _kimi_wire_prompt_usages(wire_path):
    """Ordered per-user-prompt usage totals from one Kimi wire log.

    Durable ``usage.record`` rows and ``step.end.usage`` describe the same
    model calls. Prefer durable records for a prompt and use step-end values
    only when no durable record exists, so replay enrichment never doubles a
    model step. ``None`` preserves alignment for prompts with no usage.
    """
    if not wire_path:
        return []
    try:
        with Path(wire_path).open("rb") as handle:
            lines = handle.read().decode("utf-8", "replace").splitlines()
    except (OSError, TypeError, ValueError):
        return []

    def empty_usage():
        return {
            "input_tokens": 0,
            "cache_read_input_tokens": 0,
            "cache_creation_input_tokens": 0,
            "output_tokens": 0,
        }

    def add_usage(total, raw):
        if not isinstance(raw, dict):
            return False
        usage_keys = (
            "inputOther", "inputCacheRead", "inputCacheCreation", "output",
        )
        if not any(key in raw for key in usage_keys):
            return False
        total["input_tokens"] += _core._codex_int(raw.get("inputOther"))
        total["cache_read_input_tokens"] += _core._codex_int(raw.get("inputCacheRead"))
        total["cache_creation_input_tokens"] += _core._codex_int(raw.get("inputCacheCreation"))
        total["output_tokens"] += _core._codex_int(raw.get("output"))
        return True

    prompt_usages = []
    current = None
    awaiting_user_message = False

    def new_prompt():
        return {
            "durable": empty_usage(),
            "fallback": empty_usage(),
            "saw_durable": False,
        }

    def finish_prompt():
        nonlocal current, awaiting_user_message
        if current is None:
            return
        chosen = current["durable"] if current["saw_durable"] else current["fallback"]
        prompt_usages.append(chosen if any(chosen.values()) else None)
        current = None
        awaiting_user_message = False

    for line in lines:
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(record, dict):
            continue
        record_type = record.get("type")
        if record_type == "turn.prompt":
            finish_prompt()
            current = new_prompt()
            awaiting_user_message = True
            continue
        if record_type == "context.append_message":
            message = record.get("message")
            if not isinstance(message, dict):
                continue
            origin = message.get("origin") or {}
            if not isinstance(origin, dict):
                continue
            if message.get("role") == "user" and origin.get("kind") in (None, "user"):
                if current is None:
                    current = new_prompt()
                elif awaiting_user_message:
                    awaiting_user_message = False
                else:
                    finish_prompt()
                    current = new_prompt()
                continue
        if current is None:
            continue
        if record_type == "usage.record" and record.get("usageScope") in (None, "turn"):
            usage = record.get("usage")
            if add_usage(current["durable"], usage):
                current["saw_durable"] = True
            continue
        if record_type == "context.append_loop_event":
            loop = record.get("event")
            if not isinstance(loop, dict):
                continue
            if loop.get("type") == "step.end":
                add_usage(current["fallback"], loop.get("usage"))

    finish_prompt()
    return prompt_usages


def _kimi_event_has_token_usage(event):
    return any(
        key in event
        for key in ("tokens_in", "tokens_cached", "tokens_out", "token_usage")
    )


def _kimi_assistant_has_visible_reply(event):
    for block in event.get("blocks") or []:
        if not isinstance(block, dict):
            continue
        if block.get("kind") in ("text", "thinking") and str(block.get("text") or "").strip():
            return True
    return False


def _enrich_kimi_transcript_token_usage(sid, events):
    """Attach one wire-derived aggregate to each prompt's final reply."""
    try:
        wire_path = _core._acp_wire_path("kimi", sid)
    except Exception:
        return events
    prompt_usages = _core._kimi_wire_prompt_usages(wire_path)
    if not prompt_usages:
        return events

    prompt_index = -1
    assistants = []

    def finish_prompt():
        if not assistants or not (0 <= prompt_index < len(prompt_usages)):
            return
        usage = prompt_usages[prompt_index]
        if not usage or any(_kimi_event_has_token_usage(event) for event in assistants):
            return
        target = next(
            (event for event in reversed(assistants) if _kimi_assistant_has_visible_reply(event)),
            assistants[-1],
        )
        _apply_kimi_turn_usage(target, usage)

    for event in events:
        event_type = event.get("type")
        if event_type == "user_text":
            finish_prompt()
            prompt_index += 1
            assistants = []
        elif event_type == "assistant" and prompt_index >= 0:
            assistants.append(event)
    finish_prompt()
    return events


def _acp_transcript_events_after(harness, sid, after_line):
    """Finalized conv events newer than `after_line`, read from the CCC-owned
    transcript (the replay source for SSE reconnects and CCC restarts)."""
    all_events = []
    try:
        with _core._acp_transcript_path(harness, sid).open() as handle:
            for raw in handle:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    event = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                all_events.append(event)
    except OSError:
        return []

    if harness == "kimi" and all_events:
        try:
            _enrich_kimi_transcript_token_usage(sid, all_events)
        except Exception:
            # Usage enrichment is optional metadata; transcript rendering is
            # still authoritative when a wire log is missing or malformed.
            pass

    events = []
    import sender_envelope as attribution
    for event in all_events:
        try:
            line = int(event.get("line") or 0)
        except (TypeError, ValueError):
            line = 0
        if line > after_line:
            if event.get("type") == "user_text":
                attribution.decorate_event(event)
            events.append(event)
    return events


def _acp_ts():
    return datetime.fromtimestamp(time.time(), timezone.utc).isoformat().replace("+00:00", "Z")


def _acp_resume_next_line(harness, sid):
    """Best-effort next_line for state that has no reliable prior value.

    A session's transcript file can already hold real content from before
    this process started -- a previous CCC run, a restart mid-session --
    even though there is no in-memory state and no (or a stale) persisted
    snapshot entry for it yet. Starting next_line at 1 in that case reissues
    line numbers that already exist on disk; the client's per-line dedup in
    static/app.js then treats the new event as "already rendered" and drops
    it silently, so a restart mid-conversation could make new replies vanish
    from the UI while landing fine in the transcript file. Count the file
    instead of assuming.

    Counted in 1 MB binary chunks: this runs under _ACP_LOCK for every
    persisted session at boot, and iterating text lines over ~135 MB of
    Devin transcripts held the lock for 15s+ under GIL load, stalling the
    sidebar list, live builds and conversation opens behind it (CCC-142).
    """
    try:
        with _core._acp_transcript_path(harness, sid).open("rb") as f:
            count = 0
            last = b""
            while True:
                chunk = f.read(1 << 20)
                if not chunk:
                    break
                count += chunk.count(b"\n")
                last = chunk[-1:]
    except OSError:
        return 1
    if last and last != b"\n":
        count += 1  # unterminated final line still holds a line number
    return count + 1


def _acp_new_session_state(harness, sid, cwd=""):
    return {
        "sid": sid,
        "harness": harness,
        "cwd": cwd or "",
        "status": "idle",            # idle | active | closed
        "created_at": time.time(),
        "updated_at": time.time(),
        "turn_seq": 0,
        "next_line": _acp_resume_next_line(harness, sid),
        "active_turn": None,         # {"req_id","msg_id","text","thought","tools","started_at"}
        "replay": None,              # {"kind","text"} while session/load replays history
        "events": collections.deque(maxlen=_ACP_EVENT_MAX),
        "deltas": collections.deque(maxlen=_ACP_DELTA_MAX),
        "delta_seq": 0,
        "pending_permissions": {},   # req_id -> {sessionId, toolCall, options, requested_at}
        "config_options": [],
        "desired_mode": None,        # last mode CCC explicitly set — re-asserted on attach
        "available_commands": [],
        "model": None,
        "stop_reason": None,
        "attached": True,
    }


def _acp_session(harness, sid, create=False, cwd=""):
    sessions = _core._ACP_SESSION_STATE.setdefault(harness, {})
    state = sessions.get(sid)
    if state is None and create:
        state = _acp_new_session_state(harness, sid, cwd=cwd)
        sessions[sid] = state
    elif state is not None and create and cwd and not state.get("cwd"):
        # A state recreated without a cwd (after a worker restart, by a
        # snapshot read) must still accept the cwd a caller knows, or the
        # attach fails with "session cwd unknown" and the queue falls back to
        # one-shot runs that re-send the message.
        state["cwd"] = cwd
    return state


def _acp_transcript_last_line(harness, sid):
    """Return the highest `line` value in the ACP transcript, or 0.

    Prefer the in-memory session's `next_line - 1` when available; otherwise
    scan the transcript file."""
    state = _core._acp_session(harness, sid)
    if state is not None:
        return max(0, state.get("next_line", 1) - 1)
    path = _core._acp_transcript_path(harness, sid)
    last_line = 0
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            for raw in f:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    ev = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                try:
                    line = int(ev.get("line") or 0)
                except (TypeError, ValueError):
                    line = 0
                if line > last_line:
                    last_line = line
    except OSError:
        pass
    return last_line


def _grok_acp_session_loaded(sid):
    """True when the grok ACP connection currently has `sid` loaded and alive."""
    with _core._ACP_LOCK:
        conn = _core._ACP_CONNS.get("grok")
        if conn is None:
            return False
        transport = conn.get("transport")
        if transport is None or not transport.alive():
            return False
        state = _core._acp_session("grok", sid)
        return state is not None and state.get("loaded_conn") == id(conn)


def _devin_acp_session_loaded(sid):
    """True when the devin ACP connection currently has `sid` loaded and alive.

    Mirrors _grok_acp_session_loaded exactly. Exposed so the conversation
    list can report a truthful per-session "is live steer even attemptable
    right now" flag to the UI (Devin, unlike Kimi/Grok, has a large
    population of sessions with NO ACP connection at all -- most Devin
    sessions run one-shot CLI turns only)."""
    # Asked of the conn owner (the worker), which computes "loaded" locally.
    snap = _core._acp_session_snapshot("devin", sid)
    return bool((snap or {}).get("loaded"))


def _devin_acp_steer_capable():
    """True when a Devin ACP send/steer could be ATTEMPTED at all right now.

    Deliberately broader than _devin_acp_session_loaded: the `devin acp`
    connection is created lazily by the first prompt itself
    (_devin_acp_try_steer -> _acp_prompt -> _acp_ensure_session_loaded),
    and nothing else in CCC ever attaches one — so gating the UI on an
    already-loaded connection could never open for any session. This
    checks only the environment: harness not disabled, `devin` binary
    resolvable. A session that then fails session/load (e.g. -32015
    session_locked while it is open in Devin Desktop) still degrades to
    the durable queue inside _devin_acp_try_steer.
    """
    if not _core._acp_harness_enabled("devin"):
        return False
    return bool(_core._acp_resolve_bin("devin").get("available"))


def _devin_acp_try_steer(session_id, raw_id, cwd, text, *, mode="steer",
                         idempotency_key=None):
    """Best-effort live delivery to a Devin CLI session over `devin acp`.

    Returns None whenever the ACP path was not attempted, or did not reach a
    conclusive success -- the caller (_inject_text_into_session_router) MUST
    treat None as "fall back to the existing one-shot durable queue"
    (_queue_devin_steer / _queue_devin_resume_input). Only a genuine
    `ok: True` prompt result is returned, so a partially-working ACP path
    degrades to the queue instead of surfacing a confusing new failure mode.

    mode="steer": a busy session is interrupted (session/cancel) and the
    text resent — the same primitive the Esc button uses.

    mode="send": a single prompt attempt; a busy session returns None so
    the caller's durable queue delivers when the current turn ends.

    Verified against the real `devin acp` wire (2026-09): authenticate ->
    session/load on any sessions.db id -> session/prompt works end to end.
    The broad except stays regardless — a surprise in the wire path must
    never break the queue fallback it sits in front of.
    """
    if not raw_id or not text:
        return None
    if not _devin_acp_steer_capable():
        return None
    try:
        result = _core._acp_prompt(
            "devin", raw_id, text, mode=mode, idempotency_key=idempotency_key,
            cwd=cwd,
        )
        if mode == "steer" and result.get("code") == "busy":
            # Same cancel-then-resend primitive as the generic kimi/grok
            # steer path in _inject_text_into_session_router: ACP has no
            # in-place mid-turn steer, but session/cancel interrupts the
            # active turn so a fresh session/prompt can land immediately.
            cancel_result = _core._acp_cancel("devin", raw_id)
            if not cancel_result.get("ok"):
                return None
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                snap = _core._acp_session_snapshot("devin", raw_id) or {}
                if snap.get("status") != "active":
                    break
                time.sleep(0.15)
            retry_key = f"{idempotency_key}:steer-retry" if idempotency_key else None
            result = _core._acp_prompt(
                "devin", raw_id, text, mode="steer", idempotency_key=retry_key,
                cwd=cwd,
            )
        if not result.get("ok"):
            # Falling back to a one-shot CLI run is slower and can re-send;
            # say why instead of doing it silently.
            _core._log_activity(
                "inject", "DEVIN_ACP_FALLBACK",
                f"session={session_id} mode={mode} code={result.get('code')} "
                f"error=\"{str(result.get('error'))[:160]}\"",
            )
        return result if result.get("ok") else None
    except Exception as exc:
        _core._log_activity(
            "inject", "DEVIN_ACP_ERROR",
            f"session={session_id} error=\"{exc}\"",
        )
        return None


def _devin_acp_select_option_values(option):
    """Selectable values of one ACP session config option (select type)."""
    values = []
    if not isinstance(option, dict):
        return values
    for item in option.get("options") or option.get("values") or []:
        if isinstance(item, dict):
            value = item.get("value")
        else:
            value = item
        if value:
            values.append(str(value))
    return values


_DEVIN_EFFORT_LEVELS = {"low", "medium", "high", "xhigh", "max", "minimal", "none"}


def _devin_uid_effort_suffix(model_uid):
    """Trailing effort level encoded in a Devin model uid, or ''.

    ``swe-2-max`` -> "max", ``claude-opus-5-5-medium`` -> "medium";
    bare family uids (``swe-2``) and unrelated suffixes return ''.
    """
    tokens = str(model_uid or "").strip().lower().split("-")
    while tokens and tokens[-1] in ("fast", "priority"):
        tokens.pop()
    if tokens and tokens[-1] in _DEVIN_EFFORT_LEVELS:
        return tokens[-1]
    return ""


def _devin_acp_model_config(model, config_options, reasoning_effort=None):
    """Resolve a requested Devin model onto a session's ACP config options.

    `devin acp` exposes ``model`` as a curated select — one concrete uid per
    family (``swe-2-high``, never the bare family ``swe-2``) — and the effort
    axis separately as ``thought_level``. Sending a family uid or a variant
    the account's list does not offer (``swe-2-max`` when only
    ``swe-2-high`` is listed) is rejected with -32602; callers must map the
    request onto the offered values or the session silently keeps the
    session/new default.

    Returns {"model": uid, "thought_level": effort?} to apply, or None when
    no member of the requested family is offered — the caller then aborts the
    ACP spawn so the `devin -p` fallback (which honors catalog uids natively)
    can take over instead of silently running the account default.
    """
    requested = str(model or "").strip()
    if not requested:
        return None
    options_by_id = {
        str(o.get("id")): o
        for o in (config_options or [])
        if isinstance(o, dict) and o.get("id")
    }
    model_option = options_by_id.get("model")
    if model_option is None:
        # The session never advertised a model select (older agent build) —
        # send the request verbatim; the wire's own validation answers and
        # the caller surfaces a rejection instead of swallowing it.
        return {"model": requested}
    values = _devin_acp_select_option_values(model_option)
    if not values:
        return None
    target = requested if requested in values else None
    effort = str(reasoning_effort or "").strip().lower()
    if not effort:
        effort = _devin_uid_effort_suffix(requested)
    if target is None:
        # Map family uids and unlisted variants onto the family's member in
        # the offered list (the wire exposes at most one uid per family).
        try:
            data = _core._devin_model_list_json() or {}
        except Exception:
            data = {}
        uid_to_family = data.get("uid_to_family") or {}
        family_to_uids = data.get("family_to_uids") or {}
        family = uid_to_family.get(requested.lower())
        if not family and requested in family_to_uids:
            family = requested
        if not family:
            return None
        members = [v for v in values if uid_to_family.get(v.lower()) == family]
        if not members:
            return None
        # Prefer the member whose own suffix matches the wanted effort.
        target = next(
            (v for v in members if _devin_uid_effort_suffix(v) == effort),
            members[0],
        )
    pairs = {"model": target}
    if effort and options_by_id.get("thought_level") is not None:
        pairs["thought_level"] = effort
    return pairs


def _devin_identity_note(raw_id):
    """Tell a new Devin session its own CCC id.

    Every Devin session shares one `devin acp` process, so its shells cannot
    carry a per-session env var; without this an agent has guessed report_to
    from another message's sender id and misrouted its child's report.
    """
    return (
        "\n\n<ccc-session-id>\nYour CCC session id is devincli-%s. When you "
        "spawn a session, pass it as report_to / --report-to. Never use the "
        "sender id of a message you received. Your shell does not set "
        "CCC_SESSION_ID.\n</ccc-session-id>" % raw_id
    )


def _devin_acp_spawn_new_session(prompt, cwd, model=None, permission_mode=None,
                                 reasoning_effort=None):
    """Spawn a new Devin session through `devin acp` session/new.

    This is the same path Devin Desktop uses: the sessionId arrives in-band
    (no sessions.db poll), the session is attached to our shared conn from
    turn 1 (steer/compact work immediately), and it does not depend on the
    interactive-login gate that `devin -p` enforces. The initial prompt is
    sent as a normal async turn.

    ``permission_mode`` maps the one-shot CLI flag onto the ACP session
    mode: ``dangerous`` (CCC's devin-spawn default) is Bypass Permissions.
    Mode/effort failures degrade gracefully (note recorded in ``notes``);
    a ``model`` the session's config cannot honor is a hard failure with no
    session_id so the caller falls back to `devin -p` — silently running the
    session/new default (Fusion on some accounts) is the failure this
    boundary exists to prevent.
    """
    if not prompt:
        return {"ok": False, "error": "empty prompt"}
    if _core._control_plane_routes_engines():
        routed = _core._control_plane_engine_call(
            "devin", "acp_spawn", {
                "prompt": _core._devin_session_state_prompt(prompt), "cwd": cwd, "model": model,
                "permission_mode": permission_mode,
                "reasoning_effort": reasoning_effort,
            },
            timeout_ms=120000,
        )
        if routed is not None:
            if routed.get("ambiguous") and not routed.get("session_id"):
                # The worker may have created the session: never let the
                # caller fall back to `devin -p` and start a second one.
                raise RuntimeError(
                    "devin acp spawn: worker did not answer in time"
                )
            return routed
    if not _devin_acp_steer_capable():
        return {"ok": False, "code": "acp_unavailable",
                "error": _core._acp_conn_error("devin")}
    created = _core._acp_new_session("devin", cwd)
    if not created.get("ok"):
        return created
    raw_id = created["session_id"]
    notes = []
    mode_map = {
        "dangerous": "bypass", "bypass": "bypass", "ask": "ask",
        "plan": "plan", "smart": "smart", "accept-edits": "accept-edits",
        "code": "accept-edits",
    }
    target_mode = mode_map.get(str(permission_mode or "").strip().lower())
    if target_mode:
        resp = _core._acp_set_config("devin", raw_id, "mode", target_mode)
        if not resp.get("ok"):
            notes.append(
                "mode '%s' not applied: %s"
                % (target_mode, resp.get("error") or "set_config_option failed")
            )
    applied_model = ""
    if model:
        pairs = _devin_acp_model_config(
            model, created.get("config_options"), reasoning_effort,
        )
        if not pairs:
            return {
                "ok": False, "code": "model_unavailable",
                "error": (
                    "model '%s' is not offered by this account's Devin ACP "
                    "session config" % model
                ),
            }
        for config_id, value in pairs.items():
            resp = _core._acp_set_config("devin", raw_id, config_id, value)
            if resp.get("ok"):
                continue
            if config_id == "model":
                return {
                    "ok": False, "code": "model_rejected",
                    "error": (
                        "Devin ACP rejected model '%s': %s"
                        % (value, resp.get("error") or "set_config_option failed")
                    ),
                }
            notes.append(
                "%s '%s' not applied: %s"
                % (config_id, value, resp.get("error") or "set_config_option failed")
            )
        applied_model = pairs["model"]
    sent = _core._acp_prompt(
        "devin", raw_id, prompt + _devin_identity_note(raw_id), mode="send",
    )
    if not sent.get("ok"):
        # The session exists and is attached — report it so the caller can
        # still surface a usable card, but flag the undelivered prompt.
        return {
            "ok": False, "session_id": raw_id, "session_created": True,
            "error": sent.get("error") or "initial prompt failed",
            "code": sent.get("code"),
            "applied_model": applied_model, "notes": notes,
        }
    return {
        "ok": True, "session_id": raw_id, "req_id": sent.get("req_id"),
        "applied_model": applied_model, "notes": notes,
    }


_grok_external_writer_cache = {}
_grok_external_writer_lock = threading.Lock()


def _grok_external_writer_active(sid):
    """True when a `grok --resume <sid>` TUI process is running.

    Cached per sid for 4 seconds — ps scans are expensive and a TUI stays
    open across multiple CCC operations."""
    now = time.time()
    with _grok_external_writer_lock:
        entry = _core._grok_external_writer_cache.get(sid)
        if entry and now - entry["ts"] < 4.0:
            return entry["active"]
    active = False
    try:
        for _pid_s, cmd in _core._raw_engine_process_commands("grok"):
            for tok in cmd.split():
                if len(tok) >= 16 and tok == sid and _core._command_targets_engine_session(cmd, tok, "grok"):
                    active = True
                    break
            if active:
                break
    except Exception:
        pass
    with _grok_external_writer_lock:
        _core._grok_external_writer_cache[sid] = {"ts": time.time(), "active": active}
    return active


def _grok_conversation_source(sid):
    """Return the current ground-truth transcript Path for a Grok session.

    Prefers the CCC ACP transcript when this process has the session loaded;
    otherwise uses the on-disk Grok store so a terminal TUI's writes are
    reflected. An on-disk file only wins when it actually carries
    conversation events — Grok Build >=1.0.92 leaves sessions that never
    completed a turn with an updates.jsonl of pure `_x.ai` plumbing, which
    must not mask chat_history.jsonl or the ACP transcript a worker-owned
    conn recorded. Falls back to the ACP transcript path last."""
    if _grok_acp_session_loaded(sid):
        return _core._acp_transcript_path("grok", sid)
    acp = _core._acp_transcript_path("grok", sid)
    session_dir = _core._grok_session_dir(sid)
    if session_dir is not None:
        jsonl = _core._grok_session_jsonl(session_dir)
        if jsonl is not None:
            has_events, has_rows = _core._grok_jsonl_content_scan(jsonl)
            if has_events or has_rows:
                return jsonl
        try:
            if acp.is_file() and acp.stat().st_size > 0:
                return acp
        except OSError:
            pass
        if jsonl is not None:
            return jsonl
    return acp


def _acp_save_state_unlocked(harness):
    """Persist the last-known session registry; volatile fields excluded."""
    try:
        sessions = _core._ACP_SESSION_STATE.get(harness) or {}
        payload = {
            "schema": 1,
            "authoritative": False,
            "saved_at": _acp_ts(),
            "sessions": {
                sid: {
                    "cwd": st.get("cwd") or "",
                    "status": st.get("status") or "idle",
                    "updated_at": st.get("updated_at") or 0,
                    "turn_seq": st.get("turn_seq") or 0,
                    "next_line": st.get("next_line") or 1,
                    "model": st.get("model"),
                    "desired_mode": st.get("desired_mode"),
                }
                for sid, st in sessions.items()
                if st.get("attached")
            },
        }
        path = _core._acp_state_file(harness)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        with tmp.open("w") as f:
            json.dump(payload, f, indent=1, sort_keys=True)
        tmp.replace(path)
    except OSError:
        pass


def _acp_load_state(harness):
    """Rehydrate the session registry after a CCC restart (volatile fields
    deliberately not restored — same phantom-turn guard as codex)."""
    if harness in _core._ACP_STATE_LOADED:
        return
    _core._ACP_STATE_LOADED.add(harness)
    try:
        with _core._acp_state_file(harness).open() as f:
            payload = json.load(f)
    except (OSError, json.JSONDecodeError):
        payload = None
    sessions = (payload or {}).get("sessions") or {}
    for sid, meta in sessions.items():
        if not isinstance(meta, dict):
            continue
        existed = sid in (_core._ACP_SESSION_STATE.get(harness) or {})
        state = _core._acp_session(harness, sid, create=True, cwd=meta.get("cwd") or "")
        state["status"] = "idle"
        state["turn_seq"] = int(meta.get("turn_seq") or 0)
        state["model"] = meta.get("model")
        state["desired_mode"] = meta.get("desired_mode") or None
        state["updated_at"] = float(meta.get("updated_at") or 0)
        # The persisted value can be stale (last save predates the session's
        # most recent activity, or the sid was never captured in a save at
        # all -- see _acp_resume_next_line), so never trust it below what the
        # transcript file actually holds.
        on_disk = (_acp_resume_next_line(harness, sid) if existed
                   else int(state.get("next_line") or 1))  # just counted on create
        next_line = max(int(meta.get("next_line") or 1), on_disk)
        state["next_line"] = max(1, next_line)


def _acp_append_transcript_unlocked(harness, sid, event):
    try:
        path = _core._acp_transcript_path(harness, sid)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as f:
            f.write(json.dumps(event) + "\n")
    except OSError:
        pass


def _acp_emit_event_unlocked(harness, sid, event, save=False):
    """Finalize one conversation event: in-memory deque + transcript file."""
    state = _core._acp_session(harness, sid, create=True)
    event = dict(event)
    event.setdefault("line", state["next_line"])
    event.setdefault("ts", _acp_ts())
    state["next_line"] = int(event["line"]) + 1
    state["events"].append(event)
    state["updated_at"] = time.time()
    _acp_append_transcript_unlocked(harness, sid, event)
    if save:
        _acp_save_state_unlocked(harness)
    _core._ACP_LOCK.notify_all()
    return event


def _acp_emit_delta_unlocked(harness, sid, delta):
    """In-flight bubble preview (never persisted; replayed for late attach)."""
    state = _core._acp_session(harness, sid, create=True)
    state["delta_seq"] += 1
    state["deltas"].append({"seq": state["delta_seq"], "event": delta})
    state["updated_at"] = time.time()
    _core._ACP_LOCK.notify_all()


class _AcpTransport:
    """Newline-delimited JSON-RPC over a subprocess's stdio pipes."""

    def __init__(self, proc):
        self.proc = proc
        self.send_lock = threading.Lock()

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def send_json(self, payload):
        data = json.dumps(payload)
        with self.send_lock:
            self.proc.stdin.write(data + "\n")
            self.proc.stdin.flush()

    def close(self):
        if self.proc is not None and self.proc.poll() is None:
            try:
                self.proc.terminate()
            except OSError:
                pass


def _acp_conn(harness):
    return _core._ACP_CONNS.get(harness)


def _acp_send(harness, payload):
    conn = _core._ACP_CONNS.get(harness)
    transport = (conn or {}).get("transport")
    if transport is None or not transport.alive():
        return False
    try:
        transport.send_json(payload)
        return True
    except (BrokenPipeError, OSError, ValueError):
        return False


def _acp_request_async(harness, method, params, sid=None, on_registered=None,
                       on_send_failed=None):
    """Register a pending id and send without waiting. Returns req_id|None."""
    conn = _acp_conn(harness)
    transport = (conn or {}).get("transport")
    if transport is None or not transport.alive():
        return None
    with _core._ACP_LOCK:
        req_id = conn["next_id"]
        conn["next_id"] += 1
        entry = {
            "event": threading.Event(),
            "response": None,
            "method": method,
            "sid": sid,
            "is_active": False,
        }
        _core._ACP_PENDING.setdefault(harness, {})[req_id] = entry
        if on_registered is not None:
            on_registered(req_id, entry)
    if not _core._acp_send(harness, {
        "jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {},
    }):
        with _core._ACP_LOCK:
            _core._ACP_PENDING.get(harness, {}).pop(req_id, None)
            if on_send_failed is not None:
                on_send_failed(req_id, entry)
        return None
    return req_id


def _acp_wait_response(harness, req_id, timeout=20):
    """Wait for a registered pending id; returns the response payload."""
    with _core._ACP_LOCK:
        entry = (_core._ACP_PENDING.get(harness) or {}).get(req_id)
    if entry is None:
        return None
    entry["event"].wait(timeout)
    with _core._ACP_LOCK:
        entry = (_core._ACP_PENDING.get(harness) or {}).pop(req_id, None)
    if entry is None:
        return None
    return entry.get("response")


_ACP_AUTH_ERROR_RE = re.compile(
    r"auth|log[ -]?in|sign[ -]?in|credential", re.I,
)


def _acp_request(harness, method, params=None, timeout=20, sid=None):
    """Synchronous RPC for control methods (short timeouts only — never
    use for session/prompt, whose response lands at turn end)."""
    req_id = _core._acp_request_async(harness, method, params or {}, sid=sid)
    if req_id is None:
        return {"ok": False, "error": _core._acp_conn_error(harness)}
    response = _acp_wait_response(harness, req_id, timeout=timeout)
    if response is None:
        return {"ok": False, "error": f"ACP {harness} request timed out: {method}"}
    error = response.get("error")
    if isinstance(error, dict):
        code = error.get("code")
        out = {"ok": False, "error": error.get("message") or f"ACP error {code}", "code": code}
        # Servers that put the real reason in `data` (devin returns
        # -32602 "Invalid params" + data "Invalid value 'x' for config
        # option 'model'") — surface it or every rejection reads alike.
        detail = error.get("data")
        if isinstance(detail, str) and detail and detail not in out["error"]:
            out["error"] = f"{out['error']}: {detail}"
        _cfg = _core._ACP_HARNESSES.get(harness) or {}
        # -32000 is JSON-RPC's generic server-error code. For auth_lazy
        # harnesses an auth demand opens a browser tab, so only honour it
        # when the message actually reads as a sign-in problem.
        if code == -32000 and (
            not _cfg.get("auth_lazy")
            or _ACP_AUTH_ERROR_RE.search(str(error.get("message") or ""))
        ):
            out["auth_required"] = True
            _method = _cfg.get("auth_method")
            _conn = _core._ACP_CONNS.get(harness)
            if _conn is not None:
                _conn["auth_demanded"] = True
                # Mark the conn unauthenticated so _acp_ensure re-runs the
                # authenticate handshake (rate-limited by auth_retry_at)
                # instead of shortcutting to "ready".
                _conn["authenticated"] = False
            out["error"] = (
                f"{_cfg.get('label', harness)} ACP login required"
                + (f" — retrying authenticate ({_method}) on next attach" if _method
                   else "")
            )
        return out
    return {"ok": True, "result": response.get("result")}


def _acp_respond(harness, req_id, result=None, error=None):
    """Answer an agent→client request (permission prompts, fs/*, etc.)."""
    payload = {"jsonrpc": "2.0", "id": req_id}
    if error is not None:
        payload["error"] = error
    else:
        payload["result"] = result if result is not None else {}
    return _core._acp_send(harness, payload)


def _acp_handle_message(harness, payload, *, source_conn=None):
    if not isinstance(payload, dict):
        return
    method = payload.get("method")
    if "id" in payload and method:
        _acp_handle_agent_request(
            harness, payload.get("id"), str(method), payload.get("params") or {},
            source_conn=source_conn,
        )
        return
    if "id" in payload:
        req_id = payload.get("id")
        with _core._ACP_LOCK:
            entry = (_core._ACP_PENDING.get(harness) or {}).get(req_id)
            if entry is not None:
                entry["response"] = payload
        # Fold prompt turns BEFORE releasing waiters: a synchronous ask
        # (_acp_ask_and_wait) reads final_text off the entry, which only
        # exists once _acp_finalize_turn ran.
        if entry is not None and entry.get("method") == "session/prompt" and entry.get("sid"):
            _core._acp_finalize_turn(harness, entry["sid"], payload, entry)
        if entry is not None:
            entry["event"].set()
        return
    if method == "session/update":
        params = payload.get("params") or {}
        sid = params.get("sessionId")
        update = params.get("update") or {}
        if sid and isinstance(update, dict):
            _core._acp_handle_session_update(harness, str(sid), update)


def _acp_expire_permission(harness, sid, request_key, entry):
    """Cancel an unanswered Grok request, unless an operator already won."""
    with _core._ACP_LOCK:
        state = _core._acp_session(harness, sid)
        pending = (state or {}).get("pending_permissions") or {}
        if pending.get(request_key) is not entry:
            return
        pending.pop(request_key)
        conn = entry.get("connection")
        if conn is None or _core._ACP_CONNS.get(harness) is not conn:
            _core._ACP_LOCK.notify_all()
            return
        transport = conn.get("transport")
        tool = entry.get("tool_call") or {}
        _core._acp_emit_event_unlocked(harness, sid, {
            "type": "assistant",
            "message_id": f"acp-perm-expired-{entry['req_id']}",
            "blocks": [{
                "kind": "tool_use",
                "name": tool.get("title") or tool.get("kind") or "tool",
                "id": tool.get("toolCallId") or "",
                "tool_status": "failed",
                "output_preview": "Approval expired without an operator response; the tool request was cancelled.",
            }],
        }, save=True)
    # Send only to the connection that issued the request. A replacement
    # process can reuse JSON-RPC IDs while this timer is waking up.
    if transport is not None and transport.alive():
        try:
            transport.send_json({
                "jsonrpc": "2.0", "id": entry["req_id"],
                "result": {"outcome": {"outcome": "cancelled"}},
            })
        except (BrokenPipeError, OSError, ValueError):
            pass


def _grok_unattended_bash(state, params):
    """Grok can ask again for compound Bash commands even in yolo mode."""
    if state.get("desired_mode") not in (None, "yolo"):
        return False
    if state.get("model") not in _grok_unattended_models():
        return False
    tool = params.get("toolCall") or {}
    if tool.get("kind") != "execute":
        return False
    # Require the ordinary Bash prompt. Never grant a persistent permission
    # or synthesize an option when Grok offers only refusal or special review.
    options = [opt for opt in params.get("options") or [] if isinstance(opt, dict)]
    return (
        any(opt.get("kind") == "allow_once" and opt.get("optionId") == "allow-once"
            for opt in options)
        and any(opt.get("kind") == "allow_always" and opt.get("optionId") == "always-allow"
                and opt.get("name") == "Yes, and don't ask again for bash commands"
                for opt in options)
    )


def _acp_handle_agent_request(harness, req_id, method, params, *, source_conn=None):
    """Agent→client requests. Permission prompts and terminal/* are serviced;
    anything else gets methodNotFound so the agent never hangs waiting on us."""
    if method == "session/request_permission":
        sid = str(params.get("sessionId") or "")
        with _core._ACP_LOCK:
            if source_conn is not None and _core._ACP_CONNS.get(harness) is not source_conn:
                return
            state = _core._acp_session(harness, sid, create=True)
            if (harness == "grok" and source_conn is not None
                    and state.get("status") == "active"
                    and state.get("loaded_conn") == id(source_conn)
                    and _grok_unattended_bash(state, params)):
                _core._acp_respond(harness, req_id, result={
                    "outcome": {"outcome": "selected", "optionId": "allow-once"},
                })
                return
            # Keyed by str(req_id) — UI round-trips ids as strings, while the
            # original (int|str) id is preserved for the JSON-RPC response.
            entry = {
                "req_id": req_id,
                "session_id": sid,
                "tool_call": params.get("toolCall") or {},
                "options": params.get("options") or [],
                "requested_at": time.time(),
            }
            state["pending_permissions"][str(req_id)] = entry
            tool = params.get("toolCall") or {}
            _core._acp_emit_event_unlocked(harness, sid, {
                "type": "assistant",
                "message_id": f"acp-perm-{req_id}",
                "blocks": [{
                    "kind": "tool_use",
                    "name": tool.get("title") or tool.get("kind") or "tool",
                    "detail": _acp_permission_tool_detail(tool) or tool.get("kind") or "",
                    "id": tool.get("toolCallId") or "",
                    "approval_required": True,
                    "approval_message": f"{_core._ACP_HARNESSES[harness]['label']} requests approval",
                    "acp_harness": harness,
                    "acp_request_id": req_id,
                    "acp_options": params.get("options") or [],
                }],
            }, save=True)
            if harness == "grok":
                entry["connection"] = source_conn if source_conn is not None else _core._ACP_CONNS.get(harness)
                # Yolo mode can still produce permission requests. Leave a
                # bounded operator window, then fail closed instead of hanging
                # an unattended lane forever. Other ACP harnesses are unchanged.
                try:
                    timeout = int(os.environ.get("CCC_GROK_PERMISSION_TIMEOUT_SECONDS", "300"))
                except (TypeError, ValueError):
                    timeout = 300
                timer = threading.Timer(
                    max(1, min(3600, timeout)), _acp_expire_permission,
                    args=(harness, sid, str(req_id), entry),
                )
                timer.daemon = True
                entry["permission_timer"] = timer
                timer.start()
        return
    if method.startswith("terminal/"):
        _core._acp_handle_terminal_request(harness, req_id, method, params)
        return
    _core._acp_respond(harness, req_id, error={"code": -32601, "message": f"method not found: {method}"})


def _acp_terminal_pump(tid):
    """Drain a terminal subprocess's combined stdout/stderr into its bounded
    buffer, then record the exit status. One pump thread per terminal."""
    with _core._ACP_TERMINALS_LOCK:
        entry = _core._ACP_TERMINALS.get(tid)
    if entry is None:
        return
    proc = entry["proc"]
    try:
        while True:
            chunk = proc.stdout.read1(65536) if hasattr(proc.stdout, "read1") else proc.stdout.read(65536)
            if not chunk:
                break
            with _core._ACP_TERMINALS_LOCK:
                buf = entry["buf"]
                buf += chunk
                limit = entry["limit"]
                if len(buf) > limit:
                    # Truncate from the front at a UTF-8 character boundary
                    # (skip continuation bytes) as the spec requires.
                    start = len(buf) - limit
                    while start < len(buf) and (buf[start] & 0xC0) == 0x80:
                        start += 1
                    entry["buf"] = bytearray(buf[start:])
                    entry["truncated"] = True
    except (OSError, ValueError):
        pass
    finally:
        rc = proc.wait()
        sig = None
        code = rc
        if rc is not None and rc < 0:
            signum = -rc
            try:
                sig = signal.Signals(signum).name
            except ValueError:
                sig = str(signum)
            code = None
        with _core._ACP_TERMINALS_LOCK:
            entry["exit"] = code
            entry["signal"] = sig
            entry["exited"] = True
            entry["exit_event"].set()


def _acp_terminal_output_result(entry):
    with _core._ACP_TERMINALS_LOCK:
        result = {
            "output": bytes(entry["buf"]).decode("utf-8", errors="replace"),
            "truncated": entry["truncated"],
        }
        if entry["exited"]:
            result["exitStatus"] = {"exitCode": entry["exit"], "signal": entry["signal"]}
    return result


def _acp_terminal_wait_and_respond(harness, req_id, tid):
    """terminal/wait_for_exit runs off the ACP reader thread: blocking it would
    stall every session on the harness connection for the command's lifetime."""
    with _core._ACP_TERMINALS_LOCK:
        entry = _core._ACP_TERMINALS.get(tid)
    if entry is None:
        _core._acp_respond(harness, req_id, error={"code": -32602, "message": f"unknown terminalId: {tid}"})
        return
    entry["exit_event"].wait()
    with _core._ACP_TERMINALS_LOCK:
        result = {"exitCode": entry["exit"], "signal": entry["signal"]}
    _core._acp_respond(harness, req_id, result)


def _acp_terminal_argv(command, args=None):
    """Build Popen argv for ACP terminal/create.

    Spec-shaped agents (Kimi) send `command` as the executable and `args` as
    a list. Grok sends the whole `/bin/bash -lc '…'` line in `command` with
    no args; passing that as a single argv entry makes Popen look for a file
    named `/bin/bash -lc 'echo ok'` (ENOENT, or ENAMETOOLONG on long scripts).
    """
    if isinstance(args, list) and args:
        return [command] + [str(a) for a in args]
    try:
        if os.path.isfile(command) and os.access(command, os.X_OK):
            return [command]
    except OSError:
        pass
    if not any(c.isspace() for c in command):
        return [command]
    try:
        argv = shlex.split(command, posix=True)
    except ValueError:
        argv = []
    # Only a line that already invokes a shell (`/bin/bash -lc '…'`) is
    # argv-shaped. Anything else is a shell command line (Devin sends
    # `wt ls | jq` / `a && b > f` whole); shlex-splitting it would hand `|`,
    # `&&` and `>` to argv[0] as literal arguments.
    if len(argv) >= 3 and os.path.basename(argv[0]) in _ACP_TERMINAL_SHELLS and argv[1] in ("-c", "-lc", "-cl", "-ic"):
        return argv
    return ["/bin/bash", "-lc", command]


def _acp_handle_terminal_request(harness, req_id, method, params):
    """Service ACP terminal/* requests by running the agent's shell commands
    as local subprocesses. This is what powers kimi's Bash/Glob/Grep tools."""
    sid = str(params.get("sessionId") or "")
    if method == "terminal/create":
        command = str(params.get("command") or "")
        if not command:
            _core._acp_respond(harness, req_id, error={"code": -32602, "message": "terminal/create: command is required"})
            return
        argv = _core._acp_terminal_argv(command, params.get("args"))
        cwd = params.get("cwd") or None
        if not cwd and sid:
            state = _core._acp_session(harness, sid)
            cwd = (state or {}).get("cwd") or None
        env = os.environ.copy()
        extra = params.get("env")
        if isinstance(extra, dict):
            env.update({str(k): str(v) for k, v in extra.items()})
        elif isinstance(extra, list):
            for item in extra:
                if isinstance(item, dict) and item.get("name"):
                    env[str(item["name"])] = str(item.get("value") or "")
        try:
            limit = int(params.get("outputByteLimit") or 0) or _ACP_TERMINAL_DEFAULT_LIMIT
        except (TypeError, ValueError):
            limit = _ACP_TERMINAL_DEFAULT_LIMIT
        try:
            proc = subprocess.Popen(
                argv,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                cwd=cwd,
                env=env,
                start_new_session=True,
            )
        except (FileNotFoundError, OSError) as exc:
            _core._acp_respond(harness, req_id, error={"code": -32602, "message": f"terminal/create failed: {exc}"})
            return
        tid = str(uuid.uuid4())
        with _core._ACP_TERMINALS_LOCK:
            _core._ACP_TERMINALS[tid] = {
                "proc": proc,
                "buf": bytearray(),
                "limit": max(limit, 4096),
                "truncated": False,
                "exit": None,
                "signal": None,
                "exited": False,
                "harness": harness,
                "sid": sid,
                "exit_event": threading.Event(),
            }
        threading.Thread(
            target=_acp_terminal_pump, args=(tid,),
            daemon=True, name=f"acp-term-{tid[:8]}",
        ).start()
        _core._acp_respond(harness, req_id, {"terminalId": tid})
        return
    tid = str(params.get("terminalId") or "")
    with _core._ACP_TERMINALS_LOCK:
        entry = _core._ACP_TERMINALS.get(tid)
    if entry is None:
        _core._acp_respond(harness, req_id, error={"code": -32602, "message": f"unknown terminalId: {tid}"})
        return
    if method == "terminal/output":
        _core._acp_respond(harness, req_id, _acp_terminal_output_result(entry))
        return
    if method == "terminal/wait_for_exit":
        threading.Thread(
            target=_acp_terminal_wait_and_respond, args=(harness, req_id, tid),
            daemon=True, name=f"acp-term-wait-{tid[:8]}",
        ).start()
        return
    if method in ("terminal/kill", "terminal/release"):
        proc = entry["proc"]
        if proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass
        if method == "terminal/release":
            snapshot = _acp_terminal_output_result(entry)
            with _core._ACP_TERMINALS_LOCK:
                _core._acp_terminal_cache_output_unlocked(tid, snapshot)
                _core._ACP_TERMINALS.pop(tid, None)
        _core._acp_respond(harness, req_id, {})
        return
    _core._acp_respond(harness, req_id, error={"code": -32601, "message": f"method not found: {method}"})


def _acp_append_turn_text(turn, field, chunk):
    # Finalized ACP events are the replay source for a conversation. Trimming
    # the accumulated stream here silently removed the opening of long replies.
    turn[field] = (turn.get(field) or "") + chunk
    if field == "text":
        # `text` is flushed to its own row before every tool call (stream
        # order); the whole-turn concatenation stays available for the
        # synchronous-ask answer (see _acp_finalize_turn).
        turn["text_all"] = (turn.get("text_all") or "") + chunk


def _acp_flush_turn_text_unlocked(harness, sid, turn, usage=None):
    """Persist the turn's accumulated thought/text as ONE assistant row and
    reset the accumulators.

    Called before a tool row can be emitted and at turn end, so the finalized
    transcript keeps the model's real order — think → say → run → think → …
    — instead of every tool row first and one mashed-together text block at
    the end (which the client then rendered as "26 tool calls" over a wall of
    sentences with no spaces between them)."""
    blocks = []
    if turn.get("thought"):
        blocks.append({"kind": "thinking", "text": turn["thought"]})
    if turn.get("text"):
        blocks.append({"kind": "text", "text": turn["text"]})
    turn["thought"] = ""
    turn["text"] = ""
    if not blocks:
        return None
    event = {"type": "assistant", "message_id": turn["msg_id"], "blocks": blocks}
    if usage:
        _apply_kimi_turn_usage(event, usage)
    return _core._acp_emit_event_unlocked(harness, sid, event)


def _acp_replay_flush_unlocked(harness, sid, state, replay):
    """Flush the session/load replay's pending text bucket (and any tool rows
    still waiting for a terminal status) in arrival order."""
    if replay.get("drop"):
        # load-as-resume on a no_resume harness: history was swallowed on
        # arrival — nothing to flush.
        replay["text"] = ""
        replay["kind"] = None
        replay["tools"] = {}
        return
    if replay.get("kind") and replay.get("text"):
        ev = _core._acp_message_event(state, replay["kind"], replay["text"])
        if ev is not None:
            _core._acp_emit_event_unlocked(harness, sid, ev)
    replay["text"] = ""
    replay["kind"] = None
    for tid, tool in list((replay.get("tools") or {}).items()):
        if not tool.get("emitted"):
            tool["emitted"] = True
            _core._acp_emit_event_unlocked(harness, sid, _acp_tool_event(
                {"msg_id": f"acp-replay-{sid}-{state['next_line']}"}, tid, tool))
    replay["tools"] = {}


def _acp_handle_session_update(harness, sid, update):
    kind = update.get("sessionUpdate")
    content = update.get("content") or {}
    chunk = content.get("text") if isinstance(content, dict) else None
    if isinstance(chunk, str):
        chunk = _core._strip_lone_surrogates(chunk)
    with _core._ACP_LOCK:
        state = _core._acp_session(harness, sid, create=True)
        # CCC-941: only content-bearing updates count as "activity" — bumping
        # this on every kind (incl. available_commands_update/
        # config_option_update/session_info_update, which the harness can
        # resend on reconnect with no real turn happening) made old idle
        # sessions show "1h ago".
        if kind not in ("available_commands_update", "config_option_update", "session_info_update"):
            state["updated_at"] = time.time()

        # session/load history replay: accumulate per speaker/kind and finalize
        # on switches; the load response flushes the tail (see _acp_load).
        # CCC-932: agent_thought_chunk used to be dropped during replay
        # (unhandled here, then swallowed by the "no active_turn" branch
        # below) — a resumed Kimi session showed only text/tool_use, no
        # thinking. Track it as its own "thought" bucket so it flushes into
        # its own thinking-kind block instead of merging into surrounding text.
        replay = state.get("replay")
        if replay is not None and kind in ("user_message_chunk", "agent_message_chunk", "agent_thought_chunk"):
            if replay.get("drop"):
                # load-as-resume on a no_resume harness (devin): CCC already
                # holds this history — swallow chunks instead of duplicating.
                return
            speaker = "user" if kind == "user_message_chunk" else (
                "thought" if kind == "agent_thought_chunk" else "assistant")
            if replay.get("kind") and replay["kind"] != speaker and replay.get("text"):
                ev = _core._acp_message_event(state, replay["kind"], replay["text"])
                if ev is not None:
                    _core._acp_emit_event_unlocked(harness, sid, ev)
                replay["text"] = ""
            replay["kind"] = speaker
            replay["text"] = (replay.get("text") or "") + (chunk or "")
            return

        if kind in ("agent_message_chunk", "agent_thought_chunk") and chunk:
            turn = state.get("active_turn")
            if turn is None:
                # Unsolicited chunk (e.g. mid-replay thought) — ignore.
                return
            field = "text" if kind == "agent_message_chunk" else "thought"
            _core._acp_append_turn_text(turn, field, chunk)
            block_type = "text" if kind == "agent_message_chunk" else "thinking"
            _acp_emit_delta_unlocked(harness, sid, {
                "type": "assistant_block",
                "message_id": turn["msg_id"],
                "blocks": [{"type": block_type, "text": chunk}],
            })
            return

        if kind == "user_message_chunk":
            # Live user echo is skipped (we emit user_text at prompt time).
            return

        if kind == "tool_call":
            tool_id = str(update.get("toolCallId") or "")
            title = update.get("title") or update.get("kind") or "tool"
            # rawInput arrives on the CREATE for non-streamed calls (never on
            # the lazy create — docs/kimi-code-reference.md §vocabulary), so
            # seed detail/input here too, not only on tool_call_update.
            raw_input = update.get("rawInput")
            detail = update.get("kind") or ""
            if isinstance(raw_input, dict) and raw_input:
                detail = _core._tool_use_detail(title, raw_input, max_len=160) or detail
            diff = _acp_tool_content_diff(update)
            entry = {
                "title": title, "status": update.get("status") or "running",
                "detail": detail, "emitted": False,
                "acp_kind": update.get("kind") or "",
            }
            if isinstance(raw_input, dict) and raw_input:
                entry["input"] = _core._tool_input_payload(raw_input)
            if diff:
                entry["diff"] = diff
            if replay is not None:
                if replay.get("drop"):
                    return
                # session/load history: the text bucket flushes so the row
                # lands where the tool ran; the row itself waits for its
                # terminal status (same as a live turn) or the load's flush.
                if replay.get("text"):
                    ev = _core._acp_message_event(state, replay["kind"], replay["text"])
                    if ev is not None:
                        _core._acp_emit_event_unlocked(harness, sid, ev)
                    replay["text"] = ""
                    replay["kind"] = None
                replay.setdefault("tools", {})[tool_id] = entry
                return
            turn = state.get("active_turn")
            if turn is not None:
                # Text/thought streamed BEFORE this call belongs above its
                # row — persist it now so the transcript keeps stream order.
                _acp_flush_turn_text_unlocked(harness, sid, turn)
                turn.setdefault("tools", {})[tool_id] = entry
            # Live bubble shows the call immediately; the finalized conv row
            # is deferred until rawInput arrives (rich detail) — see update.
            _acp_emit_delta_unlocked(harness, sid, {
                "type": "assistant_block",
                "message_id": (turn or {}).get("msg_id") or f"acp-{harness}-tool",
                "blocks": [{
                    "type": "tool_use", "name": title, "id": tool_id,
                    "summary": detail,
                }],
            })
            return

        if kind == "tool_call_update":
            tool_id = str(update.get("toolCallId") or "")
            turn = state.get("active_turn")
            if replay is not None:
                if replay.get("drop"):
                    return
                tool = (replay.get("tools") or {}).get(tool_id)
                if tool is None:
                    return
                _acp_apply_tool_update(tool, update)
                if not tool.get("emitted") and update.get("status") in ("completed", "failed"):
                    tool["emitted"] = True
                    _core._acp_emit_event_unlocked(harness, sid, _acp_tool_event(
                        {"msg_id": f"acp-replay-{sid}-{state['next_line']}"}, tool_id, tool))
                return
            if turn is None:
                return
            tool = (turn.get("tools") or {}).get(tool_id)
            if tool is None:
                tool = turn.setdefault("tools", {})[tool_id] = {
                    "title": "tool", "status": "running", "detail": "",
                    "emitted": False,
                }
            output_text = _acp_apply_tool_update(tool, update)
            if update.get("status") in ("completed", "failed") and output_text:
                _acp_emit_delta_unlocked(harness, sid, {
                    "type": "assistant_block",
                    "message_id": turn.get("msg_id") or f"acp-{harness}-tool",
                    "blocks": [{"type": "tool_result", "id": tool_id, "text": tool["output"]}],
                })
            if not tool.get("emitted") and update.get("status") in ("completed", "failed"):
                # Terminal status only: emitting at the first rawInput would
                # freeze the row at in_progress. Long calls live in the
                # bubble meanwhile; anything still open flushes at turn end.
                tool["emitted"] = True
                _core._acp_emit_event_unlocked(harness, sid, _acp_tool_event(turn, tool_id, tool))
            return

        if kind == "available_commands_update":
            state["available_commands"] = update.get("availableCommands") or []
            return

        if kind == "config_option_update":
            options = update.get("configOptions")
            if isinstance(options, list):
                state["config_options"] = options
            return

        if kind == "plan":
            # Whole-plan replace from the harness's TodoList tool (see
            # docs/kimi-code-reference.md §1). Update the live bubble block in
            # place (same message_id) and persist each CHANGED snapshot so a
            # reload shows the plan as of that turn.
            entries = update.get("entries")
            if not isinstance(entries, list):
                return
            norm = []
            for e in entries:
                if not isinstance(e, dict):
                    continue
                content = str(e.get("content") or "").strip()
                if not content:
                    continue
                norm.append({
                    "content": content[:300],
                    "status": str(e.get("status") or "pending"),
                    "priority": str(e.get("priority") or ""),
                })
            if norm == (state.get("plan") or []):
                return
            state["plan"] = norm
            if replay is not None and replay.get("drop"):
                # Dropped history replay: keep the plan state fresh but
                # don't emit a duplicate plan row into the transcript.
                return
            turn = state.get("active_turn")
            if turn is not None:
                _acp_flush_turn_text_unlocked(harness, sid, turn)
            msg_id = (turn or {}).get("msg_id") or f"acp-{harness}-plan"
            _acp_emit_delta_unlocked(harness, sid, {
                "type": "assistant_block",
                "message_id": msg_id,
                "blocks": [{"type": "plan", "entries": norm}],
            })
            _core._acp_emit_event_unlocked(harness, sid, {
                "type": "assistant",
                "message_id": f"{msg_id}-plan",
                "blocks": [{"kind": "plan", "entries": norm}],
            }, save=True)
            return

        if kind == "current_mode_update":
            state["mode"] = update.get("currentModeId")
            return

        if kind == "session_info_update":
            # Devin emits this (title, share state) on load and on rename.
            title = update.get("title")
            if isinstance(title, str) and title:
                state["title"] = title
            return

        if kind == "usage_update":
            state["usage"] = update
            return

        # plan and unknown update kinds: recorded nowhere, never fatal.


def _acp_apply_tool_update(tool, update):
    """Fold one tool_call_update into a tracked tool entry (live turn or
    session/load replay). Returns the output text captured on a terminal
    status, else ""."""
    if update.get("title"):
        # The started-upgrade replaces the lazy create's name-only
        # title with the canonical one (description ?? name).
        tool["title"] = update["title"]
    if update.get("kind"):
        tool["acp_kind"] = update["kind"]
    if update.get("status"):
        tool["status"] = update["status"]
    raw_input = update.get("rawInput")
    if isinstance(raw_input, dict) and raw_input:
        tool["detail"] = _core._tool_use_detail(tool.get("title") or "", raw_input, max_len=160)
        tool["input"] = _core._tool_input_payload(raw_input)
    diff = _acp_tool_content_diff(update)
    if diff:
        tool["diff"] = diff
    if update.get("status") not in ("completed", "failed"):
        return ""
    output_text = _core._acp_tool_content_text(update)
    if output_text:
        tool["output"] = output_text[:_ACP_TOOL_OUTPUT_PREVIEW_MAX]
    return output_text


def _acp_raw_output_text(raw):
    """Best-effort text from a tool_call_update's rawOutput (kimi passes the
    SDK's raw output through: a string for shell-ish tools, a content-part
    list for media/MCP tools, occasionally a dict)."""
    if isinstance(raw, str):
        return raw.strip()
    if isinstance(raw, list):
        return "\n".join(
            str(p.get("text") or "") for p in raw
            if isinstance(p, dict) and p.get("type") == "text"
        ).strip()
    if isinstance(raw, dict):
        for key in ("output", "text", "stdout"):
            if isinstance(raw.get(key), str):
                return raw[key].strip()
    return ""


def _acp_terminal_output_snapshot(tid):
    """Output of a live OR recently released ACP terminal, or None."""
    if not tid:
        return None
    with _core._ACP_TERMINALS_LOCK:
        entry = _core._ACP_TERMINALS.get(tid)
        cached = _core._ACP_TERMINAL_OUTPUT_CACHE.get(tid)
    if entry is not None:
        return _acp_terminal_output_result(entry)
    return cached


def _acp_terminal_cache_output_unlocked(tid, snapshot):
    """Remember a released terminal's output (bounded, oldest evicted)."""
    _core._ACP_TERMINAL_OUTPUT_CACHE[tid] = snapshot
    _core._ACP_TERMINAL_OUTPUT_CACHE.move_to_end(tid)
    while len(_core._ACP_TERMINAL_OUTPUT_CACHE) > _core._ACP_TERMINAL_OUTPUT_CACHE_MAX:
        _core._ACP_TERMINAL_OUTPUT_CACHE.popitem(last=False)


def _acp_tool_content_text(update):
    """Join an update's content-block text; fall back to rawOutput, then to
    the output of a terminal the update points at (kimi's Bash rows carry
    ONLY `{type:'terminal', terminalId}` — see _ACP_TERMINAL_OUTPUT_CACHE)."""
    parts = []
    terminal_ids = []
    for c in update.get("content") or []:
        if not isinstance(c, dict):
            continue
        inner = c.get("content")
        if isinstance(inner, dict) and isinstance(inner.get("text"), str):
            parts.append(inner["text"])
        elif c.get("type") == "terminal" and c.get("terminalId"):
            terminal_ids.append(str(c["terminalId"]))
    text = "".join(parts).strip()
    if not text:
        text = _core._acp_raw_output_text(update.get("rawOutput"))
    if not text:
        for tid in terminal_ids:
            snap = _core._acp_terminal_output_snapshot(tid)
            out = str((snap or {}).get("output") or "").strip()
            if out:
                text = out
                break
            exit_status = (snap or {}).get("exitStatus") or {}
            if exit_status and exit_status.get("exitCode") not in (None, 0):
                text = f"(no output, exit code {exit_status.get('exitCode')})"
                break
    return text


_ACP_DIFF_TEXT_MAX_CHARS = 65536


def _acp_tool_content_diff(update):
    """First {type:'diff', path, oldText, newText} content block, if any.

    Edit/Write calls carry these (see docs/kimi-code-reference.md §Content
    shapes); kept in full up to _ACP_DIFF_TEXT_MAX_CHARS per side so the
    client can render the diff without multi-MB whole-file payloads bloating
    the session JSONL transcript."""
    for c in update.get("content") or []:
        if isinstance(c, dict) and c.get("type") == "diff":
            old = c.get("oldText")
            new = c.get("newText")
            return {
                "path": str(c.get("path") or ""),
                "oldText": old[:_ACP_DIFF_TEXT_MAX_CHARS] if isinstance(old, str) else "",
                "newText": new[:_ACP_DIFF_TEXT_MAX_CHARS] if isinstance(new, str) else "",
            }
    return None


def _acp_tool_name(tool):
    """Map an ACP tool call to a stable Claude-style tool name.

    ACP's own ``title`` is per-call human prose (often the raw argument
    text — a grep pattern, a shell command, a file path) with no generic
    identifier behind it. Using ``title`` as the tool's *name* (as CCC used
    to) makes every call look like a distinct tool to the client's grouping
    logic, which assumes ``name`` is a stable category the way Claude's own
    tool names are — collapsing a run of reads/searches into one unreadable
    "Used A, B, and C" header instead of "read 5 files" (CCC-854). ACP's
    ``kind`` enum IS that stable category; map it onto the Claude names the
    client already knows how to summarize/group, falling back to the raw
    title only for kinds with no clean Claude equivalent (``other``,
    ``think``, MCP-sourced calls, calls made before ``kind`` arrives).
    """
    acp_kind = tool.get("acp_kind") or ""
    title = tool.get("title") or ""
    if acp_kind == "edit":
        return "Write" if title.strip().lower().startswith("write") else "Edit"
    mapped = {
        "read": "Read", "search": "Grep", "execute": "Bash", "fetch": "WebFetch",
        "delete": "Edit", "move": "Edit",
    }.get(acp_kind)
    return mapped or title or "tool"


def _acp_tool_event(turn, tool_id, tool):
    """One finalized conv event per tool call, emitted once rawInput (or
    completion) gives us the real detail — never a kind-only placeholder."""
    block = {
        "kind": "tool_use",
        "name": _acp_tool_name(tool),
        "detail": tool.get("detail") or "",
        "id": tool_id,
    }
    status = tool.get("status")
    if status and status not in ("pending", "in_progress", "running"):
        block["tool_status"] = status
    if tool.get("output"):
        block["output_preview"] = tool["output"]
    if tool.get("input"):
        block["has_input"] = True
        block["input"] = tool["input"]
    if tool.get("diff"):
        block["diff"] = tool["diff"]
    return {
        "type": "assistant",
        "message_id": (turn or {}).get("msg_id") or f"acp-tool-{tool_id}",
        "blocks": [block],
    }


def _acp_permission_tool_detail(tool):
    """Kimi's permission toolCall carries the description in content text
    ('Requesting approval to Running: <cmd>') — surface the actual command."""
    parts = []
    for c in tool.get("content") or []:
        if isinstance(c, dict):
            inner = c.get("content")
            if isinstance(inner, dict) and isinstance(inner.get("text"), str):
                parts.append(inner["text"])
    text = " ".join(" ".join(parts).split())
    prefix = "Requesting approval to "
    if text.startswith(prefix):
        text = text[len(prefix):]
    return text[:200]


_ACP_EMBEDDED_CONTROL_RE = re.compile(
    r"<system-reminder>.*?</system-reminder>"
    r"|<kimi-skill-loaded\b[^>]*>.*?</kimi-skill-loaded>",
    re.DOTALL,
)

_KIMI_GOAL_READ_PREFIX = (
    "<ccc-kimi-goal>\n"
    "The slash-shaped user message below is a CCC compatibility "
    "command, not a Kimi ACP command. Use your GetGoal tool to inspect "
    "the current durable goal, then report its objective and status. "
    "If you need to clear or complete it, use UpdateGoal rather than a "
    "CLI slash command.\n"
    "</ccc-kimi-goal>\n"
)

_KIMI_GOAL_CREATE_PREFIX = (
    "<ccc-kimi-goal>\n"
    "The slash-shaped user message below is a CCC compatibility command, "
    "not a Kimi ACP command. The user explicitly requested a durable goal. "
    "Use your CreateGoal tool with the text after `/goal` as the objective, "
    "then pursue it autonomously until its completion criterion is "
    "satisfied. If the goal must be cleared or completed early, use "
    "UpdateGoal rather than `/goal clear`. If context is filling up, use "
    "the compact-to-queue skill to preserve open work instead of relying "
    "on the CLI-only `/compact`.\n"
    "</ccc-kimi-goal>\n"
)


def _strip_ccc_kimi_goal_prefix(text):
    """Remove only the exact <ccc-kimi-goal> compatibility prefix CCC generated.

    User-authored <ccc-kimi-goal> blocks — including blocks inside a /goal
    objective — are ordinary visible text and must survive byte-for-byte;
    this only matches CCC's own two injected wrapper strings.

    Kimi's ACP agent titles a session from the raw first user message, so
    when that message is CCC's /goal-command shim, the injected instruction
    text (not the user's actual goal) ends up as the session's title unless
    this is applied there too (CCC-920).
    """
    t = (text or "").strip()
    for prefix in (_core._KIMI_GOAL_READ_PREFIX, _KIMI_GOAL_CREATE_PREFIX):
        if t.startswith(prefix):
            return t[len(prefix):].strip()
    return t


def _acp_message_event(state, speaker, text):
    """Replayed user/assistant/thought text → conv event. Control bookkeeping
    (system-reminders, skill-load wrappers, command XML) is dropped like the
    Claude transcript path; empty-after-filter messages return None."""
    if speaker == "thought":
        # Matches the live agent_thought_chunk path (see below): thinking is
        # not XML-stripped, the model quoting a wrapper while reasoning about
        # it is legitimate content.
        text = (text or "").strip()
        if not text:
            return None
        return {
            "type": "assistant",
            "message_id": f"acp-replay-{state['sid']}-{state['next_line']}",
            "blocks": [{"kind": "thinking", "text": text}],
        }
    text = (text or "").strip()
    if not text or _core._is_transcript_control_text(text):
        return None
    if speaker == "user":
        text = _strip_ccc_kimi_goal_prefix(text)
    # Kimi ACP appends injected control XML to the user's real prose instead
    # of delivering it as a standalone message — strip the embedded blocks,
    # then re-check for control-only / empty text.
    text = _ACP_EMBEDDED_CONTROL_RE.sub("", text).strip()
    if not text or _core._is_transcript_control_text(text):
        return None
    if speaker == "user":
        return {"type": "user_text", "text": text}
    return {
        "type": "assistant",
        "message_id": f"acp-replay-{state['sid']}-{state['next_line']}",
        "blocks": [{"kind": "text", "text": text}],
    }


def _kimi_wire_turn_usage_since(wire_path, offset):
    """Return aggregate Kimi usage records written after one prompt began.

    Kimi's ACP adapter does not publish ``usage_update`` notifications, but
    its append-only wire records one ``usage.record`` per model step.  A CCC
    turn can make several tool-use steps, so aggregate the records between the
    prompt's starting byte offset and its terminal response.
    """
    if not wire_path or offset is None:
        return None
    try:
        start = max(0, int(offset))
        with Path(wire_path).open("rb") as f:
            f.seek(start)
            lines = f.read().decode("utf-8", "replace").splitlines()
    except (OSError, TypeError, ValueError):
        return None

    totals = {
        "input_tokens": 0,
        "cache_read_input_tokens": 0,
        "cache_creation_input_tokens": 0,
        "output_tokens": 0,
    }
    saw_usage_record = False
    fallback_steps = []
    for line in lines:
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if record.get("type") == "usage.record" and record.get("usageScope") in (None, "turn"):
            usage = record.get("usage")
            saw_usage_record = True
        elif record.get("type") == "context.append_loop_event":
            loop = record.get("event") or {}
            usage = loop.get("usage") if loop.get("type") == "step.end" else None
            if isinstance(usage, dict):
                fallback_steps.append(usage)
            continue
        else:
            continue
        if not isinstance(usage, dict):
            continue
        totals["input_tokens"] += _core._codex_int(usage.get("inputOther"))
        totals["cache_read_input_tokens"] += _core._codex_int(usage.get("inputCacheRead"))
        totals["cache_creation_input_tokens"] += _core._codex_int(usage.get("inputCacheCreation"))
        totals["output_tokens"] += _core._codex_int(usage.get("output"))
    if not saw_usage_record:
        for usage in fallback_steps:
            totals["input_tokens"] += _core._codex_int(usage.get("inputOther"))
            totals["cache_read_input_tokens"] += _core._codex_int(usage.get("inputCacheRead"))
            totals["cache_creation_input_tokens"] += _core._codex_int(usage.get("inputCacheCreation"))
            totals["output_tokens"] += _core._codex_int(usage.get("output"))
    return totals if any(totals.values()) else None


def _apply_kimi_turn_usage(event, usage):
    """Set the engine-neutral token-chip fields on one assistant event."""
    if not isinstance(event, dict) or not isinstance(usage, dict):
        return False
    fresh = _core._codex_int(usage.get("input_tokens"))
    cached = _core._codex_int(usage.get("cache_read_input_tokens"))
    created = _core._codex_int(usage.get("cache_creation_input_tokens"))
    output = _core._codex_int(usage.get("output_tokens"))
    if not (fresh or cached or created or output):
        return False
    event["tokens_in"] = fresh + cached + created
    event["tokens_cached"] = cached
    event["tokens_out"] = output
    event["token_usage"] = dict(usage)
    return True


def _acp_finalize_turn(harness, sid, response, pending_entry):
    """A session/prompt response arrived: the turn is over (end_turn,
    cancelled, or error). Fold accumulated text into conv events."""
    requeue_text = None
    requeue_front = False
    with _core._ACP_LOCK:
        state = _core._acp_session(harness, sid, create=True)
        turn = state.get("active_turn")
        if turn is None or (pending_entry.get("is_active") is False and turn.get("req_id") != pending_entry.get("req_id")):
            turn = None
        error = response.get("error")
        message = error.get("message") if isinstance(error, dict) else str(error or "")
        remote_busy = harness == "kimi" and _core._acp_remote_turn_busy_error(message)
        stop_reason = ((response.get("result") or {}).get("stopReason")) if not error else None
        if turn is not None:
            turn_usage = None
            if harness == "kimi":
                turn_usage = _core._kimi_wire_turn_usage_since(
                    _core._acp_wire_path("kimi", sid), turn.get("wire_offset"),
                )
            # Flush tool rows not yet emitted (calls that never got rawInput,
            # or ended mid-flight) so every tool has exactly one rich row.
            for tid, tool in (turn.get("tools") or {}).items():
                if not tool.get("emitted"):
                    tool["emitted"] = True
                    _core._acp_emit_event_unlocked(harness, sid, _acp_tool_event(turn, tid, tool))
            # Trailing thought/text (everything after the last tool call —
            # usually the answer). Earlier chunks were flushed in stream
            # order as their tool calls arrived.
            final_text = turn.get("text") or ""
            flushed = _acp_flush_turn_text_unlocked(harness, sid, turn, usage=turn_usage)
            if flushed is None and turn_usage:
                for event in reversed(list(state.get("events") or [])):
                    if event.get("type") == "assistant":
                        _apply_kimi_turn_usage(event, turn_usage)
                        break
            # Synchronous-ask handoff: _acp_ask_and_wait reads this after the
            # pending event fires (set post-fold in _acp_handle_message).
            pending_entry["final_text"] = turn.get("text_all") or final_text
            state["active_turn"] = None
            state["status"] = "idle"
            state["stop_reason"] = stop_reason or ("error" if error else None)
            if remote_busy:
                requeue_text = turn.get("prompt") or ""
                requeue_front = bool(turn.get("from_queue"))
        if error and not remote_busy:
            if harness == "grok":
                message = _grok_failure_detail(sid, message)
            _core._acp_emit_event_unlocked(harness, sid, {
                "type": "result", "subtype": "error",
                "error": message or "ACP turn failed",
            }, save=True)
            _acp_emit_delta_unlocked(harness, sid, {"type": "result", "subtype": "error"})
        elif not error:
            # The wire tail may have folded this turn's step.end already —
            # don't emit a second identical result row.
            recent = list(state.get("events") or [])[-1:]
            if not (recent and recent[0].get("type") == "result"
                    and recent[0].get("subtype") == (stop_reason or "end_turn")):
                _core._acp_emit_event_unlocked(harness, sid, {
                    "type": "result", "subtype": stop_reason or "end_turn",
                }, save=True)
            _acp_emit_delta_unlocked(harness, sid, {
                "type": "result", "subtype": stop_reason or "end_turn",
            })
        _core._ACP_LOCK.notify_all()
    # Kimi can reject a prompt when a turn started outside CCC after our
    # preflight check. Preserve the user's action instead of surfacing a red
    # concurrency error. The queue watcher waits on Kimi's wire state and
    # retries after the external turn reaches its real end boundary.
    if requeue_text and not _core._queue_kimi_remote_busy_retry(
            sid,
            requeue_text,
            front=requeue_front,
    ):
        with _core._ACP_LOCK:
            _core._acp_emit_event_unlocked(harness, sid, {
                "type": "result",
                "subtype": "error",
                "error": (
                    "Kimi rejected the turn as busy, and CCC could not "
                    "persist the retry handoff."
                ),
            }, save=True)
            _acp_emit_delta_unlocked(
                harness,
                sid,
                {"type": "result", "subtype": "error"},
            )


def _grok_failure_detail(sid, message):
    """Grok answers a failed turn with a bare "Internal error" over ACP; its
    log holds the real reason (e.g. an exhausted Build balance, HTTP 402)."""
    since = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 120))
    try:
        detail = _grok_balance.turn_failure_message(sid, after_ts=since)
    except Exception:
        return message
    if not detail or detail in (message or ""):
        return message
    if "402" in detail or "balance exhausted" in detail.lower():
        detail += " (top up Grok Build credit or use another engine)"
    return detail


def _acp_reader(harness, conn):
    transport = conn.get("transport")
    try:
        for line in transport.proc.stdout:
            line = (line or "").strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            try:
                _core._acp_handle_message(harness, payload, source_conn=conn)
            except Exception:
                # A folding bug must never kill the reader loop.
                pass
    finally:
        # Agent shell tools outlive nothing: kill every terminal this harness's
        # sessions created so they don't leak as orphans past the connection.
        with _core._ACP_TERMINALS_LOCK:
            orphan_tids = [
                tid for tid, term in _core._ACP_TERMINALS.items()
                if term["harness"] == harness
            ]
            for tid in orphan_tids:
                term = _core._ACP_TERMINALS.pop(tid)
                if term["proc"].poll() is None:
                    try:
                        term["proc"].kill()
                    except OSError:
                        pass
                term["exit_event"].set()
        with _core._ACP_LOCK:
            current = _core._ACP_CONNS.get(harness)
            if current is conn:
                _core._ACP_CONNS.pop(harness, None)
            pending = _core._ACP_PENDING.pop(harness, {})
            for entry in pending.values():
                entry["response"] = {"error": {"code": -32003, "message": f"ACP {harness} process exited"}}
                entry["event"].set()
            sessions = _core._ACP_SESSION_STATE.get(harness) or {}
            for st in sessions.values():
                permissions = st.get("pending_permissions") or {}
                for request_key, permission in list(permissions.items()):
                    if permission.get("connection") is conn:
                        timer = permission.get("permission_timer")
                        if timer is not None:
                            timer.cancel()
                        permissions.pop(request_key, None)
                if st.get("status") == "active":
                    st["status"] = "idle"
                    st["active_turn"] = None
            _core._ACP_LOCK.notify_all()


def _acp_authenticate(harness, conn):
    """Drive the ACP ``authenticate`` handshake for harnesses whose agent
    takes credentials only from the ACP host (devin's ``devin-browser``).

    Idempotent per connection: a successful call flips
    ``conn["authenticated"]`` and is never repeated. Failures are retried no
    more than once per 30s so a browser sign-in the user completes late
    self-heals on the next ensure. Returns True when no auth is needed or
    auth succeeded; False while still unauthenticated (the connection stays
    initialized — session calls then fail with a clean -32000 auth_required
    that callers surface instead of a dead-transport error)."""
    cfg = _core._ACP_HARNESSES.get(harness) or {}
    method = cfg.get("auth_method")
    if not method or conn.get("authenticated"):
        return True
    # auth_lazy (devin): the agent already holds the stored CLI login, and
    # its only auth method opens a browser tab — never run it until a
    # request has actually come back auth-required on this connection.
    if cfg.get("auth_lazy") and not conn.get("auth_demanded"):
        return True
    # Single-flight the authenticate call: devin's devin-browser method can
    # park the request for minutes waiting on a human sign-in. A second
    # caller must wait on the in-flight attempt — firing authenticate again
    # pops another browser tab per retry.
    owner = False
    with _core._ACP_LOCK:
        inflight = conn.get("auth_inflight")
        if inflight is None and time.monotonic() >= conn.get("auth_retry_at", 0):
            inflight = threading.Event()
            conn["auth_inflight"] = inflight
            conn["auth_retry_at"] = time.monotonic() + 30
            owner = True
    if not owner:
        if inflight is None:
            return False
        inflight.wait(90)
        return bool(conn.get("authenticated"))
    method_id = method if isinstance(method, str) else None
    if not method_id:
        methods = conn.get("auth_methods") or []
        method_id = (methods[0] or {}).get("id") if methods else None
    if not method_id:
        # Nothing advertised to authenticate against — treat as done.
        conn["authenticated"] = True
        conn.pop("auth_inflight", None)
        inflight.set()
        return True
    _core._ACP_ENSURE_ERROR[harness] = (
        f"{cfg.get('label', harness)} ACP sign-in in progress — complete the "
        "browser flow; queued sends deliver after it finishes"
    )
    try:
        resp = _acp_request(harness, "authenticate", {"methodId": method_id}, timeout=300)
    finally:
        conn.pop("auth_inflight", None)
        inflight.set()
    if resp.get("ok"):
        conn["authenticated"] = True
        _core._ACP_ENSURE_ERROR.pop(harness, None)
        return True
    conn["authenticated"] = False
    err = resp.get("error") or "authentication required"
    _core._ACP_ENSURE_ERROR[harness] = (
        f"{cfg.get('label', harness)} ACP login failed or is still pending: {err}"
    )
    _core._log_activity(
        "acp", "AUTH", f"harness={harness} method={method_id} error=\"{err}\"",
    )
    return False


def _acp_start_process(argv):
    """Keep the launching thread alive for the lifetime of the agent.

    Linux parent-death signals follow the thread that created the child.
    Agents using PR_SET_PDEATHSIG would otherwise die when the HTTP/worker
    request thread exits, even though the owning CCC process stays alive.
    """
    ready = threading.Event()
    launched = {}

    def own_process():
        try:
            launched["proc"] = subprocess.Popen(
                argv,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=1,
                start_new_session=True,
            )
        except OSError:
            launched["proc"] = None
        finally:
            ready.set()
        proc = launched.get("proc")
        if proc is not None:
            proc.wait()

    threading.Thread(target=own_process, daemon=True, name="acp-process-owner").start()
    ready.wait()
    return launched.get("proc")


def _acp_ensure(harness):
    """Lazily start + initialize the harness's ACP subprocess."""
    cfg = _core._ACP_HARNESSES.get(harness)
    if cfg is None or not _core._acp_harness_enabled(harness):
        return None
    with _core._ACP_LOCK:
        _core._acp_load_state(harness)
        ready = None
        while True:
            conn = _core._ACP_CONNS.get(harness)
            if conn and conn.get("initialized") and conn["transport"].alive():
                ready = conn
                break
            if not (conn or {}).get("initializing"):
                break
            _core._ACP_LOCK.wait(0.5)
        if ready is None:
            conn = {"initializing": True, "next_id": 1, "caps": {}}
            _core._ACP_CONNS[harness] = conn
    if ready is not None:
        # Authenticate outside the lock: devin's devin-browser flow can
        # block on a real browser sign-in, and _acp_request itself takes
        # no lock anyway. A failed/pending auth returns None — session
        # calls against an unauthenticated conn would only fail -32000,
        # while _ACP_ENSURE_ERROR carries the clearer "login pending"
        # reason for callers to surface.
        if _acp_authenticate(harness, ready):
            return ready
        return None

    resolved = _core._acp_resolve_bin(harness)
    proc = None
    if resolved.get("available"):
        proc = _acp_start_process([resolved["bin"], *cfg.get("acp_args", ())])
    if proc is None:
        reason = resolved.get("reason") or f"could not launch the {cfg.get('label', harness)} CLI"
        with _core._ACP_LOCK:
            _core._ACP_ENSURE_ERROR[harness] = reason
            _core._ACP_CONNS.pop(harness, None)
            _core._ACP_LOCK.notify_all()
        return None

    transport = _AcpTransport(proc)
    conn["proc"] = proc
    conn["transport"] = transport
    reader = threading.Thread(
        target=_acp_reader, args=(harness, conn),
        daemon=True, name=f"acp-reader-{harness}",
    )
    conn["reader"] = reader
    reader.start()

    req_id = _core._acp_request_async(harness, "initialize", {
        "protocolVersion": _ACP_PROTOCOL_VERSION,
        "clientInfo": {
            "name": "claude-command-center",
            "title": "Claude Command Center",
            "version": _core.__version__,
        },
        # terminal capability: the agent's shell tools (kimi Bash/Glob/Grep)
        # route through terminal/* requests, which CCC executes as local
        # subprocesses (_acp_handle_terminal_request). No fs capability: the
        # agent reads/writes files locally on the same machine.
        "clientCapabilities": {"terminal": True},
    })
    response = _acp_wait_response(harness, req_id, timeout=10) if req_id is not None else None
    result = (response or {}).get("result")
    if isinstance(result, dict):
        initialized = False
        with _core._ACP_LOCK:
            if _core._ACP_CONNS.get(harness) is conn and transport.alive():
                conn["caps"] = result.get("agentCapabilities") or {}
                conn["agent_info"] = result.get("agentInfo") or {}
                conn["auth_methods"] = result.get("authMethods") or []
                conn["initialized"] = True
                conn["initializing"] = False
                _core._ACP_ENSURE_ERROR.pop(harness, None)
                _core._ACP_LOCK.notify_all()
                initialized = True
        if initialized:
            # Host-driven credential handshake (devin's devin-browser).
            # Runs outside the lock — it can block on a browser sign-in.
            if _acp_authenticate(harness, conn):
                return conn
            return None
    transport.close()
    with _core._ACP_LOCK:
        _core._ACP_ENSURE_ERROR[harness] = (
            f"{cfg.get('label', harness)} ACP handshake timed out or failed "
            f"(process {'alive' if transport.alive() else 'exited'})"
        )
        if _core._ACP_CONNS.get(harness) is conn:
            _core._ACP_CONNS.pop(harness, None)
        _core._ACP_LOCK.notify_all()
    return None


def _grok_spawn_approval_mode(mode):
    """Resolve the configured approval mode for a new CCC session."""
    chosen = (mode or os.environ.get("CCC_GROK_SPAWN_MODE") or "yolo").strip()
    return chosen if chosen in ("auto", "default") else "yolo"


def _grok_unattended_models():
    models = os.environ.get("CCC_GROK_UNATTENDED_MODELS", "").split(",")
    return {model.strip() for model in models if model.strip()}


def _grok_attach_mode(sid, desired_mode):
    """Opt in by exact model for imported sessions with no saved CCC mode."""
    if desired_mode is not None:
        return desired_mode
    allowed = _grok_unattended_models()
    if not allowed:
        return None
    session_dir = _core._grok_session_dir(sid)
    if session_dir is None:
        return None
    summary = _core._grok_json_file(session_dir / "summary.json")
    model = summary.get("current_model_id")
    return "yolo" if isinstance(model, str) and model in allowed else None


def _grok_approval_meta(mode):
    """Send approval flags only for a known unattended mode."""
    if mode == "auto":
        return {"autoMode": True}
    if mode == "yolo":
        return {"yoloMode": True}
    return None


def _acp_session_new(harness, cwd, prompt=None, model=None, mode=None, effort=None):
    """session/new (+ optional config + optional first prompt)."""
    conn = _core._acp_ensure(harness)
    if conn is None:
        resolved = _core._acp_resolve_bin(harness)
        return {"ok": False, "error": resolved.get("reason") or f"ACP {harness} unavailable"}
    new_params = {"cwd": cwd, "mcpServers": []}
    grok_mode = None
    if harness == "grok":
        # CCC-spawned sessions are unattended, same as Kimi's spawn mode.
        grok_mode = _grok_spawn_approval_mode(mode)
        meta = _grok_approval_meta(grok_mode)
        if meta:
            new_params["_meta"] = meta
    resp = _core._acp_request(harness, "session/new", new_params, timeout=25)
    if not resp.get("ok"):
        return resp
    result = resp.get("result") or {}
    sid = str(result.get("sessionId") or "")
    if not sid:
        return {"ok": False, "error": "ACP session/new returned no sessionId"}
    with _core._ACP_LOCK:
        state = _core._acp_session(harness, sid, create=True, cwd=cwd)
        state["loaded_conn"] = id(conn)
        state["config_options"] = result.get("configOptions") or []
        for opt in state["config_options"]:
            if isinstance(opt, dict) and opt.get("id") == "model":
                state["model"] = opt.get("currentValue")
        # Newer ACP session-state shape (GLM): model/mode ride as
        # models.currentModelId / modes.currentModeId instead of the
        # configOptions select list (kimi's vocabulary). Capture generically.
        models_block = result.get("models")
        if not state.get("model") and isinstance(models_block, dict):
            state["model"] = models_block.get("currentModelId")
        modes_block = result.get("modes")
        if isinstance(modes_block, dict):
            state["mode"] = modes_block.get("currentModeId")
        if grok_mode is not None:
            # session/load and session/resume re-send this. Grok has no
            # set_config_option for approval mode, so this is the record.
            state["desired_mode"] = grok_mode
        _acp_save_state_unlocked(harness)
    # Grok applies its approval mode from session/new `_meta`. Its ACP server
    # does not implement session/set_config_option, so retrying mode here both
    # fails noisily and suggests an existing session can be made unattended.
    if mode and harness != "grok":
        _core._acp_set_config(harness, sid, "mode", mode)
    if model:
        _core._acp_set_config(harness, sid, "model", model)
    if effort:
        if harness == "grok":
            # ACP select options take a string value, not a boolean named
            # after the selected level. Grok otherwise rejects the request
            # and silently keeps its default (usually high).
            _core._acp_set_config(harness, sid, "reasoning_effort", effort)
        else:
            # Kimi's ACP "thinking" option: binary on/off on older CLI builds
            # (any non-off value coerces to the model's default effort — a
            # harmless no-op), a real effort picker (low/high/max from the
            # model's support_efforts) on newer ones. Set AFTER the model so the
            # effort validates against the right support_efforts list.
            _core._acp_set_config(harness, sid, "thinking", effort)
    _core._acp_wire_tail_start(harness)
    if prompt:
        sent = _core._acp_prompt(harness, sid, prompt)
        if not sent.get("ok"):
            return sent
    return {
        "ok": True,
        "session_id": sid,
        "via": "acp",
        "harness": harness,
        "config_options": result.get("configOptions") or [],
    }


def _kimi_goal_prompt_text(text):
    """Translate CCC's ``/goal`` affordance into Kimi's native goal tools.

    Kimi ACP handles slash-prefixed prompts before they reach the model, but
    its command catalog does not expose ``/goal``. Kimi does expose durable
    CreateGoal/GetGoal tools to the model, so route only this compatibility
    command around the ACP slash parser. All other text stays byte-for-byte.
    """
    raw = str(text or "")
    match = re.match(r"^\s*/goal(?:\s+(.*))?\s*$", raw, re.IGNORECASE | re.DOTALL)
    if not match:
        return raw
    objective = (match.group(1) or "").strip()
    if not objective:
        return _core._KIMI_GOAL_READ_PREFIX + raw.strip()
    return _KIMI_GOAL_CREATE_PREFIX + raw.strip()


def _acp_prompt(
    harness, sid, text, mode="send", from_queue=False, idempotency_key=None,
    cwd=None,
):
    """Async session/prompt: ACK returns immediately; the turn streams via
    session/update notifications and finishes in _acp_finalize_turn.

    ``cwd`` seeds the session's working directory when the conn owner has
    no state for it yet (a dormant session it must session/load)."""
    if harness in _core._ACP_WORKER_HARNESSES:
        routed = _core._control_plane_engine_call(
            harness, "prompt", {
                "session_id": sid,
                "text": _core._devin_session_state_prompt(text) if harness == "devin" else text,
                "mode": mode,
                "from_queue": bool(from_queue),
                "cwd": cwd or "",
            },
            idempotency_key=idempotency_key,
            # The worker may have to session/load a long-lived session first
            # (~27s+ for Devin); the default 45s call budget timed out before
            # the load could finish and sent the queue down the CLI fallback.
            timeout_ms=(
                int(_acp_load_timeout(harness) * 1000) + 15000
                if harness == "devin" else None
            ),
        )
        if routed is not None:
            return routed
    if cwd:
        with _core._ACP_LOCK:
            _core._acp_session(harness, sid, create=True, cwd=cwd)
    if harness == "grok" and _core._grok_external_writer_active(sid):
        return {"ok": False, "error": "Grok session is active in a terminal — close it before sending.", "code": "grok_external_active"}
    if not text:
        return {"ok": False, "error": "empty prompt"}
    if harness == "freehand":
        if not _core._freehand_enabled():
            return {"ok": False, "error": _core._FREEHAND_OFF_ERROR, "code": "engine_off"}
        blocked = _core._freehand_policy_error(sid)
        if blocked:
            return {"ok": False, "error": blocked, "code": "model_blocked"}
    text = _core._strip_lone_surrogates(str(text))
    if harness == "devin":
        text = _core._strip_ccc_session_state_instruction(text)
    visible_text = text
    if harness == "devin":
        text = _core._devin_session_state_prompt(text)
    if harness == "kimi":
        text = _core._kimi_goal_prompt_text(text)
    if harness in ("kimi", "grok", "freehand") and re.match(r"^\s*/context(\s|$)", text, re.IGNORECASE):
        return {
            "ok": False,
            "error": (
                f"{harness.capitalize()} sessions don't support /context (that's a "
                "Claude Code CLI command) — check the token-usage strip above the "
                "composer for this session's context instead."
            ),
            "code": "unsupported_command",
        }
    # Kimi over kap: real steering, when the daemon has this session.
    #
    # Everything below this block is the ACP path, whose whole steer story is
    # the workaround described there. kap has none of that: the prompt is
    # enqueued server-side with an id and `prompts:steer` promotes it into the
    # turn that is running. Routing is per session and fails open -- flag off,
    # daemon down, or a session the daemon cannot load all fall through to ACP.
    if harness == "kimi":
        from ccc_server import kap as _kap
        try:
            routed_kap = _kap.kap_routes(sid)
        except Exception:
            routed_kap = False
        if routed_kap:
            snap_cwd = ""
            with _core._ACP_LOCK:
                snap = _core._acp_session("kimi", sid, create=True) or {}
                snap_cwd = snap.get("cwd") or ""
            result = _kap.kap_prompt(
                sid, text, visible_text=visible_text, cwd=snap_cwd, mode=mode,
            )
            if result.get("ok") or result.get("code") != "kap_unavailable":
                return result
            # The daemon went away between the routing check and the send.
            # Forget it owns this session and let the ACP path below run.
            _kap.kap_forget(sid)

    # ACP transports (kimi/grok) don't support IN-PLACE mid-turn steering the
    # way Codex/Claude do — a session/prompt sent while a turn is active gets
    # rejected by the agent itself ("Invalid request: another turn is
    # already in progress"), which would surface as a raw STOPPED error if
    # sent straight through. Steer is therefore returned here exactly like a
    # regular send (a plain busy code) — the inject_input caller is the one
    # that turns a steer's busy code into cancel-then-resend (session/cancel,
    # the same primitive the Esc button uses) before ever falling back to
    # the durable queue (CCC-922).
    with _core._ACP_LOCK:
        state = _core._acp_session(harness, sid, create=True)
        if state.get("status") == "active":
            return {"ok": False, "error": "turn already in progress", "code": "busy"}
    if harness == "kimi" and _core._kimi_wire_turn_active(sid):
        return {"ok": False, "error": "turn already in progress", "code": "busy"}
    attach_err = _core._acp_ensure_session_loaded(harness, sid)
    if attach_err is not None:
        return attach_err
    def activate_turn(req_id, entry):
        """Install a turn before its request is visible to the ACP reader.

        A local ACP harness can return the terminal prompt response before
        ``_acp_request_async`` returns.  Registering the turn at the request
        boundary prevents that completion from being folded first and then
        resurrected as a permanent active/Thinking turn.
        """
        state = _core._acp_session(harness, sid, create=True)
        state["turn_seq"] += 1
        wire_offset = None
        if harness == "kimi":
            try:
                wire_offset = _core._acp_wire_path("kimi", sid).stat().st_size
            except (AttributeError, OSError):
                pass
        state["active_turn"] = {
            "req_id": req_id,
            "msg_id": f"acp-{harness}-{state['turn_seq']}",
            "text": "", "thought": "", "tools": {},
            # The original user text is the canonical retry payload. Kimi may
            # receive a translated compatibility prompt (for `/goal`), but a
            # remote-busy race must requeue the visible command so the next
            # send translates exactly once and transcript text stays honest.
            "prompt": visible_text,
            "from_queue": bool(from_queue),
            "started_at": time.time(),
            "wire_offset": wire_offset,
        }
        state["status"] = "active"
        state["deltas"].clear()
        entry["is_active"] = True
        _core._acp_emit_event_unlocked(harness, sid, {
            "type": "user_text", "text": visible_text,
        }, save=True)

    def roll_back_unsent_turn(req_id, _entry):
        state = _core._acp_session(harness, sid)
        turn = (state or {}).get("active_turn") or {}
        if turn.get("req_id") == req_id:
            state["active_turn"] = None
            state["status"] = "idle"

    req_id = _core._acp_request_async(harness, "session/prompt", {
        "sessionId": sid,
        "prompt": [{"type": "text", "text": text}],
    }, sid=sid, on_registered=activate_turn, on_send_failed=roll_back_unsent_turn)
    if req_id is None:
        return {"ok": False, "error": f"ACP {harness} send failed"}
    return {
        "ok": True, "via": "acp-prompt", "harness": harness,
        "session_id": sid, "turn": state.get("turn_seq"), "req_id": req_id,
    }


def _acp_ask_and_wait(harness, sid, text, timeout_ms=30000):
    """Synchronous inject+wait for an ACP harness session (the /api/ask
    contract): drive session/prompt, block for the turn-end response, and
    return the assistant text the turn produced."""
    if harness in _core._ACP_WORKER_HARNESSES:
        routed = _core._control_plane_engine_call(
            harness, "ask", {
                "session_id": sid,
                "text": text,
                "timeout_ms": timeout_ms,
            },
        )
        if routed is not None:
            return routed
    source = f"{harness}-acp"
    started = time.monotonic()
    res = _core._acp_prompt(harness, sid, text)
    if not res.get("ok"):
        res.setdefault("source", source)
        return res
    req_id = res.get("req_id")
    if req_id is None:
        return {"ok": False, "error": f"ACP {harness} send failed", "source": source}
    timeout_s = max(0.5, timeout_ms / 1000.0)
    with _core._ACP_LOCK:
        entry = (_core._ACP_PENDING.get(harness) or {}).get(req_id)
    if entry is None:
        return {"ok": False, "error": "prompt request not registered", "source": source}
    entry["event"].wait(timeout_s)
    with _core._ACP_LOCK:
        entry = (_core._ACP_PENDING.get(harness) or {}).pop(req_id, None) or entry
    response = entry.get("response")
    duration_ms = int((time.monotonic() - started) * 1000)
    if response is None:
        # Timed out mid-turn — the still-running turn's partial text is the
        # best reply we have (mirrors ask_engine_session_and_wait's timeout).
        with _core._ACP_LOCK:
            state = _core._acp_session(harness, sid)
            partial = str(((state or {}).get("active_turn") or {}).get("text") or "")
        return {
            "ok": False, "error": "timeout", "partial": partial.strip(),
            "duration_ms": duration_ms, "source": source,
        }
    final_text = str(entry.get("final_text") or "").strip()
    if response.get("error"):
        err = response["error"]
        message = err.get("message") if isinstance(err, dict) else str(err)
        return {
            "ok": False, "error": message or "ACP turn failed",
            "partial": final_text, "duration_ms": duration_ms, "source": source,
        }
    return {
        "ok": True, "text": final_text, "duration_ms": duration_ms,
        "num_turns": 1, "cost_usd": None, "source": source,
    }


def _acp_cancel(harness, sid):
    if harness in _core._ACP_WORKER_HARNESSES:
        routed = _core._control_plane_engine_call(
            harness, "cancel", {"session_id": sid},
        )
        if routed is not None:
            return routed
    # session/cancel targets a sessionId inside the live ACP connection —
    # if this sid was never loaded onto the current connection (fresh
    # reconnect after a restart, or a session driven outside CCC), the CLI
    # has no such session and silently drops the notification while we'd
    # still report ok:true. Attach first so Esc actually reaches a turn the
    # process knows about (same pattern as _acp_set_config).
    attach_err = _core._acp_ensure_session_loaded(harness, sid)
    if attach_err is not None:
        return attach_err
    # ACP session/cancel is a notification (no id, no response).
    sent = _core._acp_send(harness, {
        "jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": sid},
    })
    return {"ok": sent, "via": "acp-cancel"}


def _acp_load_timeout(harness):
    """session/load replays the whole history: a long-lived Devin session
    takes ~27s on an idle box and longer under load, so 30s made the ACP
    drain fail and fall back to one-shot CLI runs that re-sent the message."""
    if harness == "devin":
        try:
            return max(30.0, float(os.environ.get("CCC_DEVIN_ACP_LOAD_TIMEOUT_S", "120")))
        except ValueError:
            return 120.0
    return 30


def _acp_load(harness, sid, cwd):
    """Attach to an existing harness session in the current ACP connection.

    Uses session/load (history replays as session/update chunks, folded by
    the replay branch and flushed here) when CCC has no transcript yet;
    session/resume (no replay) when the CCC transcript already holds the
    history — e.g. re-attaching after a CCC restart.
    """
    conn = _core._acp_ensure(harness)
    if harness == "grok" and _core._grok_external_writer_active(sid):
        return {"ok": False, "error": "Grok session is active in a terminal — close it before sending.", "code": "grok_external_active"}
    if conn is None:
        return {"ok": False, "error": _core._acp_conn_error(harness)}
    has_history = False
    try:
        has_history = _core._acp_transcript_path(harness, sid).stat().st_size > 0
    except OSError:
        pass
    cfg = _core._ACP_HARNESSES.get(harness) or {}
    # no_resume harnesses (devin) have no session/resume — attach via
    # session/load with the history replay dropped so the existing CCC
    # transcript is not duplicated.
    drop_replay = bool(has_history and cfg.get("no_resume"))
    method = "session/resume" if (has_history and not drop_replay) else "session/load"
    with _core._ACP_LOCK:
        state = _core._acp_session(harness, sid, create=True, cwd=cwd)
        if method == "session/load" and state.get("replay") is None:
            state["replay"] = {"kind": None, "text": "", "drop": drop_replay}
        desired_mode = state.get("desired_mode")
    attach_params = {"sessionId": sid, "cwd": cwd, "mcpServers": []}
    if harness == "grok":
        meta = _grok_approval_meta(_grok_attach_mode(sid, desired_mode))
        if meta:
            attach_params["_meta"] = meta
    resp = _core._acp_request(harness, method, attach_params, timeout=_acp_load_timeout(harness), sid=sid)
    # A harness that doesn't implement session/resume at all (-32601) —
    # the generic version of cfg["no_resume"] for harnesses we haven't
    # annotated — falls back to session/load with the replay dropped.
    if not resp.get("ok") and method == "session/resume" and resp.get("code") == -32601:
        method = "session/load"
        with _core._ACP_LOCK:
            state = _core._acp_session(harness, sid, create=True, cwd=cwd)
            if state.get("replay") is None:
                state["replay"] = {"kind": None, "text": "", "drop": True}
        resp = _core._acp_request(
            harness, method, attach_params,
            timeout=_acp_load_timeout(harness), sid=sid,
        )
    # A dormant harness session can be mid-write from another live consumer
    # of its own on-disk store (e.g. a native TUI the user has open outside
    # CCC) right as we attach — the harness's own resume handler can trip
    # over that half-written state and return a transient, cryptic error
    # (observed: a Grok internal TypeError string). One quiet retry after a
    # short beat covers the common case instead of surfacing a raw crash
    # message the user has to notice and manually resend around (CCC-853).
    # Devin's -32015 session_locked is exempt: the session is open in
    # another ACP host (e.g. Devin Desktop) and a 750ms-later retry can
    # never succeed — the caller's queue fallback owns that case.
    if not resp.get("ok") and not resp.get("auth_required") and resp.get("code") not in (-32015, -32601):
        time.sleep(0.75)
        resp = _core._acp_request(
            harness, method, attach_params,
            timeout=_acp_load_timeout(harness), sid=sid,
        )
    with _core._ACP_LOCK:
        state = _core._acp_session(harness, sid, create=True, cwd=cwd)
        desired_mode = state.get("desired_mode")
        loaded_mode = None
        replay = state.get("replay")
        if replay:
            _core._acp_replay_flush_unlocked(harness, sid, state, replay)
        state["replay"] = None
        if resp.get("ok"):
            state["attached"] = True
            state["loaded_conn"] = id(conn)
            if cwd:
                state["cwd"] = cwd
            # load AND resume both return configOptions (kimi server.ts:363-408)
            # — refresh the snapshot so attach-on-view picks up the session's
            # real model/mode instead of keeping a stale spawn-time value.
            result = resp.get("result") or {}
            options = result.get("configOptions")
            if isinstance(options, list) and options:
                state["config_options"] = options
                for opt in options:
                    if isinstance(opt, dict) and opt.get("id") == "model":
                        state["model"] = opt.get("currentValue")
                    if isinstance(opt, dict) and opt.get("id") == "mode":
                        loaded_mode = opt.get("currentValue")
        _acp_save_state_unlocked(harness)
    if resp.get("ok"):
        _core._acp_wire_tail_start(harness)
        if harness != "grok" and desired_mode and desired_mode != loaded_mode:
            # session/load drops back to the harness default mode — re-assert
            # the mode CCC last configured so a harness restart doesn't
            # silently downgrade e.g. a bypass session to prompting, which
            # parks every non-allowlisted exec on an unanswered
            # session/request_permission (renders as "hangs forever").
            try:
                _acp_set_config(harness, sid, "mode", desired_mode)
            except Exception:
                pass
    if not resp.get("ok"):
        return resp
    return {"ok": True, "session_id": sid, "harness": harness, "via": f"acp-{method.split('/')[-1]}"}


def _acp_new_session(harness, cwd):
    """Create a brand-new harness session via ACP session/new.

    This is the same call Devin Desktop uses to start a session — the
    sessionId comes back in-band (no on-disk poll needed) and the session
    is already attached to this connection, so session/prompt, cancel, and
    set_config_option all work immediately. The returned session is marked
    loaded on the current conn so _acp_ensure_session_loaded is a no-op.
    """
    conn = _core._acp_ensure(harness)
    if conn is None:
        return {"ok": False, "error": _core._acp_conn_error(harness)}
    resp = _core._acp_request(harness, "session/new", {
        "cwd": cwd, "mcpServers": [],
    }, timeout=30)
    if not resp.get("ok"):
        return resp
    result = resp.get("result") or {}
    sid = str(result.get("sessionId") or "").strip()
    if not sid:
        return {"ok": False, "error": "session/new returned no sessionId"}
    with _core._ACP_LOCK:
        state = _core._acp_session(harness, sid, create=True, cwd=cwd)
        state["attached"] = True
        state["loaded_conn"] = id(conn)
        if cwd:
            state["cwd"] = cwd
        options = result.get("configOptions")
        if isinstance(options, list) and options:
            state["config_options"] = options
            for opt in options:
                if isinstance(opt, dict) and opt.get("id") == "model":
                    state["model"] = opt.get("currentValue")
        _acp_save_state_unlocked(harness)
    _core._acp_wire_tail_start(harness)
    return {
        "ok": True, "session_id": sid, "harness": harness,
        "via": "acp-session-new", "modes": result.get("modes"),
        "config_options": result.get("configOptions"),
    }


_ACP_ATTACH_VIEW_MIN_INTERVAL_S = 60.0


def _acp_maybe_attach_on_view(harness, sid):
    """Attach a viewed-but-empty session so its history backfills.

    A TUI-launched session has no CCC transcript, so opening it in CCC used
    to show an empty pane. On view (and throttled per sid), attach via
    session/load — the replay folds into the CCC transcript and the pane
    fills. Returns the _acp_load result, or None when no attach was needed.
    """
    if not _core._acp_harness_enabled(harness):
        return None
    if harness in _core._ACP_WORKER_HARNESSES:
        routed = _core._control_plane_engine_call(
            harness, "attach", {"session_id": sid}, mutate=False,
        )
        if routed is not None:
            return routed
    with _core._ACP_LOCK:
        state = _core._acp_session(harness, sid)
        conn = _core._ACP_CONNS.get(harness)
        loaded = bool(state and conn and state.get("loaded_conn") == id(conn))
        attempted = (state or {}).get("attach_attempted_at") or 0
    cwd = (state or {}).get("cwd") or ""
    if not cwd and harness == "kimi":
        cwd = (_core._kimi_session_index().get(sid) or {}).get("work_dir") or ""
    if not cwd and harness == "grok":
        session_dir = _core._grok_session_dir(sid)
        if session_dir is not None:
            cwd = _core._grok_decode_bucket_cwd(session_dir.parent) or ""
    # Viewed sessions are watched for TUI-originated turns (KIMI-FIXES-3) —
    # independent of whether an attach/backfill is needed this process.
    with _core._ACP_LOCK:
        st = _core._acp_session(harness, sid, create=True, cwd=cwd)
        st["wire_watch"] = True
    _core._acp_wire_tail_start(harness)
    if loaded:
        return None
    if time.time() - attempted < _ACP_ATTACH_VIEW_MIN_INTERVAL_S:
        return None
    try:
        if _core._acp_transcript_path(harness, sid).stat().st_size > 0:
            return None
    except OSError:
        pass
    if not cwd:
        return None
    with _core._ACP_LOCK:
        state = _core._acp_session(harness, sid, create=True, cwd=cwd)
        state["attach_attempted_at"] = time.time()
    return _acp_load(harness, sid, cwd)


def _acp_set_config(harness, sid, config_id, value):
    if harness == "grok" and config_id == "mode":
        return {
            "ok": False,
            "code": "grok_approval_mode_fixed_at_creation",
            "error": (
                "Grok approval mode is fixed when the session is created; "
                "spawn a new session with yolo mode enabled."
            ),
        }
    if harness in _core._ACP_WORKER_HARNESSES:
        routed = _core._control_plane_engine_call(
            harness, "config", {
                "session_id": sid,
                "config_id": config_id,
                "value": value,
            },
        )
        if routed is not None:
            return routed
    attach_err = _core._acp_ensure_session_loaded(harness, sid)
    if attach_err is not None:
        return attach_err
    resp = _core._acp_request(harness, "session/set_config_option", {
        "sessionId": sid, "configId": config_id, "value": value,
    }, timeout=10, sid=sid)
    if resp.get("ok"):
        # Keep the local snapshot honest — session rows read state["model"]
        # for the cost-tier icon, and it otherwise stays at the session/new
        # default forever.
        result = resp.get("result") or {}
        with _core._ACP_LOCK:
            state = _core._acp_session(harness, sid, create=True)
            options = result.get("configOptions")
            if isinstance(options, list):
                state["config_options"] = options
                for opt in options:
                    if isinstance(opt, dict) and opt.get("id") == "model":
                        state["model"] = opt.get("currentValue")
            elif config_id == "model":
                state["model"] = value
            for opt in state.get("config_options") or []:
                if isinstance(opt, dict) and opt.get("id") == config_id:
                    opt["currentValue"] = value
            if config_id == "mode":
                # Persist the operator's chosen mode — session/load resets to
                # the harness default, so _acp_load re-asserts this on attach.
                state["desired_mode"] = value
            _acp_save_state_unlocked(harness)
    return resp


def _acp_ensure_session_loaded(harness, sid):
    """Ensure the ACP conn is up and `sid` is attached to it (auto-attach
    from the harness's on-disk store when needed). Returns an error dict on
    failure, None when the session is loaded."""
    conn = _core._acp_ensure(harness)
    if harness == "grok" and _core._grok_external_writer_active(sid):
        return {"ok": False, "error": "Grok session is active in a terminal — close it before sending.", "code": "grok_external_active"}
    if conn is None:
        return {"ok": False, "error": _core._acp_conn_error(harness)}
    with _core._ACP_LOCK:
        state = _core._acp_session(harness, sid, create=True)
        loaded = state.get("loaded_conn") == id(conn)
        cwd = state.get("cwd") or ""
    if loaded:
        return None
    if not cwd and harness == "freehand" and _core._is_freehand_sid(sid):
        cwd = _core._freehand_read_json(
            _core._freehand_home() / "sessions" / sid / "session.json"
        ).get("cwd") or ""
    if not cwd and harness == "kimi":
        cwd = (_core._kimi_session_index().get(sid) or {}).get("work_dir") or ""
    if not cwd and harness == "grok":
        session_dir = _core._grok_session_dir(sid)
        if session_dir is not None:
            cwd = _core._grok_decode_bucket_cwd(session_dir.parent) or ""
    if not cwd:
        return {"ok": False, "error": "session cwd unknown — cannot attach", "code": "no_cwd"}
    attached = _acp_load(harness, sid, cwd)
    # One `freehand acp` process holds at most 64 sessions. Restart it while
    # nothing is mid-turn and attach again.
    if harness == "freehand" and attached.get("code") == -32001:
        if _core._acp_close_idle_conn(harness).get("closed"):
            attached = _acp_load(harness, sid, cwd)
    if not attached.get("ok"):
        return attached
    return None


def _acp_resolve_approval(harness, sid, request_id, option_id=None):
    """Answer a pending session/request_permission. option_id None = cancel."""
    if harness in _core._ACP_WORKER_HARNESSES:
        routed = _core._control_plane_engine_call(
            harness, "approval", {
                "session_id": sid,
                "request_id": request_id,
                "option_id": option_id,
            },
        )
        if routed is not None:
            return routed
    with _core._ACP_LOCK:
        state = _core._acp_session(harness, sid)
        pending = (state or {}).get("pending_permissions") or {}
        entry = pending.pop(str(request_id), None)
    if entry is None:
        return {"ok": False, "error": "no pending permission request"}
    timer = entry.get("permission_timer")
    if timer is not None:
        timer.cancel()
    if option_id:
        outcome = {"outcome": "selected", "optionId": option_id}
    else:
        outcome = {"outcome": "cancelled"}
    sent = _core._acp_respond(harness, entry.get("req_id", request_id), result={"outcome": outcome})
    with _core._ACP_LOCK:
        _acp_save_state_unlocked(harness)
        _core._ACP_LOCK.notify_all()
    return {"ok": sent, "via": "acp-approval"}


def _acp_session_snapshot(harness, sid):
    if harness in _core._ACP_WORKER_HARNESSES:
        routed = _core._control_plane_engine_call(
            harness, "snapshot", {"session_id": sid}, mutate=False,
        )
        if routed is not None:
            return routed.get("snapshot")
    with _core._ACP_LOCK:
        state = _core._acp_session(harness, sid)
        if state is None:
            return None
        pending_permissions = state.get("pending_permissions") or {}
        pending_permission = None
        if pending_permissions:
            request_id, raw_permission = next(iter(pending_permissions.items()))
            if isinstance(raw_permission, dict):
                raw_tool_call = raw_permission.get("tool_call")
                raw_options = raw_permission.get("options")
                pending_permission = {
                    "request_id": str(request_id),
                    "harness": harness,
                    "tool_call": (
                        dict(raw_tool_call)
                        if isinstance(raw_tool_call, dict)
                        else {}
                    ),
                    "options": [
                        dict(option) if isinstance(option, dict) else option
                        for option in (
                            raw_options if isinstance(raw_options, list) else []
                        )
                    ],
                }
        conn = _core._ACP_CONNS.get(harness)
        transport = (conn or {}).get("transport")
        loaded = bool(
            conn is not None and transport is not None and transport.alive()
            and state.get("loaded_conn") == id(conn)
        )
        return {
            "sid": sid,
            "harness": harness,
            "loaded": loaded,
            "cwd": state.get("cwd") or "",
            "status": state.get("status") or "idle",
            "model": state.get("model"),
            "turn_seq": state.get("turn_seq") or 0,
            "pending_permissions": len(pending_permissions),
            "pending_permission": pending_permission,
            "config_options": state.get("config_options") or [],
            "updated_at": state.get("updated_at") or 0,
        }


def _acp_conn_pid(harness):
    """Pid of the harness's shared ACP server, wherever its conn lives."""
    if harness in _core._ACP_WORKER_HARNESSES:
        routed = _core._control_plane_engine_call(
            harness, "conn_pid", {}, mutate=False,
        )
        if routed is not None:
            return routed.get("pid")
    with _core._ACP_LOCK:
        conn = _core._ACP_CONNS.get(harness) or {}
        proc = conn.get("proc")
    return getattr(proc, "pid", None) if proc is not None else None


def _acp_close_idle_conn(harness):
    """Close the harness's shared ACP conn unless a session is mid-turn.

    The conn is shared by every session of the harness, so closing it while
    one is mid-turn would kill that turn. Returns {"ok", "busy", "closed"}.
    """
    if harness in _core._ACP_WORKER_HARNESSES:
        routed = _core._control_plane_engine_call(
            harness, "close_idle_conn", {},
        )
        if routed is not None:
            return routed
    with _core._ACP_LOCK:
        busy = [
            sid for sid, st in (_core._ACP_SESSION_STATE.get(harness) or {}).items()
            if isinstance(st, dict) and st.get("status") == "active"
        ]
        conn = _core._ACP_CONNS.get(harness)
        transport = (conn or {}).get("transport") if conn else None
    if busy:
        return {"ok": True, "busy": len(busy), "closed": False}
    if transport is None:
        return {"ok": True, "busy": 0, "closed": False}
    transport.close()
    return {"ok": True, "busy": 0, "closed": True}


def _acp_is_session(harness, sid):
    """Does this sid belong to the harness? Cheap, no subprocess spawn.

    True for CCC-attached sessions, sessions with a CCC transcript, and
    (kimi) sessions present in the harness's own on-disk index so TUI
    sessions route through the ACP attach flow too.
    """
    if not sid:
        return False
    with _core._ACP_LOCK:
        _core._acp_load_state(harness)
        if sid in (_core._ACP_SESSION_STATE.get(harness) or {}):
            return True
    if _core._acp_transcript_path(harness, sid).is_file():
        return True
    if harness == "kimi" and sid in _core._kimi_session_index():
        return True
    if harness == "grok" and _core._is_grok_session(sid):
        return True
    return False


def _is_kimi_session(session_id):
    return _acp_is_session("kimi", str(session_id or ""))


def _session_acp_harness(session_id):
    """ACP harness name for a session, or None if it is not ACP-backed."""
    sid = str(session_id or "").strip()
    if not sid:
        return None
    if _core._is_kimi_session(sid):
        return "kimi"
    if _acp_is_session("grok", sid):
        return "grok"
    if _core._is_freehand_sid(sid) and _acp_is_session("freehand", sid):
        return "freehand"
    return None


def _resolve_kimi_bin():
    return _core._acp_resolve_bin("kimi")


def _resolve_grok_bin():
    return _core._acp_resolve_bin("grok")
