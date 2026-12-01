"""Codex titles arrive after the row does, and must not need a cache bust.

Codex names a thread asynchronously: `thread/name/set` lands seconds after the
spawn returns, and the name is written to ~/.codex/state_*.sqlite. That DB is
deliberately excluded from the archive corpus signature, because it is WAL and
its mtime moves on every write from any live Codex session -- gating an
O(all-rows) rebuild on that would pin the CPU.

The cost of leaving it out was a visible bug: a freshly spawned Codex session
rendered as "(untitled)" until some unrelated change happened to invalidate the
archive cache. The fix treats the title as live state and re-layers it at serve
time. These pin that, and pin the cheap spawn probe that replaced a full
10 MB list refetch on every chase tick.
"""

import importlib
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest import mock


class CodexTitleRehydrateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = importlib.import_module("server")

    def snapshot(self, sid, title, first_message=""):
        return {
            sid: {
                "title": title,
                "first_user_message": first_message,
                "agent_nickname": None,
                "agent_role": None,
                "agent_path": None,
            }
        }

    def test_a_late_codex_title_reaches_a_cached_row(self):
        server = self.server
        sid = "019f-cached-thread"
        cached = {"session_id": sid, "engine": "codex", "display_name": "(untitled)"}
        with mock.patch.object(
            server, "_codex_titles_snapshot",
            return_value=self.snapshot(sid, "fix the spawn stall"),
        ), mock.patch.object(server, "_load_session_name_overrides", return_value={}):
            out = server._rehydrate_archive_cached_rows([cached])[0]
        self.assertEqual(out["display_name"], "fix the spawn stall")

    def test_a_ccc_rename_still_beats_the_engine_title(self):
        server = self.server
        sid = "019f-cached-thread"
        cached = {"session_id": sid, "engine": "codex", "display_name": "(untitled)"}
        with mock.patch.object(
            server, "_codex_titles_snapshot",
            return_value=self.snapshot(sid, "engine picked this"),
        ), mock.patch.object(
            server, "_load_session_name_overrides", return_value={sid: "my name"}
        ):
            out = server._rehydrate_archive_cached_rows([cached])[0]
        self.assertEqual(out["display_name"], "my name")
        self.assertTrue(out["name_overridden"])

    def test_saved_task_title_survives_copied_prompt_refresh(self):
        server = self.server
        sid = "019f-cached-thread"
        cached = {"session_id": sid, "engine": "codex", "display_name": "old"}
        first = "You are continuing a task from an earlier session"
        with mock.patch.object(server, "_codex_titles_snapshot",
                               return_value=self.snapshot(sid, first, first)), \
             mock.patch.object(server, "_load_session_name_overrides", return_value={}), \
             mock.patch.object(server, "_auto_titled_session_ids",
                               return_value={sid: "Fix attention sections"}):
            first_row = server._rehydrate_archive_cached_rows([cached])[0]
            next_row = server._rehydrate_archive_cached_rows([first_row])[0]
        self.assertEqual(first_row["task_title"], "Fix attention sections")
        self.assertEqual(next_row["task_title"], "Fix attention sections")
        self.assertIn("task_title", server._ARCHIVE_LIST_FIELDS)

    def test_persisted_sidebar_projection_receives_new_title_without_rebuild(self):
        server = self.server
        row = {"session_id": "saved-task", "engine": "codex", "display_name": "old"}
        with mock.patch.object(server, "_auto_titled_session_ids",
                               return_value={"saved-task": "Current task"}), \
             mock.patch.object(server, "_load_session_name_overrides",
                               return_value={"saved-task": "Manual topic"}):
            out = server._archive_list_project_rows([row])[0]
        self.assertEqual(out["display_name"], "Manual topic")
        self.assertEqual(out["task_title"], "Current task")
        self.assertTrue(out["name_overridden"])
        self.assertEqual(row["display_name"], "old")

    def test_title_changes_participate_in_sidebar_delta_updates(self):
        server = self.server
        server._archive_delta_ctx_remember("before-title", "test", "all", "{}", "{}",
                                           '{"saved-task":{"task_title":"Old"}}', 0)
        server._archive_delta_ctx_remember("after-title", "test", "all", "{}", "{}",
                                           '{"saved-task":{"task_title":"New"}}', 0)
        # When earlier tests filled the history, remembering "after-title"
        # evicts "before-title" and links it on a background thread.
        server._archive_delta_ctx_links_settle()
        changed, _ = server._archive_delta_ctx_changed_sids("before-title", "after-title")
        self.assertIn("saved-task", changed)

    def test_a_copied_prompt_is_not_reported_as_an_ai_title(self):
        """Codex stores the raw ask as `title` when it did not summarize."""
        server = self.server
        sid = "019f-cached-thread"
        cached = {"session_id": sid, "engine": "codex", "display_name": "x"}
        with mock.patch.object(
            server, "_codex_titles_snapshot",
            return_value=self.snapshot(sid, "same text", first_message="same text"),
        ), mock.patch.object(server, "_load_session_name_overrides", return_value={}):
            out = server._rehydrate_archive_cached_rows([cached])[0]
        self.assertIsNone(out["ai_title"])

    def test_a_corpus_with_no_codex_rows_never_opens_the_db(self):
        """Perf gate: the snapshot is lazy, not loaded on every serve."""
        server = self.server
        rows = [{"session_id": "abc", "engine": "claude", "display_name": "n"}]
        with mock.patch.object(server, "_codex_titles_snapshot") as snap, \
             mock.patch.object(server, "_load_session_name_overrides", return_value={}):
            server._rehydrate_archive_cached_rows(rows)
        snap.assert_not_called()

    def test_many_codex_rows_read_the_db_once(self):
        """Perf gate: batched, never per-row."""
        server = self.server
        rows = [
            {"session_id": f"sid-{i}", "engine": "codex", "display_name": "(untitled)"}
            for i in range(50)
        ]
        with mock.patch.object(
            server, "_codex_titles_snapshot", return_value={}
        ) as snap, mock.patch.object(
            server, "_load_session_name_overrides", return_value={}
        ):
            server._rehydrate_archive_cached_rows(rows)
        self.assertEqual(snap.call_count, 1)


class SessionLandedProbeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = importlib.import_module("server")

    def test_a_known_codex_thread_reports_landed_with_its_name(self):
        server = self.server
        sid = "019f-thread"
        row = {
            "id": sid,
            "title": " spawn stats ",
            "first_user_message": "first message",
        }
        with mock.patch.object(server, "_codex_fetch_threads", return_value=[row]) as fetch:
            out = server._session_landed(sid)
        self.assertEqual(fetch.call_args.args, ("id = ?", (sid,)))
        self.assertEqual(fetch.call_args.kwargs["limit"], 1)
        self.assertTrue(out["landed"])
        self.assertEqual(out["engine"], "codex")
        self.assertEqual(out["display_name"], "spawn stats")

    def test_an_unknown_session_reports_not_landed_rather_than_erroring(self):
        server = self.server
        with mock.patch.object(server, "_codex_fetch_threads", return_value=[]):
            out = server._session_landed("nothing-here")
        self.assertTrue(out["ok"])
        self.assertFalse(out["landed"])

    def test_an_empty_id_is_rejected(self):
        self.assertFalse(self.server._session_landed("")["ok"])

    def test_the_probe_never_builds_a_bulk_snapshot(self):
        server = self.server
        with mock.patch.object(server, "_codex_fetch_threads", return_value=[]), \
             mock.patch.object(server, "_codex_titles_snapshot") as titles, \
             mock.patch.object(server, "find_conversations") as build:
            server._session_landed("some-id")
        titles.assert_not_called()
        build.assert_not_called()


def test_landed_probe_sees_an_indexed_thread_arrive_and_change_in_wal(tmp_path, monkeypatch):
    import server
    from ccc_server import codex_accounts

    home = tmp_path / "account"
    home.mkdir()
    missing_home = tmp_path / "default"
    db = home / "state_5.sqlite"
    monkeypatch.delenv("CCC_CODEX_ACCOUNT_KEY", raising=False)
    monkeypatch.setattr(codex_accounts, "homes", lambda: [missing_home, home])
    monkeypatch.setattr(server, "_codex_home", lambda: missing_home)
    monkeypatch.setattr(server, "CODEX_STATE_DB", missing_home / "state_5.sqlite")
    monkeypatch.setattr(server, "PROJECTS_ROOT", tmp_path / "projects")
    deleted = set()
    monkeypatch.setattr(server, "_codex_deleted_thread_ids", deleted.copy)

    with sqlite3.connect(db) as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("CREATE TABLE threads(id TEXT PRIMARY KEY, title TEXT)")
        assert not server._session_landed("new-thread")["landed"]
        con.execute("INSERT INTO threads VALUES ('new-thread', 'First title')")
        con.commit()
        assert server._session_landed("new-thread")["display_name"] == "First title"
        con.execute("UPDATE threads SET title='Current title' WHERE id='new-thread'")
        con.commit()
        assert server._session_landed("new-thread")["display_name"] == "Current title"
        deleted.add("new-thread")
        assert not server._session_landed("new-thread")["landed"]


def test_landed_probe_still_checks_claude_when_codex_has_no_match(tmp_path, monkeypatch):
    import server

    project = tmp_path / "project"
    project.mkdir()
    (project / "new-thread.jsonl").touch()
    monkeypatch.setattr(server, "PROJECTS_ROOT", tmp_path)
    monkeypatch.setattr(server, "_codex_fetch_threads", lambda *args, **kwargs: [])
    monkeypatch.setattr(server, "_spawn_timeline_mark", lambda *args: False)

    assert server._session_landed("new-thread") == {
        "ok": True, "landed": True, "known": True, "engine": "claude",
    }


