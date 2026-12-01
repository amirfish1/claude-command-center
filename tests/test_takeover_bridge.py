"""Delivery ownership and legacy cutover at CCC's WatchTower boundary."""

import importlib
import json
import tempfile
import types
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from ccc_server import idea_tickets as tickets, takeover_bridge as bridge


class TakeoverBridgeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.calls = []
        self.injects = []
        core = types.SimpleNamespace(
            COMMAND_CENTER_STATE_DIR=Path(self.tmp.name),
            _feature_flag=lambda _name: True,
            _restamp_archive_serve_cache_after_mutation=lambda: None,
            _inject_text_into_session=lambda *a, **kw: self.injects.append(a),
            _log_activity=lambda *a: None,
        )
        self.patches = [mock.patch.object(tickets, "_core", core),
                        mock.patch.object(tickets, "_wt", self.wt),
                        mock.patch.object(bridge, "_available", True)]
        for patch in self.patches:
            patch.start()
        tickets._state_cache.update(key=None, data=None)
        tickets._save_state({
            "sessions": {"session-a": {"ref": "DEMO-1"}},
            "tickets": {"DEMO-1": {"sessions": ["session-a"], "queue": "DEMO",
                                     "closed": False}}, "pending": {}})
        self.response = {"schema_version": 1, "ok": True, "supervision_id": "sup-a",
                         "generation": 1, "ticket": "DEMO-1",
                         "session": {"session_id": "session-a"},
                         "state": "pending_delivery", "delivery_state": "pending"}

    def tearDown(self):
        for patch in reversed(self.patches):
            patch.stop()
        tickets._state_cache.update(key=None, data=None)
        self.tmp.cleanup()

    def wt(self, args, **_kwargs):
        self.calls.append(args)
        if args[0] == "answer":
            return 0, "accepted"
        if args == ["takeover", "status", "--json"]:
            return 0, json.dumps({"supervisions": [self.response]})
        return 0, json.dumps(self.response)

    def handoff(self):
        return tickets.load_state()["tickets"]["DEMO-1"]["handoff"]

    def test_handoff_records_owner_before_call_and_never_injects(self):
        original = self.wt

        def check(args, **kw):
            self.assertEqual(self.handoff()["owner"], "watchtower")
            return original(args, **kw)

        with mock.patch.object(tickets, "_wt", check):
            result = tickets.handoff("session-a")
        self.assertTrue(result["ok"])
        self.assertEqual(self.calls, [["takeover", "session-a", "--ticket", "DEMO-1", "--json"]])
        self.assertEqual(self.handoff()["delivery_state"], "pending")
        self.assertEqual(self.injects, [])

    def test_display_ref_uses_bare_id_in_watchtower_and_keeps_the_local_key(self):
        ref = "DEMO-1:old-title"

        def use_display_ref(data):
            data["tickets"][ref] = data["tickets"].pop("DEMO-1")
            data["sessions"]["session-a"]["ref"] = ref

        tickets._mutate(use_display_ref)
        with mock.patch.object(tickets, "_wt", return_value=(1, '{"error":"ticket not found"}')):
            self.assertFalse(tickets.handoff("session-a")["ok"])
        bridge.sync_once({})
        self.assertEqual(self.calls[-1], ["takeover", "session-a", "--ticket", "DEMO-1", "--json"])
        state = tickets.load_state()
        self.assertEqual(state["sessions"]["session-a"]["ref"], ref)
        self.assertEqual(state["tickets"][ref]["handoff"]["supervision_id"], "sup-a")

        self.response.update(state="needs_input", question="Choose a folder")
        bridge.sync_once({"session-a": self.response})
        self.assertEqual(tickets.load_state()["tickets"][ref]["handoff"]["state"], "blocked")
        self.response.update(state="cancelled")
        self.assertTrue(tickets.takeback("session-a")["ok"])
        self.assertEqual(tickets.load_state()["tickets"][ref]["handoff"]["state"], "taken_back")
        self.assertNotIn("DEMO-1", tickets.load_state()["tickets"])
        self.assertEqual(self.injects, [])

    def test_failed_adoption_stays_fenced_and_retries_idempotently(self):
        with mock.patch.object(tickets, "_wt", return_value=(-1, "connection lost")):
            self.assertFalse(tickets.handoff("session-a")["ok"])
        self.assertEqual(self.handoff()["owner"], "watchtower")
        self.assertTrue(self.handoff()["adoption_pending"])
        bridge.sync_once()
        self.assertEqual(self.handoff()["supervision_id"], "sup-a")
        self.assertFalse(self.handoff()["adoption_pending"])
        self.assertEqual(self.injects, [])

    def test_repeated_failed_adoption_retries_without_rewriting_or_restamping(self):
        with mock.patch.object(tickets, "_wt", return_value=(-1, "connection lost")):
            self.assertFalse(tickets.handoff("session-a")["ok"])
            with mock.patch.object(tickets, "_save_state") as save, \
                    mock.patch.object(tickets, "_restamp_rows") as restamp:
                bridge.sync_once()
        save.assert_not_called()
        restamp.assert_not_called()
        self.assertTrue(self.handoff()["adoption_pending"])

    def test_answer_has_one_delivery_owner(self):
        tickets.handoff("session-a")
        self.calls.clear()
        self.assertTrue(tickets.answer("session-a", "Proceed")["ok"])
        self.assertEqual(self.calls, [["answer", "DEMO-1", "Proceed"]])
        self.assertEqual(self.injects, [])

    def test_engine_independent_adoption_reaches_watchtower(self):
        for sid in ("devincli-example", "kimi-example", "cursor-example"):
            self.response["session"] = {"session_id": sid}
            with tickets.handoff_effect_lock("DEMO-1"):
                result = bridge.adopt(sid, "DEMO-1")
            self.assertTrue(result["ok"])
            self.assertEqual(self.calls[-1][:3], ["takeover", sid, "--ticket"])
        self.assertEqual(self.injects, [])

    def test_former_engine_rejection_recovers_through_adoption(self):
        tickets._set_handoff("DEMO-1", owner="watchtower", session="devincli-example",
                             state="unsupported", adoption_pending=False)
        self.response["session"] = {"session_id": "devincli-example"}
        bridge.sync_once()
        self.assertEqual(self.handoff()["state"], "running")
        self.assertFalse(self.handoff()["adoption_pending"])
        self.assertEqual(self.calls[0][:3], ["takeover", "devincli-example", "--ticket"])
        self.assertEqual(self.injects, [])

    def test_legacy_import_preserves_budget_and_is_fenced_before_call(self):
        tickets._set_handoff("DEMO-1", state="blocked", session="session-a",
                             at=100, nudges=2, nudged_at=200, question="Approve?", auto=True)
        bridge.sync_once()
        args = self.calls[0]
        self.assertIn("--legacy-json", args)
        legacy = json.loads(args[args.index("--legacy-json") + 1])
        self.assertTrue(legacy["owner_fenced"])
        self.assertEqual((legacy["enrolled_at"], legacy["reminders"], legacy["state"]),
                         (100, 2, "needs_input"))
        self.assertEqual(legacy["next_deadline"], 200 + tickets.HANDOFF_STALL_S)
        self.assertTrue(legacy["migration_id"])
        self.assertEqual(legacy["reason"], "Approve?")
        self.assertEqual(self.handoff()["owner"], "watchtower")
        self.assertEqual(self.injects, [])

    def test_automatic_enrollment_is_mirrored_without_existing_handoff(self):
        bridge.sync_once({"session-a": self.response})
        self.assertEqual(self.handoff()["supervision_id"], "sup-a")
        self.assertTrue(self.handoff()["auto"])
        self.assertEqual(self.calls, [])

    def test_unchanged_sync_preserves_state_file_and_archive_snapshot(self):
        bridge.sync_once({"session-a": self.response})
        before = tickets._state_path().read_bytes()
        with mock.patch.object(tickets, "_save_state", wraps=tickets._save_state) as save, \
                mock.patch.object(tickets, "_restamp_rows") as restamp:
            bridge.sync_once({"session-a": self.response})
        save.assert_not_called()
        restamp.assert_not_called()
        self.assertEqual(tickets._state_path().read_bytes(), before)

    def test_changed_sync_persists_and_restamps_once(self):
        bridge.sync_once({"session-a": self.response})
        updated = {**self.response, "state": "needs_input", "question": "Choose a folder"}
        with mock.patch.object(tickets, "_save_state", wraps=tickets._save_state) as save, \
                mock.patch.object(tickets, "_restamp_rows") as restamp:
            bridge.sync_once({"session-a": updated})
        self.assertEqual(self.handoff()["question"], "Choose a folder")
        self.assertEqual(self.handoff()["state"], "blocked")
        save.assert_called_once()
        restamp.assert_called_once()

    def test_completed_mirror_closes_atomically_and_repeated_sync_is_quiet(self):
        bridge.sync_once({"session-a": self.response})
        completed = {**self.response, "state": "completed"}
        with mock.patch.object(tickets, "_save_state", wraps=tickets._save_state) as save, \
                mock.patch.object(tickets, "_restamp_rows") as restamp:
            bridge.sync_once({"session-a": completed})
        saved = save.call_args.args[0]["tickets"]["DEMO-1"]
        self.assertTrue(saved["closed"])
        self.assertEqual(saved["handoff"]["state"], "closed")
        save.assert_called_once()
        restamp.assert_called_once()
        with mock.patch.object(tickets, "_save_state") as save, \
                mock.patch.object(tickets, "_restamp_rows") as restamp:
            bridge.sync_once({"session-a": completed})
        save.assert_not_called()
        restamp.assert_not_called()

    def test_noop_handoff_update_still_observes_external_state_changes(self):
        tickets._set_handoff("DEMO-1", state="waiting", question="Choose a folder")
        data = json.loads(tickets._state_path().read_text())
        data["tickets"]["DEMO-1"]["handoff"]["question"] = "Choose a repository instead"
        data["tickets"]["DEMO-1"]["external_field"] = "preserve"
        tickets._state_path().write_text(json.dumps(data))
        tickets._set_handoff("DEMO-1", state="waiting", question="Choose a folder")
        result = tickets.load_state()["tickets"]["DEMO-1"]
        self.assertEqual(result["handoff"]["question"], "Choose a folder")
        self.assertEqual(result["external_field"], "preserve")

    def test_sync_observes_state_changed_while_waiting_for_effect_lock(self):
        bridge.sync_once({"session-a": self.response})
        original_lock = tickets.handoff_effect_lock

        @contextmanager
        def external_update(ref):
            with original_lock(ref):
                data = json.loads(tickets._state_path().read_text())
                data["tickets"][ref]["handoff"]["question"] = "External question"
                data["tickets"][ref]["external_field"] = "preserve"
                tickets._state_path().write_text(json.dumps(data))
                yield

        # A missing remote status leaves the fresh local question intact.
        with mock.patch.object(tickets, "handoff_effect_lock", external_update):
            bridge.sync_once({})
        self.assertEqual(self.handoff()["question"], "External question")
        self.assertEqual(tickets.load_state()["tickets"]["DEMO-1"]["external_field"], "preserve")

    def test_legacy_takeback_imports_cancellation_suppression(self):
        tickets._set_handoff("DEMO-1", state="taken_back", session="session-a", at=100)
        self.response.update(state="cancelled")
        bridge.sync_once()
        args = self.calls[0]
        legacy = json.loads(args[args.index("--legacy-json") + 1])
        self.assertEqual(legacy["state"], "cancelled")
        self.assertEqual(self.handoff()["state"], "taken_back")

    def test_takeback_uses_watchtower_cancel(self):
        tickets.handoff("session-a")
        self.response.update(state="cancelled")
        self.assertTrue(tickets.takeback("session-a")["ok"])
        self.assertEqual(self.calls[-1], ["takeover", "cancel", "session-a", "--json"])
        self.assertEqual(self.handoff()["state"], "taken_back")

    def test_takeback_from_continuation_cancels_canonical_binding(self):
        tickets.handoff("session-a")
        tickets._attach("session-b", "DEMO-1", "continued", "session-a")
        tickets._set_handoff("DEMO-1", session="session-b", adoption_pending=True,
                             state="waiting", sync_error="failed adoption")
        self.response.update(state="cancelled", generation=2)
        self.calls.clear()
        self.assertTrue(tickets.takeback("session-b")["ok"])
        self.assertEqual(self.calls, [["takeover", "status", "--json"],
                                     ["takeover", "cancel", "session-a", "--json"]])
        self.assertEqual(self.handoff()["session"], "session-a")
        self.assertFalse(self.handoff()["adoption_pending"])
        self.assertEqual(self.handoff()["sync_error"], "")
        self.assertEqual(self.handoff()["state"], "taken_back")
        bridge.sync_once({"session-a": {**self.response, "ok": True}})
        self.assertEqual(len(self.calls), 2)  # no adoption, retry or delivery
        self.assertEqual(self.injects, [])

    def test_takeback_does_not_cancel_another_tickets_binding(self):
        tickets.handoff("session-a")
        self.response["ticket"] = "DEMO-2"
        self.calls.clear()
        self.assertFalse(tickets.takeback("session-a")["ok"])
        self.assertEqual(self.calls, [["takeover", "status", "--json"]])
        self.assertEqual(self.handoff()["state"], "running")

    def test_takeback_status_failure_does_not_guess_from_local_state(self):
        tickets.handoff("session-a")
        with mock.patch.object(tickets, "_wt", return_value=(1, "unavailable")) as call:
            self.assertFalse(tickets.takeback("session-a")["ok"])
        call.assert_called_once_with(["takeover", "status", "--json"])
        self.assertEqual(self.handoff()["state"], "running")

    def test_takeback_rejects_ambiguous_binding_without_cancelling(self):
        tickets.handoff("session-a")
        snapshot = {"supervisions": [self.response, {**self.response,
                    "session": {"session_id": "session-b"}}]}
        with mock.patch.object(tickets, "_wt", return_value=(0, json.dumps(snapshot))) as call:
            self.assertFalse(tickets.takeback("session-a")["ok"])
        call.assert_called_once_with(["takeover", "status", "--json"])
        self.assertEqual(self.handoff()["state"], "running")

    def test_sync_recovers_cancelled_canonical_session_before_adoption_retry(self):
        tickets.handoff("session-a")
        tickets._set_handoff("DEMO-1", session="session-b", adoption_pending=True,
                             state="waiting", sync_error="failed adoption", auto=True)
        self.response.update(state="cancelled", generation=2)
        self.calls.clear()
        bridge.sync_once({"session-a": {**self.response, "ok": True}})
        self.assertEqual(self.calls, [])
        self.assertEqual(self.handoff()["session"], "session-a")
        self.assertEqual(self.handoff()["state"], "taken_back")
        self.assertFalse(self.handoff()["adoption_pending"])
        self.assertEqual(self.injects, [])

    def test_watchtower_mode_list_projection_has_no_effects(self):
        # No rows: nothing to close, and no CCC-side handoff watchdog.
        # Closed-ticket refresh is a separate background job, not supervision.
        with mock.patch.object(tickets, "_tick_closed_sync"):
            self.assertEqual(tickets.autopilot_rows([], now=1000), 0)
        self.assertEqual(self.calls, [])

    def test_publisher_reuses_native_identity_and_only_linked_work(self):
        def use_display_ref(data):
            ref = "DEMO-1:fix-save"
            data["tickets"][ref] = data["tickets"].pop("DEMO-1")
            data["tickets"][ref]["title"] = "Fix save"
            data["sessions"]["session-a"]["ref"] = ref

        tickets._mutate(use_display_ref)
        native = {"schema_version": 1, "session_id": "session-a", "engine": "codex",
                  "repo_path": "/tmp/demo"}
        self.response = native
        bridge.publish_candidates()
        self.assertEqual(self.calls[0], ["takeover", "observe", "session-a", "--json"])
        publish = self.calls[1]
        payload = json.loads(publish[publish.index("--candidates-json") + 1])
        candidate = payload["scopes"][0]["candidates"][0]
        self.assertEqual((candidate["session_id"], candidate["ticket"]), ("session-a", "DEMO-1"))
        self.assertTrue(payload["delegation_fenced"])
        self.calls.clear()
        bridge.publish_candidates()
        self.assertEqual(self.calls, [])  # unchanged publication has no CLI work

    def test_disabling_feature_withdraws_automatic_candidates(self):
        bridge.publish_candidates(enabled=False)
        args = self.calls[-1]
        payload = json.loads(args[args.index("--candidates-json") + 1])
        self.assertFalse(payload["enabled"])
        self.assertEqual(payload["scopes"], [])

    def test_publisher_accepts_engine_from_registered_observation_adapter(self):
        tickets._mutate(lambda d: d["tickets"]["DEMO-1"].update(title="Finish existing work"))
        self.response = {"schema_version": 1, "session_id": "session-a",
                         "engine": "custom-engine", "repo_path": "/tmp/demo"}
        bridge.publish_candidates()
        publish = self.calls[-1]
        payload = json.loads(publish[publish.index("--candidates-json") + 1])
        self.assertEqual(payload["scopes"][0]["candidates"][0]["engine"], "custom-engine")


if __name__ == "__main__":
    unittest.main()
