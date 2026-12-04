"""Commit-compaction trial: compact a worker before its next message.

Off by default (preview flag). When on, a WatchTower worker whose last turn
ran git commit/push with >=100k context gets its next message queued, the
session compacted in the background, and the message delivered afterwards
with a one-line note. Anything unexpected delivers the message unchanged.
"""
import json
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server  # noqa: E402
from ccc_server import commit_compact as cc  # noqa: E402

SID = "11111111-2222-3333-4444-555555555555"


def _claude_turn(ctx, command="git commit -m x && git push", compacted=False):
    recs = [
        {"type": "user", "message": {"role": "user", "content": "do the ticket"}},
        {"type": "assistant", "message": {"usage": {"input_tokens": 5, "cache_read_input_tokens": ctx - 5,
                                                    "cache_creation_input_tokens": 0},
                                          "content": [{"type": "tool_use", "name": "Bash",
                                                       "input": {"command": command}}]}},
    ]
    if compacted:
        recs.append({"type": "system", "subtype": "compact_boundary"})
    return recs


def _codex_turn(ctx, cmd='exec_command({cmd:"git push origin main"})'):
    return [
        {"type": "event_msg", "payload": {"type": "task_started"}},
        {"type": "response_item", "payload": {"type": "custom_tool_call", "input": cmd}},
        {"type": "event_msg", "payload": {"type": "token_count",
                                          "info": {"last_token_usage": {"input_tokens": ctx}}}},
        {"type": "event_msg", "payload": {"type": "task_complete"}},
    ]


def _write(tmp_path, recs):
    p = tmp_path / "t.jsonl"
    p.write_text("\n".join(json.dumps(r) for r in recs) + "\n")
    return p


def _setup(monkeypatch, tmp_path, recs, *, engine="claude", flag=True, worker=True):
    path = _write(tmp_path, recs)
    monkeypatch.setattr(server, "_feature_flag", lambda name: flag and name == cc.FLAG)
    monkeypatch.setattr(server, "_detect_session_engine", lambda sid: engine)
    monkeypatch.setattr(server, "_extract_first_message", lambda sid: "")
    monkeypatch.setattr(server, "_is_wt_worker_session", lambda sid, first="": worker)
    monkeypatch.setattr(server, "_find_session_jsonl", lambda sid: path)
    monkeypatch.setattr(server, "_codex_thread_row", lambda sid: {"rollout_path": str(path)})
    monkeypatch.setattr(server, "_log_activity", lambda *a, **k: None)
    cc._holding.clear()
    cc._done.clear()


def test_claude_facts_last_turn_only():
    old = _claude_turn(200_000)
    new = [{"type": "user", "message": {"content": "next"}},
           {"type": "assistant", "message": {"usage": {"input_tokens": 120_000}, "content": []}}]
    assert cc.last_turn_facts_claude(old) == (200_000, True, False)
    assert cc.last_turn_facts_claude(old + new) == (120_000, False, False)


def test_tool_results_do_not_start_a_turn():
    recs = _claude_turn(150_000) + [
        {"type": "user", "message": {"content": [{"type": "tool_result", "content": "ok"}]}},
        {"type": "assistant", "message": {"usage": {"input_tokens": 151_000}, "content": []}},
    ]
    assert cc.last_turn_facts_claude(recs) == (151_000, True, False)


def test_codex_facts():
    assert cc.last_turn_facts_codex(_codex_turn(180_000)) == (180_000, True, False)
    assert cc.last_turn_facts_codex(_codex_turn(180_000, cmd="ls")) == (180_000, False, False)


def test_decide_gates(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, _claude_turn(150_000), flag=False)
    assert cc.decide(SID)["reason"] == "flag_off"
    _setup(monkeypatch, tmp_path, _claude_turn(150_000), worker=False)
    assert cc.decide(SID)["reason"] == "not_worker"
    _setup(monkeypatch, tmp_path, _claude_turn(90_000))
    assert cc.decide(SID)["reason"] == "small"
    _setup(monkeypatch, tmp_path, _claude_turn(150_000, command="git status"))
    assert cc.decide(SID)["reason"] == "no_commit"
    _setup(monkeypatch, tmp_path, _claude_turn(150_000, compacted=True))
    assert cc.decide(SID)["reason"] == "already_compacted"
    _setup(monkeypatch, tmp_path, _claude_turn(150_000))
    assert cc.decide(SID)["compact"] is True
    _setup(monkeypatch, tmp_path, _codex_turn(150_000), engine="codex")
    assert cc.decide(SID)["compact"] is True


