"""Experimental idea tickets (ccc_server/idea_tickets.py).

Pure-module tests against a fake ``_core`` and a recorded ``_wt``: filing a
ticket for a UI-started session, inheriting it for continuations and child
sessions, skipping non-UI spawns, closing on archive of the latest session,
moving between queues, the flag gate on row stamping, and Jev's fallback.
No server.py, no real ``wt``.
"""

import importlib
import io
import json
import pathlib
import tempfile
import types
import unittest

it = importlib.import_module("ccc_server.idea_tickets")


class _Sync:
    """Run would-be daemon threads inline so assertions see their effects."""

    def __init__(self, target, args=(), daemon=None):
        self._target, self._args = target, args

    def start(self):
        self._target(*self._args)


class IdeaTicketsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(self.tmp.name)
        (root / "markers").mkdir()
        self.flag = True
        self.registry = {}
        self.transcripts = {}
        self.calls = []
        self.next_ref = 1
        self._orig = (it._core, it._wt, it.threading.Thread)
        it._state_cache.update({"key": None, "data": None})
        it._queues_ready.clear()
        it._inflight.clear()

        def first_user_text(path):
            return self.transcripts.get(path, {}).get("text", "")

        self.core = types.SimpleNamespace(
            COMMAND_CENTER_STATE_DIR=root,
            SPAWN_MARKERS_DIR=root / "markers",
            _feature_flag=lambda name: self.flag and name == "idea_tickets",
            _spawn_registry_entry_for_session=lambda sid: self.registry.get(sid),
            _find_session_jsonl=lambda sid: sid if sid in self.transcripts else None,
            _continued_from_session_id_from_transcript=(
                lambda path: self.transcripts.get(path, {}).get("continued_from", "")),
            _extract_user_prompt_text=lambda ev: ev.get("text", ""),
            _log_activity=lambda *a: None,
            _restamp_archive_serve_cache_after_mutation=lambda: None,
        )
        it._core = self.core
        it._wt = self._fake_wt
        it.threading.Thread = _Sync
        it._first_user_text = first_user_text

    def tearDown(self):
        it._core, it._wt, it.threading.Thread = self._orig
        importlib.reload(it)
        self.tmp.cleanup()

    def _fake_wt(self, args, cwd=None, timeout=30):
        self.calls.append(list(args))
        if args[0] in ("take", "add"):
            queue = args[args.index("-q") + 1]
            ref = f"{queue}-{self.next_ref}"
            self.next_ref += 1
            return 0, f"FILED: {ref}  title\nCLAIMED: {ref} -> x\n"
        if args[0] == "edit" and "--queue" in args:
            queue = args[args.index("--queue") + 1]
            return 0, f"EDITED: {queue}-99 (moved)  title\n"
        return 0, ""

    def _ui_session(self, sid, text="Add a dark mode toggle"):
        self.registry[sid] = {"spawned_via": "ui", "cwd": "/tmp"}
        self.transcripts[sid] = {"text": text}
        it.note_ui_spawn(sid, "ui")

    def test_ui_session_gets_ticket_in_classified_queue(self):
        self._ui_session("s1", "The save button crashes")
        res = it.attach_or_file("s1", classify_fn=lambda text: "small_bug")
        self.assertEqual(res["ref"], "SMALL-BUGS-1")
        take = [c for c in self.calls if c[0] == "add"][0]
        self.assertNotIn("--worker", take)  # unclaimed: WT never renames the session
        self.assertEqual(take[take.index("--type") + 1], "bug")
        self.assertIn(["drain", "off", "SMALL-BUGS"], self.calls)
        row = it.idea_ticket_rows_map()["s1"]
        self.assertEqual((row["ref"], row["queue"], row["sessions"]), ("SMALL-BUGS-1", "SMALL-BUGS", 1))

    def test_completion_review_stays_scoped_to_reviewed_session(self):
        self._ui_session("s1")
        it.attach_or_file("s1", classify_fn=lambda text: "idea")
        it._mutate(lambda d: d["sessions"]["s1"].update(ready_to_close_reviewed_at=123))
        self.transcripts["s2"] = {"continued_from": "s1"}
        it.attach_or_file("s2", continued_from_hint="s1")
        rows = it.idea_ticket_rows_map()
        self.assertEqual(rows["s1"]["ready_to_close_reviewed_at"], 123)
        self.assertEqual(rows["s2"]["ready_to_close_reviewed_at"], 0)

    def test_moved_rows_keep_only_eligible_ticket_sessions(self):
        data = {
            "sessions": {
                "moved": {"ref": "IDEAS-1", "moved_at": "100"},
                "old": {"ref": "IDEAS-1", "moved_at": 99},
                "invalid": {"ref": "IDEAS-1", "moved_at": "unknown"},
                "nonfinite": {"ref": "IDEAS-1", "moved_at": "inf"},
                "missing": {"ref": "IDEAS-2", "moved_at": 101},
            },
            "tickets": {"IDEAS-1": {"queue": "IDEAS", "sessions": []}},
            "pending": {"pending": {}},
        }
        all_rows = it.idea_ticket_rows_map(data=data)
        self.assertEqual(it.idea_ticket_rows_map(data=data, moved_since=100),
                         {"moved": all_rows["moved"]})
        self.assertEqual(it.idea_ticket_rows_map(data=data, moved_since=0), all_rows)
        self.flag = False
        self.assertEqual(it.idea_ticket_rows_map(data=data, moved_since=100), {})

    def test_explicit_archive_is_distinct_from_ticket_completion(self):
        self._ui_session("s1")
        it.attach_or_file("s1", classify_fn=lambda text: "idea")
        ref = it.idea_ticket_rows_map()["s1"]["ref"]
        it._mutate(lambda d: d["tickets"][ref].update(closed=True))
        self.assertFalse(it.idea_ticket_rows_map()["s1"]["explicitly_archived"])
        it.note_explicit_archive(["s1"], True)
        self.assertTrue(it.idea_ticket_rows_map()["s1"]["explicitly_archived"])
        self.assertTrue(it.idea_ticket_rows_map()["s1"]["closed"])
        it.note_explicit_archive(["s1"], False)
        self.assertFalse(it.idea_ticket_rows_map()["s1"]["explicitly_archived"])

    def test_manual_archive_survives_ticket_filing(self):
        self._ui_session("s1")
        it.note_explicit_archive(["s1"], True)
        self.assertTrue(it.idea_ticket_rows_map()["s1"]["explicitly_archived"])
        ref = it.attach_or_file("s1", classify_fn=lambda text: "idea")["ref"]

        row = it.idea_ticket_rows_map()["s1"]
        self.assertEqual(row["ref"], ref)
        self.assertTrue(row["explicitly_archived"])
        self.assertFalse(row["closed"])

        it.note_explicit_archive(["s1"], False)
        self.assertFalse(it.idea_ticket_rows_map()["s1"]["explicitly_archived"])

    def test_restore_before_filing_clears_manual_archive(self):
        self._ui_session("s1")
        it.note_explicit_archive(["s1"], True)
        it.note_explicit_archive(["s1"], False)
        it.attach_or_file("s1", classify_fn=lambda text: "idea")
        self.assertFalse(it.idea_ticket_rows_map()["s1"]["explicitly_archived"])

    def test_owner_input_reopens_closed_ticket_without_archive_flag(self):
        self._ui_session("s1")
        it.attach_or_file("s1", classify_fn=lambda text: "idea")
        ref = it.idea_ticket_rows_map()["s1"]["ref"]
        it._mutate(lambda d: d["tickets"][ref].update(closed=True))
        self.core._load_archived_conversations = lambda **kw: []
        self.core._set_conversations_archived = lambda *a, **kw: ([], ["s1"], [], set())
        it.resume_after_owner_input("s1", "Continue")
        self.assertFalse(it.idea_ticket_rows_map()["s1"]["closed"])
        self.assertTrue(any(c[:2] == ["reopen", ref] for c in self.calls))

    def test_owner_input_gives_session_its_own_ticket_when_old_one_stays_closed(self):
        self.core._load_archived_conversations = lambda **kw: []
        self.core._set_conversations_archived = lambda *a, **kw: ([], [], [], set())
        for sid, kind, handoff in (("p1", "child", {}), ("p2", "", {"owner": "watchtower"})):
            self._ui_session(sid)
            it.attach_or_file(sid, classify_fn=lambda text: "idea")
            old = it.idea_ticket_rows_map()[sid]["ref"]
            target = sid
            if kind:
                target = "kid"
                it._attach(target, old, kind, sid)
            it._mutate(lambda d: d["tickets"][old].update(closed=True, handoff=handoff))
            reply = "Export the results\nInclude all columns."
            it.resume_after_owner_input(target, reply)
            it._sweep_titles([{"session_id": target, "ai_title": "Original topic"}], it.load_state())
            add = [call for call in self.calls if call[0] == "add"][-1]
            self.assertEqual(add[add.index("--title") + 1], reply.splitlines()[0])
            self.assertEqual(add[add.index("--text") + 1], f"Started in CCC session {target}.\n\n{reply}")
            row = it.idea_ticket_rows_map()[target]
            self.assertNotEqual(row["ref"], old)
            ticket = it.load_state()["tickets"][row["ref"]]
            self.assertEqual(ticket["task_brief"], reply)
            self.assertEqual(ticket["title"], reply.splitlines()[0])
            self.assertFalse(row["closed"])
            self.assertFalse(any(c[:2] == ["reopen", old] for c in self.calls))
            self.assertTrue(it.load_state()["tickets"][old]["closed"])

    def test_owner_input_restores_archived_group_and_clears_explicit_marker(self):
        self._ui_session("s1")
        it.attach_or_file("s1", classify_fn=lambda text: "idea")
        it.note_explicit_archive(["s1"], True)
        self.core._load_archived_conversations = lambda **kw: ["s1"]
        restored = []
        def restore(sids, archived, **kw):
            restored.append((sids, archived, kw))
            it.note_explicit_archive(sids, archived)
            return sids, [], [], set(sids)
        self.core._set_conversations_archived = restore
        it.resume_after_owner_input("s1", "Continue")
        self.assertEqual(restored, [(["s1"], False, {"source": "composer"})])
        self.assertFalse(it.idea_ticket_rows_map()["s1"]["explicitly_archived"])

    def test_pending_ui_spawn_rows_as_ideas_until_filed(self):
        self._ui_session("s1")
        row = it.idea_ticket_rows_map()["s1"]
        self.assertEqual((row["ref"], row["queue"], row["pending"]), ("", "IDEAS", True))
        it.attach_or_file("s1", classify_fn=lambda t: "small_bug")
        row = it.idea_ticket_rows_map()["s1"]
        self.assertEqual(row["ref"], "SMALL-BUGS-1")
        self.assertNotIn("pending", row)

    def test_late_ui_origin_recovers_automatic_skip_only(self):
        it.attach_or_file("late")
        self.assertIn("skip", it.load_state()["sessions"]["late"])
        it.note_ui_spawn("late", "ui")
        self.assertNotIn("late", it.load_state()["sessions"])
        self.assertIn("late", it.load_state()["pending"])
        it.attach_or_file("late", classify_fn=lambda text: "small_bug")
        it.note_ui_spawn("late", "ui")  # polling never reopens a filed entry
        self.assertNotIn("late", it.load_state()["pending"])
        it.detach_ticket("late")
        it.note_ui_spawn("late", "ui")  # explicit Other remains intentional
        self.assertEqual(it.load_state()["sessions"]["late"]["skip"], "other")
        self.assertNotIn("late", it.load_state()["pending"])

    def test_continuation_and_child_inherit_without_comments(self):
        self._ui_session("s1")
        it.attach_or_file("s1", classify_fn=lambda t: "idea")
        self.transcripts["s2"] = {"text": "You are continuing", "continued_from": "s1"}
        self.registry["s2"] = {"spawned_via": "ui"}
        self.assertEqual(it.attach_or_file("s2")["kind"], "continued")
        self.registry["s3"] = {"spawned_via": "cli", "parent_session_id": "s2"}
        self.transcripts["s3"] = {"text": "helper"}
        self.assertEqual(it.attach_or_file("s3")["kind"], "child")
        self.assertEqual(it.ticket_for_session("s3")["sessions"], ["s1", "s2", "s3"])
        comments = [c for c in self.calls if c[0] == "comment"]
        self.assertEqual(len(comments), 0)
        self.assertEqual(len([c for c in self.calls if c[0] == "add"]), 1)

    def test_migration_stores_links_only_in_graph_and_keeps_projection(self):
        self._ui_session("root")
        it.attach_or_file("root", classify_fn=lambda text: "idea")
        self.registry["child"] = {"parent_session_id": "root"}
        self.transcripts["child"] = {"text": "helper"}
        it.attach_or_file("child")
        before = it.ticket_for_session("child")
        it.migrate_lineage(writers_ready=True)
        raw = json.loads(it._state_path().read_text())
        self.assertNotIn("child", raw["sessions"])
        self.assertNotIn("sessions", raw["tickets"][before["ref"]])
        self.assertEqual(it.ticket_for_session("child"), before)
        it._mutate(lambda data: data["sessions"]["child"].update(explicitly_archived=True))
        self.assertTrue(it.idea_ticket_rows_map()["child"]["explicitly_archived"])
        self.assertTrue(it._state_path().with_suffix(".pre-graph.json").exists())
        self.assertFalse([call for call in self.calls if call[0] == "comment"])

    def test_migration_requires_explicit_writer_adoption_and_preserves_legacy(self):
        self._ui_session("root")
        it.attach_or_file("root", classify_fn=lambda text: "idea")
        with self.assertRaises(ValueError):
            it.migrate_lineage()
        self.assertNotEqual(json.loads(it._state_path().read_text()).get("schema"), 2)

    def test_non_ui_spawn_is_skipped(self):
        self.registry["w1"] = {"spawned_via": "cli"}
        self.transcripts["w1"] = {"text": "worker"}
        self.assertTrue(it.attach_or_file("w1")["skipped"])
        self.assertNotIn("w1", it.idea_ticket_rows_map())
        self.assertFalse([c for c in self.calls if c[0] == "add"])
        # Known sessions never re-run the lookup on later turns.
        self.assertEqual(it.on_turn_end("w1")["reason"], "known")

    def test_plugin_side_calls_never_inherit_or_comment(self):
        self._ui_session("parent")
        it.attach_or_file("parent", classify_fn=lambda t: "idea")
        self.calls.clear()
        for prefix in ("te-side", "wt-model"):
            with self.subTest(prefix=prefix):
                sid = prefix + "-session"
                self.registry[sid] = {"cwd": f"/tmp/{prefix}-check",
                                      "parent_session_id": "parent"}
                self.transcripts[sid] = {"text": "checker", "continued_from": "parent"}
                it.note_ui_spawn(sid, "ui")
                result = it.attach_or_file(sid)
                self.assertTrue(result["skipped"])
                self.assertNotIn(sid, it.load_state()["pending"])
                self.assertIsNone(it.ticket_for_session(sid))
        self.assertEqual(it.ticket_for_session("parent")["sessions"], ["parent"])
        self.assertEqual(self.calls, [])

    def test_unregistered_side_call_uses_transcript_provenance(self):
        self._ui_session("parent")
        it.attach_or_file("parent", classify_fn=lambda t: "idea")
        self.calls.clear()
        for event in ({"type": "user", "cwd": "/tmp/te-side-check"},
                      {"type": "session_meta", "payload": {"cwd": "/tmp/wt-model-check"}}):
            with self.subTest(event=event):
                transcript = pathlib.Path(self.tmp.name) / "checker.jsonl"
                transcript.write_text(json.dumps(event) + "\n")
                self.core._find_session_jsonl = lambda sid: transcript
                self.assertTrue(it.attach_or_file("check", parent_hint="parent")["skipped"])
                self.assertIsNone(it.ticket_for_session("check"))
        self.assertEqual(self.calls, [])

    def test_sweep_skips_side_call_rows_without_using_titles(self):
        self._ui_session("parent")
        it.attach_or_file("parent", classify_fn=lambda t: "idea")
        self.calls.clear()
        rows = [{"session_id": "check", "session_cwd": "/tmp/te-side-check"},
                {"session_id": "old", "slug": "-tmp-wt-model-check"},
                {"session_id": "real", "display_name": "te-side-check",
                 "session_cwd": "/projects/app"}]
        for row in rows:
            row.update(parent_session_id="parent", last_event_type="result")
        self.assertEqual(it.sweep_rows(rows), 1)
        self.assertEqual(it.ticket_for_session("parent")["sessions"], ["parent", "real"])
        self.assertEqual(len([c for c in self.calls if c[0] == "comment"]), 0)

    def test_side_call_marker_and_encoded_transcript_directory(self):
        marker = pathlib.Path(self.core.SPAWN_MARKERS_DIR) / "marked.json"
        marker.write_text(json.dumps({"cwd": "/tmp/te-side-marker"}))
        self.assertTrue(it.attach_or_file("marked", parent_hint="parent")["skipped"])
        self.assertEqual(it.load_state()["sessions"]["marked"]["skip"], "plugin side call")
        self.assertTrue(it._plugin_side_call(jsonl="/archive/-tmp-te-side-check/id.jsonl"))
        self.assertFalse(it._plugin_side_call(row={"slug": "-tmp-te-side-old",
                                                  "session_cwd": "/projects/app"}))

    def test_archive_latest_closes_earlier_is_silent_unarchive_reopens(self):
        self._ui_session("s1")
        it.attach_or_file("s1", classify_fn=lambda t: "idea")
        self.transcripts["s2"] = {"text": "cont", "continued_from": "s1"}
        it.attach_or_file("s2")
        self.calls.clear()
        it.on_archive("s1", True)
        self.assertEqual(self.calls, [])
        it.on_archive("s2", True)
        self.assertTrue([c for c in self.calls if c[0] == "close"])
        self.assertTrue(it.ticket_for_session("s2")["closed"])
        it.on_archive("s2", False)
        self.assertTrue([c for c in self.calls if c[0] == "reopen"])
        self.assertFalse(it.ticket_for_session("s2")["closed"])

    def test_group_workers_with_stale_snapshots_transition_only_once(self):
        self._ui_session("s1")
        it.attach_or_file("s1", classify_fn=lambda t: "idea")
        for sid in ("s2", "s3"):
            it.attach_or_file(sid, continued_from_hint="s1")
        open_snapshot = it.ticket_for_session("s1")
        self.calls.clear()
        for sid in ("s1", "s2", "s3", "s3"):
            it._archive_worker(sid, open_snapshot, True)
        self.assertEqual([c[0] for c in self.calls], ["close"])
        closed_snapshot = it.ticket_for_session("s1")
        for sid in ("s1", "s2", "s3"):
            it._archive_worker(sid, closed_snapshot, False)
        self.assertEqual([c[0] for c in self.calls], ["close", "reopen"])

    def test_queued_archive_worker_ignores_superseded_action(self):
        self._ui_session("s1")
        it.attach_or_file("s1", classify_fn=lambda t: "idea")
        ticket = it.ticket_for_session("s1")
        self.core._load_archived_conversations = lambda **kw: []
        self.calls.clear()
        it._archive_worker("s1", ticket, True)
        self.assertEqual(self.calls, [])
        self.assertFalse(it.ticket_for_session("s1")["closed"])

    def test_parallel_unarchive_workers_reopen_once(self):
        self._ui_session("s1")
        it.attach_or_file("s1", classify_fn=lambda t: "idea")
        it._mutate(lambda d: d["tickets"]["IDEAS-1"].update(closed=True))
        ticket = it.ticket_for_session("s1")
        entered, release, duplicate, second_started = (it.threading.Event() for _ in range(4))
        real_wt = it._wt

        def slow_reopen(args, **kw):
            if args[0] == "reopen":
                if entered.is_set():
                    duplicate.set()
                entered.set()
                release.wait(2)
            return real_wt(args, **kw)

        it._wt = slow_reopen
        self.calls.clear()
        first = self._orig[2](target=it._archive_worker, args=("s1", ticket, False))
        def run_second():
            second_started.set()
            it._archive_worker("s1", ticket, False)
        second = self._orig[2](target=run_second)
        first.start()
        try:
            self.assertTrue(entered.wait(1))
            second.start()
            self.assertTrue(second_started.wait(1))
            duplicate.wait(0.1)
        finally:
            release.set()
            first.join(3)
            if second.ident is not None:
                second.join(3)
        self.assertFalse(first.is_alive() or second.is_alive())
        self.assertFalse(duplicate.is_set())
        self.assertEqual([c[0] for c in self.calls], ["reopen"])

    def test_move_rewrites_ref_for_every_session(self):
        self._ui_session("s1")
        it.attach_or_file("s1", classify_fn=lambda t: "idea")
        self.transcripts["s2"] = {"text": "cont", "continued_from": "s1"}
        it.attach_or_file("s2")
        res = it.move_ticket("s2", "small-bugs")
        self.assertEqual((res["ref"], res["queue"]), ("SMALL-BUGS-99", "SMALL-BUGS"))
        self.assertEqual(it.ticket_for_session("s1")["ref"], "SMALL-BUGS-99")
        self.assertFalse(it.move_ticket("s1", "WATCH")["ok"])

    def test_move_to_other_detaches_and_refiles_on_return(self):
        self._ui_session("s1")
        it.attach_or_file("s1", classify_fn=lambda t: "idea")
        self.transcripts["s2"] = {"text": "cont", "continued_from": "s1"}
        it.attach_or_file("s2")
        res = it.move_ticket("s2", "other")
        self.assertEqual((res["ok"], res["queue"]), (True, "OTHER"))
        self.assertIn("close", [c[0] for c in self.calls])
        rows = it.idea_ticket_rows_map()
        self.assertNotIn("s1", rows)
        self.assertNotIn("s2", rows)
        # Skipped, so neither a sweep nor a turn end re-files it.
        self.assertEqual(it.on_turn_end("s2")["reason"], "known")
        res = it.move_ticket("s2", "IDEAS")
        self.assertEqual((res["ok"], res["queue"]), (True, "IDEAS"))
        self.assertEqual(it.idea_ticket_rows_map()["s2"]["ref"], res["ref"])

    def test_old_ui_session_is_not_backfilled(self):
        # spawned_via=ui in the registry, but spawned before the flag noted it.
        self.registry["old"] = {"spawned_via": "ui"}
        self.transcripts["old"] = {"text": "old work"}
        self.assertTrue(it.attach_or_file("old")["skipped"])
        it.note_ui_spawn("cli1", "cli")
        self.assertNotIn("cli1", it.load_state()["pending"])

    def test_manual_move_persists_recency_on_only_the_moved_session(self):
        self._ui_session("s1")
        it.attach_or_file("s1", classify_fn=lambda t: "idea")
        self.transcripts["s2"] = {"text": "cont", "continued_from": "s1"}
        it.attach_or_file("s2")
        it.move_ticket("s2", "SMALL-BUGS")
        moved_at = it.note_manual_move("s2")
        it._state_cache.update({"key": None, "data": None})
        rows = it.idea_ticket_rows_map()
        self.assertGreater(moved_at, 0)
        self.assertEqual(rows["s2"]["moved_at"], moved_at)
        self.assertEqual(rows["s1"]["moved_at"], 0)

    def test_ticketless_session_files_from_row_menu(self):
        self.registry["old"] = {"spawned_via": "terminal", "cwd": "/tmp"}
        self.transcripts["old"] = {"text": "The list flickers"}
        self.assertTrue(it.attach_or_file("old")["skipped"])  # recorded skip
        res = it.move_ticket("old", "SMALL-BUGS")
        self.assertEqual((res["ref"], res["queue"]), ("SMALL-BUGS-1", "SMALL-BUGS"))
        self.assertEqual(it.idea_ticket_rows_map()["old"]["ref"], "SMALL-BUGS-1")

    def test_backfill_files_oldest_first_and_continuations_join(self):
        it.classify = lambda text: "idea"
        self.registry["a"] = {"spawned_via": "terminal"}
        self.registry["c"] = {"spawned_via": "terminal"}
        self.transcripts["a"] = {"text": "Build the thing"}
        self.transcripts["b"] = {"text": "You continue", "continued_from": "a"}
        self.transcripts["c"] = {"text": "Other work"}
        self.assertTrue(it.attach_or_file("c")["skipped"])
        res = it.backfill(["a", "b", "c", "agent-x", "a"])
        self.assertEqual(res["queued"], 3)
        self.assertEqual(it.ticket_for_session("b")["sessions"], ["a", "b"])
        self.assertEqual(it.ticket_for_session("c")["ref"], "IDEAS-2")
        self.assertEqual(len([c for c in self.calls if c[0] == "add"]), 2)
        self.assertEqual(it.load_state()["pending"], {})
        self.assertEqual(it.backfill(["a", "b", "c"])["queued"], 0)  # idempotent

    def test_backfill_requires_owner_launch_for_new_tickets(self):
        self.transcripts["w1"] = {"text": "You continue the work of session abc (x)."}
        self.transcripts["w2"] = {"text": "You are continuing a task from an earlier Claude session."}
        self.registry["w3"] = {"spawned_via": "watchtower", "cwd": "/tmp"}
        self.transcripts["w3"] = {"text": "Fix the thing"}
        self.registry["idea"] = {"spawned_via": "terminal"}
        self.transcripts["idea"] = {
            "text": "You are continuing a task from an earlier session: add a dark mode toggle",
        }
        it.classify = lambda text, **kw: "idea"
        it.backfill(["w1", "w2", "w3", "idea"])
        self.assertEqual(sorted(it.idea_ticket_rows_map()), ["idea"])
        state = it.load_state()
        self.assertTrue(it._auto_skip(state["sessions"]["w1"]))
        self.assertEqual(state["sessions"]["w3"]["skip"], "automated launch")
        self.assertEqual(state["pending"], {})

    def test_codex_automation_in_ui_pending_and_legacy_backfill(self):
        root = pathlib.Path(self.tmp.name)
        rollouts = {}
        for sid, originator, source in (
            ("worker", "watchtower_app_worker", "vscode"),
            ("judge", "codex_exec", "exec"),
            ("owner", "claude-command-center", "vscode"),
        ):
            rollout = root / f"rollout-{sid}.jsonl"
            rollout.write_text(
                json.dumps({"type": "session_meta", "payload": {
                    "originator": originator, "source": source, "cwd": "/tmp",
                }}) + "\n"
                + json.dumps({"type": "response_item", "payload": {
                    "role": "user", "content": [{"type": "input_text", "text": "# AGENTS.md"}],
                }}) + "\n"
            )
            rollouts[sid] = rollout
        self.core._resolve_codex_rollout_path = rollouts.get
        it.note_ui_spawn("worker", "ui")
        it.note_ui_spawn("owner", "ui")
        it._mutate(lambda state: state["pending"].update(
            judge={"at": int(it.time.time()), "backfill": True},
        ))
        self.registry["judge"] = {"spawned_via": "terminal"}
        classified = []
        for sid in rollouts:
            it.attach_or_file(sid, classify_fn=lambda text: classified.append(text) or "idea",
                              text_hint="Discuss a new feature")
        self.assertEqual(classified, ["Discuss a new feature"])
        self.assertEqual(it.load_state()["pending"], {})
        self.assertEqual(sorted(it.idea_ticket_rows_map()), ["owner"])
        self.assertFalse(it.file_ticket("worker", "IDEAS")["ok"])
        self.assertEqual(len([c for c in self.calls if c[0] == "add"]), 1)

    def test_stale_ui_pending_checks_marker_and_watchtower_ledger(self):
        root = pathlib.Path(self.tmp.name)
        (root / "markers" / "routine.json").write_text(json.dumps({"kind": "scheduled"}))
        self.core._wt_read_session_origins = lambda: {"verifier": {"role": "verifier"}}
        for sid in ("routine", "verifier"):
            self._ui_session(sid)
            self.assertEqual(it.attach_or_file(sid)["reason"], "automated launch")
        self.assertEqual(it.load_state()["pending"], {})
        self.assertEqual(self.calls, [])

    def test_continuation_of_automated_session_files_no_ticket(self):
        # CCC-739: an IDEAS ticket was filed for a WatchTower worker's long-run
        # continuation that went through the UI spawn route.
        self.core._wt_read_session_origins = lambda: {"worker": {"role": "worker"}}
        self.transcripts["worker"] = {"text": "Drain the DEMO WatchTower queue"}
        self._ui_session("handoff", "You are continuing a task from an earlier Codex session, which ran long.")
        self.transcripts["handoff"]["continued_from"] = "worker"
        res = it.attach_or_file("handoff", classify_fn=lambda text: "idea")
        self.assertTrue(res["skipped"])
        self.assertTrue(res["reason"].startswith("automated launch"))
        # The skip propagates down a chain of hand-offs.
        self._ui_session("handoff2", "You are continuing a task from an earlier Codex session.")
        self.transcripts["handoff2"]["continued_from"] = "handoff"
        self.assertTrue(it.attach_or_file("handoff2", classify_fn=lambda text: "idea")["skipped"])
        # A helper the routine spawned is automation too (marker on the parent).
        (pathlib.Path(self.tmp.name) / "markers" / "run.json").write_text(json.dumps(
            {"kind": "routine", "lane": "workers", "spawned_via": "ccc-app-routine"}))
        self._ui_session("helper")
        self.assertTrue(it.attach_or_file("helper", parent_hint="run")["skipped"])
        self.assertEqual(self.calls, [])
        # An owner session's continuation still files when its origin had none.
        self._ui_session("owner")
        self._ui_session("owner-next", "You are continuing a task from an earlier Claude session.")
        self.transcripts["owner-next"]["continued_from"] = "owner"
        it._mutate(lambda d: d["sessions"].update(owner={"skip": "moved to Other", "at": 1}))
        self.assertTrue(it.attach_or_file("owner-next", classify_fn=lambda text: "idea").get("ref"))

    def test_ui_continuation_still_gets_a_ticket(self):
        self._ui_session("u1", "You are continuing a task from an earlier Codex session.")
        res = it.attach_or_file("u1", classify_fn=lambda text: "idea")
        self.assertTrue(res.get("ref"))

    def _ticket(self, sid="s1"):
        self._ui_session(sid)
        it.attach_or_file(sid, classify_fn=lambda text: "idea")
        return it.idea_ticket_rows_map()[sid]["ref"]

    def _fake_queue(self, active, statuses):
        def fake(args, cwd=None, timeout=30):
            self.calls.append(list(args))
            if args[0] == "ls":
                return (0, json.dumps([{"ref": r} for r in active])) if active is not None else (1, "")
            if args[0] == "find":
                status = statuses.get(args[1])
                return (0, json.dumps({"status": status})) if status else (1, "")
            return 0, ""
        it._wt = fake

    def test_closed_sync_marks_a_ticket_closed_directly_in_watchtower(self):
        ref = self._ticket()
        self._fake_queue([], {ref: "closed"})
        self.assertEqual(it.sync_closed_tickets(), 1)
        self.assertTrue(it.idea_ticket_rows_map()["s1"]["closed"])
        self.assertEqual(it.sync_closed_tickets(), 0)  # settled: no second write

    def test_closed_sync_leaves_active_moved_and_unreadable_tickets_alone(self):
        ref = self._ticket()
        self._fake_queue([ref], {ref: "closed"})   # still listed active
        self.assertEqual(it.sync_closed_tickets(), 0)
        self._fake_queue([], {})                    # moved: its old ref is gone
        self.assertEqual(it.sync_closed_tickets(), 0)
        self._fake_queue(None, {ref: "closed"})     # wt ls failed
        self.assertEqual(it.sync_closed_tickets(), 0)
        self.assertFalse(it.idea_ticket_rows_map()["s1"]["closed"])

    def test_closed_sync_is_throttled_off_the_list_path(self):
        ref = self._ticket()
        self._fake_queue([], {ref: "closed"})
        it._closed_sync.update(at=0.0, running=False)
        it._tick_closed_sync(1000.0)
        self.assertTrue(it.idea_ticket_rows_map()["s1"]["closed"])
        self.calls.clear()
        it._tick_closed_sync(1000.0 + it.CLOSED_SYNC_EVERY_S - 1)
        self.assertEqual(self.calls, [])

    def test_late_filer_never_overwrites_a_filed_ticket(self):
        # Two processes sweep the same pending session: the archive-refresh
        # subprocess files it, then the server's thread arrives late.
        self._ui_session("s1")
        self.assertEqual(it.attach_or_file("s1", classify_fn=lambda t: "idea")["ref"], "IDEAS-1")
        self.assertTrue(it.attach_or_file("s1")["skipped"])  # no longer pending
        self.assertEqual(it.ticket_for_session("s1")["ref"], "IDEAS-1")
        # A live claim from another filer blocks a second ticket.
        self._ui_session("s2")
        it._mutate(lambda d: d["sessions"].__setitem__("s2", {"filing": 1, "at": int(it.time.time())}))
        self.assertTrue(it.attach_or_file("s2", classify_fn=lambda t: "idea")["known"])
        self.assertEqual(len([c for c in self.calls if c[0] == "add"]), 1)

    def test_sweep_retitles_ticket_from_session_title(self):
        self._ui_session("s1", "Can we fix this heads up: the VM cannot auto-update")
        ref = it.attach_or_file("s1", classify_fn=lambda t: "idea")["ref"]
        rows = [{"session_id": "s1", "display_name": "\U0001f9f5 IDEAS#1: Can we fix",
                 "auto_titled": True, "first_message": "Can we fix this"}]
        it.sweep_rows(rows)
        self.assertFalse([c for c in self.calls if c[0] == "edit"])  # WT badge name
        rows[0]["display_name"] = "harbor-growth auto-update stall"
        it.sweep_rows(rows)
        self.assertIn(["edit", ref, "--title", "harbor-growth auto-update stall"], self.calls)
        it.sweep_rows(rows)
        self.assertEqual(len([c for c in self.calls if c[0] == "edit"]), 1)

    def test_sweep_retitles_only_from_started_session(self):
        # CCC-263: a continuation/child row's title must not rename the topic.
        self._ui_session("s1", "Ideas tickets: who owns what")
        ref = it.attach_or_file("s1", classify_fn=lambda t: "idea")["ref"]
        self.transcripts["k1"] = {"text": "child"}
        self.transcripts["c1"] = {"text": "continuation"}
        it.attach_or_file("k1", parent_hint="s1")
        it.attach_or_file("c1", continued_from_hint="s1")
        self.assertEqual(it.ticket_for_session("k1")["ref"], ref)
        self.assertEqual(it.ticket_for_session("c1")["ref"], ref)
        rows = [
            {"session_id": "k1", "parent_session_id": "s1", "display_name": "Child review",
             "auto_titled": True, "first_message": "child"},
            {"session_id": "c1", "continued_from_session_id": "s1",
             "display_name": "Previous sessions without GitHub tickets",
             "auto_titled": True, "first_message": "continuation"},
        ]
        it.sweep_rows(rows)
        self.assertFalse([c for c in self.calls if c[0] == "edit"])
        rows.append({"session_id": "s1", "display_name": "Ideas tickets: ownership",
                     "auto_titled": True, "first_message": "Ideas tickets: who owns what"})
        it.sweep_rows(rows)
        self.assertEqual([c for c in self.calls if c[0] == "edit"],
                         [["edit", ref, "--title", "Ideas tickets: ownership"]])

    def test_sweep_files_replied_pending_and_children_only(self):
        self._ui_session("c1")  # pending, replied
        self._ui_session("c2")  # pending, no reply yet
        rows = [
            {"session_id": "c1", "last_assistant_preview": "OK"},
            {"session_id": "c2", "last_event_type": "user"},
            {"session_id": "x9", "last_assistant_preview": "hi"},  # not a candidate
        ]
        self.assertEqual(it.sweep_rows(rows), 1)
        self.assertEqual(it.ticket_for_session("c1")["ref"], "IDEAS-1")
        self.assertNotIn("x9", it.load_state()["sessions"])
        self.assertIn("c2", it.load_state()["pending"])
        self.transcripts["k1"] = {"text": "child"}
        rows = [{"session_id": "k1", "parent_session_id": "c1", "last_assistant_preview": "done"}]
        self.assertEqual(it.sweep_rows(rows), 1)
        self.assertEqual(it.ticket_for_session("k1")["sessions"], ["c1", "k1"])
        self.assertEqual(it.sweep_rows(rows), 0)  # known now
        # Codex rows: no preview, but a finished turn ends on a result event.
        it.note_ui_spawn("cx1", "ui")
        rows = [{"session_id": "cx1", "last_event_type": "result", "first_message": "Fix the crash"}]
        self.assertEqual(it.sweep_rows(rows), 1)
        take = [c for c in self.calls if c[0] == "add"][-1]
        self.assertEqual(take[take.index("--title") + 1], "Fix the crash")

    def test_sweep_continuation_inherits_before_first_reply(self):
        self._ui_session("origin")
        ref = it.attach_or_file("origin", classify_fn=lambda t: "idea")["ref"]
        rows = [{"session_id": "continuation", "engine": "antigravity",
                 "continued_from_session_id": "origin", "last_event_type": "user"}]
        self.assertEqual(it.sweep_rows(rows), 1)
        ticket = it.ticket_for_session("continuation")
        self.assertEqual(ticket["ref"], ref)
        self.assertEqual(ticket["sessions"], ["origin", "continuation"])
        self.assertEqual(it.sweep_rows(rows), 0)
        self.assertEqual(len([c for c in self.calls if c[0] == "add"]), 1)

    def test_sweep_attaches_auto_skipped_child_once_lineage_is_ticketed(self):
        # CCC-231: a reviewer was skipped ("not a UI spawn") before its spawner
        # joined an idea; once the row names a ticketed parent it attaches.
        rows = [{"session_id": "rev", "last_assistant_preview": "done"}]
        it.attach_or_file("rev")
        self.assertTrue(it._auto_skip(it.load_state()["sessions"]["rev"]))
        self._ui_session("spawner")
        ref = it.attach_or_file("spawner", classify_fn=lambda t: "idea")["ref"]
        self.assertEqual(it.sweep_rows(rows), 0)  # no lineage on the row yet
        rows[0]["parent_session_id"] = "spawner"
        self.assertEqual(it.sweep_rows(rows), 1)
        self.assertEqual(it.ticket_for_session("rev")["ref"], ref)
        self.assertEqual(it.sweep_rows(rows), 0)

    def test_sweep_never_reattaches_a_session_moved_to_other(self):
        self._ui_session("spawner")
        it.attach_or_file("spawner", classify_fn=lambda t: "idea")
        it._mutate(lambda d: d["sessions"].__setitem__("kid", {"skip": "other", "at": 1}))
        rows = [{"session_id": "kid", "parent_session_id": "spawner",
                 "last_assistant_preview": "done"}]
        self.assertEqual(it.sweep_rows(rows), 0)
        self.assertIsNone(it.ticket_for_session("kid"))

    def test_flag_off_disables_everything(self):
        self._ui_session("s1")
        it.attach_or_file("s1", classify_fn=lambda t: "idea")
        self.flag = False
        self.assertEqual(it.idea_ticket_rows_map(), {})
        self.assertEqual(it.on_turn_end("s9")["reason"], "disabled")
        self.calls.clear()
        it.on_archive("s1", True)
        self.assertEqual(self.calls, [])

    def test_classify_falls_back_to_idea(self):
        self.assertEqual(it.classify("crash on save", key=""), "idea")

        def boom(req, timeout=None):
            raise OSError("down")
        self.assertEqual(it.classify("crash on save", key="sk-ant-test-XXXX", opener=boom), "idea")

        def answer(choice):
            def opener(req, timeout=None):
                body = json.loads(req.data)
                self.assertIn("kind", body["questions"])
                return io.BytesIO(json.dumps({"answers": {"kind": {"choice": choice}}}).encode())
            return opener
        self.assertEqual(it.classify("crash", key="sk-ant-test-XXXX", opener=answer("small_bug")), "small_bug")
        self.assertEqual(it.classify("crash", key="sk-ant-test-XXXX", opener=answer("bogus")), "idea")


if __name__ == "__main__":
    unittest.main()
