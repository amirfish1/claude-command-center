"""Per-session task checklist (CCC-924): store, prompt-hook line, CLI shape."""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest

from ccc_server import session_tasks as st

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / "hooks" / "user-prompt-submit.py"


@pytest.fixture
def tasks_dir(tmp_path):
    d = tmp_path / "session-tasks"
    with mock.patch.object(st, "TASKS_DIR", d):
        st._CACHE.clear()
        yield d
    st._CACHE.clear()


def test_empty_session_has_no_list(tasks_dir):
    view = st.get("s1")
    assert view["total"] == 0 and view["tasks"] == [] and view["next"] is None
    assert not tasks_dir.exists()


def test_add_done_undo_remove_clear_round_trip(tasks_dir):
    view = st.apply("s1", "add", texts=["Fix the vault search", "  Add   search\nbox ", ""])
    assert [t["id"] for t in view["tasks"]] == [1, 2]
    assert view["tasks"][1]["text"] == "Add search box"
    assert (view["done"], view["total"], view["next"]) == (0, 2, "Fix the vault search")

    view = st.apply("s1", "done", ids=["1"])
    assert (view["done"], view["next"]) == (1, "Add search box")
    assert st.get("s1")["tasks"][0]["done"] is True  # persisted, re-read from disk

    view = st.apply("s1", "undo", ids=[1])
    assert view["done"] == 0 and "done_at" not in view["tasks"][0]

    view = st.apply("s1", "add", texts=["third"])
    assert view["tasks"][-1]["id"] == 3
    view = st.apply("s1", "remove", ids=[2])
    assert [t["id"] for t in view["tasks"]] == [1, 3]

    view = st.apply("s1", "done", ids=[1, 3])
    assert view["next"] is None and view["done"] == 2

    view = st.apply("s1", "clear")
    assert view["total"] == 0
    assert not (tasks_dir / "s1.json").exists()


def test_bad_input_is_refused(tasks_dir):
    st.apply("s1", "add", texts=["one"])
    for action, kwargs in (("add", {"texts": ["  "]}), ("done", {"ids": [9]}),
                           ("done", {"ids": ["x"]}), ("done", {"ids": []}), ("rename", {})):
        with pytest.raises(ValueError):
            st.apply("s1", action, **kwargs)
    for sid in ("../etc", "a/b", "", ".."):
        with pytest.raises(ValueError):
            st.get(sid)
    with pytest.raises(ValueError):
        st.apply("s1", "add", texts=["t"] * st.MAX_TASKS)


def test_sessions_are_independent(tasks_dir):
    st.apply("a", "add", texts=["for a"])
    assert st.get("b")["total"] == 0
    assert st.get("a")["total"] == 1


def _run_hook(home, sid):
    out = subprocess.run([sys.executable, str(HOOK)], input=json.dumps({"session_id": sid, "prompt": "x"}),
                         capture_output=True, text=True, env=dict(os.environ, HOME=str(home)), timeout=10)
    assert out.returncode == 0
    return json.loads(out.stdout)["hookSpecificOutput"]["additionalContext"]


def test_hook_tells_agents_about_the_list_and_counts_open_tasks(tmp_path):
    ctx = _run_hook(tmp_path, "s1")
    assert "ccc tasks add" in ctx and "3 or more separate asks" in ctx
    assert "open task" not in ctx
    d = tmp_path / ".claude" / "command-center" / "session-tasks"
    d.mkdir(parents=True)
    (d / "s1.json").write_text(json.dumps({"tasks": [
        {"id": 1, "text": "a", "done": True}, {"id": 2, "text": "b", "done": False}]}))
    assert "1 open task(s)" in _run_hook(tmp_path, "s1")
    assert "open task" not in _run_hook(tmp_path, "../s1")


def _load_cli():
    loader = importlib.machinery.SourceFileLoader("ccc_cli_tasks", str(ROOT / "ccc"))
    spec = importlib.util.spec_from_loader("ccc_cli_tasks", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def test_cli_posts_own_session_or_caller_pids():
    cli = _load_cli()
    sent = []

    def fake_post(base, path, payload, timeout=60):
        sent.append((path, payload))
        return 200, {"ok": True, "tasks": [], "total": 0, "done": 0}

    with mock.patch.object(cli, "_resolve_server", return_value="http://x"), \
            mock.patch.object(cli, "_post_json", side_effect=fake_post):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "sid-1", "CCC_SESSION_ID": ""}):
            assert cli.main(["tasks", "add", "one", "two"]) == 0
        env = {k: v for k, v in os.environ.items()
               if k not in ("CCC_SESSION_ID", "CLAUDE_CODE_SESSION_ID", "CLAUDE_SESSION_ID", "CODEX_THREAD_ID")}
        with mock.patch.dict(os.environ, env, clear=True):
            assert cli.main(["tasks", "done", "2"]) == 0
    assert sent[0] == ("/api/session/tasks", {"action": "add", "session_id": "sid-1", "texts": ["one", "two"]})
    assert sent[1][1]["action"] == "done" and sent[1][1]["ids"] == ["2"]
    assert "session_id" not in sent[1][1] and sent[1][1]["caller_pids"]