def test_maybe_start_queues_holds_then_notes_once(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, _claude_turn(150_000))
    queued, release = [], threading.Event()
    monkeypatch.setattr(server, "_queue_terminal_input",
                        lambda sid, text, status=None: queued.append(text) or {"ok": True, "queued": True})

    def fake_compact(sid):
        assert cc.holding(sid)  # queued message must wait during compaction
        release.wait(5)
        return {"ok": True}

    monkeypatch.setattr(server, "compact_session_context", fake_compact)
    out = cc.maybe_start(SID, "next ticket")
    assert out["commit_compact"] is True and queued == ["next ticket"]
    assert cc.holding(SID)
    release.set()
    for t in threading.enumerate():
        if t.name.startswith("commit-compact-"):
            t.join(5)
    assert not cc.holding(SID)
    noted = cc.prefix_if_compacted(SID, "next ticket")
    assert noted.startswith("[CCC compacted this session") and noted.endswith("next ticket")
    assert f"ccc brief {SID}" in noted
    assert cc.prefix_if_compacted(SID, "again") == "again"


def test_failed_compaction_delivers_without_note(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, _claude_turn(150_000))
    monkeypatch.setattr(server, "_queue_terminal_input", lambda sid, text, status=None: {"ok": True})
    monkeypatch.setattr(server, "compact_session_context", lambda sid: {"ok": False, "code": "x"})
    assert cc.maybe_start(SID, "msg")
    for t in threading.enumerate():
        if t.name.startswith("commit-compact-"):
            t.join(5)
    assert not cc.holding(SID)
    assert cc.prefix_if_compacted(SID, "msg") == "msg"


def test_flag_off_or_queue_failure_delivers_normally(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, _claude_turn(150_000), flag=False)
    assert cc.maybe_start(SID, "msg") is None
    _setup(monkeypatch, tmp_path, _claude_turn(150_000))
    monkeypatch.setattr(server, "_queue_terminal_input", lambda sid, text, status=None: {"ok": False})
    assert cc.maybe_start(SID, "msg") is None
    assert not cc.holding(SID)


def test_hold_expires(monkeypatch):
    cc._holding.clear()
    cc._holding[SID] = cc.time.monotonic() - cc._HOLD_MAX_S - 1
    assert not cc.holding(SID)
    assert cc._HOLD_MAX_S < 600  # must release before the queue's hold TTL drops the message


def test_flag_registered_off_by_default():
    from ccc_server import log_parse
    assert log_parse._PREVIEW_FLAGS[cc.FLAG]["default"] is False


class _Probe:
    def __init__(self, busy=False, live=False, spawn=None):
        self.busy, self.live, self._spawn = busy, live, spawn

    def spawn(self):
        return self._spawn


def _offer_setup(monkeypatch, tmp_path, probe, engine="claude"):
    _setup(monkeypatch, tmp_path, _claude_turn(150_000), engine=engine)
    from ccc_server import liveness
    monkeypatch.setattr(liveness, "ensure", lambda p, sid: probe)
    monkeypatch.setattr(server, "_queue_terminal_input",
                        lambda sid, text, status=None: {"ok": True, "queued": True})
    monkeypatch.setattr(server, "compact_session_context", lambda sid: {"ok": True})


def _join():
    for t in threading.enumerate():
        if t.name.startswith("commit-compact-"):
            t.join(5)


def test_offer_takes_dormant_claude_worker(monkeypatch, tmp_path):
    _offer_setup(monkeypatch, tmp_path, _Probe(live=False))
    out = cc.offer(SID, "next")
    _join()
    assert out["taken"] is True and out["commit_compact"] is True


def test_offer_takes_idle_ccc_owned_spawn(monkeypatch, tmp_path):
    _offer_setup(monkeypatch, tmp_path, _Probe(live=True, spawn={"pid": 1}))
    assert cc.offer(SID, "next")["taken"] is True
    _join()


def test_offer_declines_unsafe_targets(monkeypatch, tmp_path):
    _offer_setup(monkeypatch, tmp_path, _Probe(live=True, spawn=None))
    assert cc.offer(SID, "next")["reason"] == "live_not_ccc_owned"
    _offer_setup(monkeypatch, tmp_path, _Probe(busy=True))
    assert cc.offer(SID, "next")["reason"] == "busy"
    _offer_setup(monkeypatch, tmp_path, _Probe(), engine="codex")
    assert cc.offer(SID, "next")["reason"] == "engine"
    _offer_setup(monkeypatch, tmp_path, _Probe())
    assert cc.offer(SID, "")["taken"] is False
    assert not cc.holding(SID)


def test_offer_flag_off(monkeypatch, tmp_path):
    _offer_setup(monkeypatch, tmp_path, _Probe())
    monkeypatch.setattr(server, "_feature_flag", lambda name: False)
    assert cc.offer(SID, "next") == {"ok": True, "taken": False, "reason": "flag_off"}


def test_router_hook_covers_idle_wt_codex_steer():
    import inspect
    from ccc_server import watchtower_msg
    src = inspect.getsource(watchtower_msg._inject_text_into_session_router)
    assert 'mode == "steer" and is_codex and wt_origin and not probe.busy' in src