class JustSpawnedRowLabellingTests(unittest.TestCase):
    """A row now reaches the list before its engine writes a transcript.

    Measured: the row lands at ~4.9s, Codex writes title and first_user_message
    at ~6.9s. In that window the row rendered as "(untitled)" wearing an
    [EMPTY] chip. Both are honest about the transcript and misleading about
    what is happening, and CCC knows the prompt because it sent it.
    """

    @classmethod
    def setUpClass(cls):
        cls.server = importlib.import_module("server")

    @staticmethod
    def _spawn(age_sec, prompt="test6"):
        import time
        return {
            "prompt": prompt,
            "spawned_at": time.strftime(
                "%Y%m%dT%H%M%S", time.localtime(time.time() - age_sec)
            ),
        }

    def _rehydrate(self, row, spawn):
        from unittest import mock
        sid = row["session_id"]
        with mock.patch.object(
            self.server, "_spawn_registry_entries_by_session",
            return_value={sid: dict(spawn, session_id=sid)},
        ):
            return self.server._rehydrate_archive_cached_rows([dict(row)])[0]

    def test_a_just_spawned_row_shows_the_prompt_not_untitled(self):
        row = {"session_id": "s1", "engine": "codex", "display_name": "", "first_message": ""}
        out = self._rehydrate(row, self._spawn(10))
        self.assertEqual(out["display_name"], "test6")

    def test_a_just_spawned_row_suppresses_the_empty_chip(self):
        row = {"session_id": "s1", "engine": "codex", "display_name": "", "first_message": ""}
        out = self._rehydrate(row, self._spawn(10))
        self.assertTrue(out.get("spawn_recent"))

    def test_first_message_is_never_faked(self):
        """[EMPTY] must keep meaning "no transcript" — suppress it, don't lie."""
        row = {"session_id": "s1", "engine": "codex", "display_name": "", "first_message": ""}
        out = self._rehydrate(row, self._spawn(10))
        self.assertFalse(out.get("first_message"))

    def test_an_old_empty_session_still_reads_as_empty(self):
        """Created-but-unused is a real state and must stay visible."""
        row = {"session_id": "s1", "engine": "codex", "display_name": "", "first_message": ""}
        out = self._rehydrate(row, self._spawn(3600))
        self.assertFalse(out.get("spawn_recent"))

    def test_an_engine_title_is_not_overwritten_by_the_prompt(self):
        row = {"session_id": "s1", "engine": "codex",
               "display_name": "a real title", "first_message": ""}
        out = self._rehydrate(row, self._spawn(10))
        self.assertEqual(out["display_name"], "a real title")

    def test_a_row_with_a_transcript_is_left_alone(self):
        row = {"session_id": "s1", "engine": "codex",
               "display_name": "", "first_message": "already here"}
        out = self._rehydrate(row, self._spawn(10))
        self.assertFalse(out.get("spawn_recent"))

    def test_recency_gate_tolerates_a_missing_or_broken_timestamp(self):
        server = self.server
        self.assertFalse(server._spawn_is_recent({}))
        self.assertFalse(server._spawn_is_recent({"spawned_at": "not-a-date"}))


class CodexSignatureExtraKeysTests(unittest.TestCase):
    """The isolated-refresh keys must match what the signature actually folds in.

    _archive_signature_delta routes a codex-only extras change to an
    engine-scoped rebuild by matching against _archive_codex_extra_keys(). If
    that set drifts from _archive_corpus_signature_parts, the match silently
    fails and every new Codex session goes back to forcing a full rebuild --
    the 49.6s-to-appear bug, reintroduced quietly.
    """

    @classmethod
    def setUpClass(cls):
        cls.server = importlib.import_module("server")

    def test_every_codex_key_is_one_the_signature_tracks(self):
        server = self.server
        # The signature only folds in paths that exist, so on a machine with
        # no ~/.codex (CI) the check is vacuous. Give it a throwaway HOME
        # that has today's rollout dirs.
        with tempfile.TemporaryDirectory() as home, \
                mock.patch.dict(os.environ, {
                    "HOME": home,
                    "USERPROFILE": home,
                    "CODEX_HOME": str(Path(home) / ".codex"),
                }):
            for day_dir in server._codex_rollout_day_dirs():
                day_dir.mkdir(parents=True, exist_ok=True)
            _sig, _files, extras = server._archive_corpus_signature_parts()
            keys = server._archive_codex_extra_keys()
            self.assertTrue(keys, "no codex extra keys at all")
            present = [k for k in keys if k in extras]
        self.assertTrue(
            present,
            "none of _archive_codex_extra_keys() appear in the signature extras; "
            "the isolated codex refresh can never fire",
        )

    def test_the_rollout_day_dirs_are_included(self):
        """Codex nests rollouts by date, so today's dir is the one that moves."""
        server = self.server
        keys = server._archive_codex_extra_keys()
        for day_dir in server._codex_rollout_day_dirs():
            self.assertIn(str(day_dir), keys)


if __name__ == "__main__":
    unittest.main()
