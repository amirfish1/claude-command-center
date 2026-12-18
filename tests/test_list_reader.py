"""List reader inside the conv-reader child (CCC-679)."""

import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest import mock

from ccc_server import archive_store, conv_reader, list_reader


class _FakeSrv:
    def __init__(self):
        self.calls = []
        self._ACP_SESSION_STATE = {"claude": {"old": {"attached": True}}}
        self.ARCHIVED_CONVERSATIONS_FILE = "/nonexistent/a"
        self.TRASHED_CONVERSATIONS_FILE = "/nonexistent/t"
        self.SESSION_LANE_OVERRIDES_FILE = "/nonexistent/l"

    def _clear_archive_serve_cache(self):
        self.calls.append(("clear",))

    def _restamp_archive_serve_cache_after_mutation(self, archived_set=None, trashed_set=None,
                                                    mutated_sids=None):
        self.calls.append(("restamp", archived_set, trashed_set, mutated_sids))

    def _archive_list_warm(self, cache_options, window, stale_ok, **kwargs):
        self.calls.append(("warm", cache_options, window, stale_ok, kwargs))

    def _archive_list_warm_initial(self, cache_options, window):
        self.calls.append(("warm_initial", cache_options, window))


class ListReaderOpsTest(unittest.TestCase):
    def setUp(self):
        self.saved = dict(list_reader._state)
        self.srv = _FakeSrv()
        list_reader._state.update(server=self.srv, loaded=True, acp=False, mutations=0,
                                  sidecars=None, stamps={}, reloading=False, checked=0.0,
                                  warms=0, warm_ms=None, errors=0, windows={},
                                  warming=False, warm_again=False, busy=[])

    def tearDown(self):
        list_reader._state.clear()
        list_reader._state.update(self.saved)

    def test_not_ready_until_acp_push(self):
        self.assertFalse(list_reader.ready())
        reply = list_reader.handle_op({"op": "list_acp", "state": {"claude": {"s1": {"attached": True}}}})
        self.assertEqual(reply, {"ok": True})
        self.assertTrue(list_reader.ready())
        self.assertEqual(self.srv._ACP_SESSION_STATE, {"claude": {"s1": {"attached": True}}})

    def test_mutation_forwards_sets(self):
        with mock.patch.object(list_reader, "_warm_after_mutation") as warm:
            list_reader.handle_op({"op": "list_mutation", "kind": "restamp",
                                   "archived": ["a"], "trashed": None, "sids": ["a", "b"]})
            list_reader.handle_op({"op": "list_mutation", "kind": "clear"})
        self.assertEqual(self.srv.calls, [("restamp", {"a"}, None, {"a", "b"}), ("clear",)])
        self.assertEqual(list_reader.status()["mutations"], 2)
        self.assertEqual(warm.call_count, 2)

    def test_mutation_rewarms_discarded_bodies(self):
        # CCC-691: a restamp drops the prebuilt bodies; without a rewarm the
        # next page load rebuilt the full body on the request path.
        list_reader._state["windows"] = {}
        list_reader.handle_op({"op": "list_mutation", "kind": "restamp", "sids": ["a"]})
        for thread in threading.enumerate():
            if thread.name == "list-reader-warm":
                thread.join(5)
        self.assertEqual(self.srv.calls, [("restamp", None, None, {"a"}),
                                          ("warm", {}, "1d", True, {})])
        self.assertFalse(list_reader._state["warming"])

    def test_mutation_during_reload_leaves_warm_to_reload(self):
        list_reader._state["reloading"] = True
        with mock.patch.object(list_reader.threading, "Thread") as thread:
            list_reader._warm_after_mutation()
        thread.assert_not_called()

    def test_mutations_during_warm_coalesce_into_one_more_pass(self):
        list_reader._state["windows"] = {}
        self.assertTrue(list_reader._claim_warm())
        with mock.patch.object(list_reader.threading, "Thread") as thread:
            list_reader._warm_after_mutation()
            list_reader._warm_after_mutation()
        thread.assert_not_called()
        list_reader._warm_until_settled()
        self.assertEqual([c[0] for c in self.srv.calls], ["warm", "warm"])
        self.assertFalse(list_reader._state["warming"])
        self.assertFalse(list_reader._state["warm_again"])

    def test_busy_overlap_attributes_reload_and_warm(self):
        list_reader._state["busy"] = [["reload", 100.0, 101.0], ["warm", 101.0, None],
                                      ["warm", 50.0, 51.0]]
        # A 1.5 s request from 100.0 to 101.5: all of the reload, half the warm.
        self.assertEqual(list_reader.busy_overlap(1500, now=101.5),
                         {"busy_reload_ms": 1000.0, "busy_warm_ms": 500.0})
        # Later, only the still-running warm counts; finished spans do not.
        self.assertEqual(list_reader.busy_overlap(100, now=200.0), {"busy_warm_ms": 100.0})
        list_reader._state["busy"][1][2] = 102.0
        self.assertEqual(list_reader.busy_overlap(100, now=200.0), {})

    def test_reload_records_busy_span(self):
        list_reader._state["reloading"] = True
        with mock.patch.object(list_reader, "_reload"):
            list_reader._reload_in_background()
        kinds = [span[0] for span in list_reader._state["busy"]]
        self.assertEqual(kinds, ["reload", "warm"])
        self.assertTrue(all(span[2] is not None for span in list_reader._state["busy"]))

    def test_reload_resumes_when_saved_read_exits(self):
        waiting, resumed = threading.Event(), threading.Event()
        wait = list_reader._read_idle.wait

        def observed_wait(timeout):
            waiting.set()
            return wait(timeout)

        def reload_checkpoint():
            list_reader._yield_to_saved_reads()
            resumed.set()

        with mock.patch.object(list_reader, "_READ_DEFERRAL_S", 5.0), \
                mock.patch.object(list_reader._read_idle, "wait", side_effect=observed_wait):
            with list_reader.saved_read(True):
                background = threading.Thread(target=reload_checkpoint)
                background.start()
                self.assertTrue(waiting.wait(2))
                self.assertFalse(resumed.is_set())
            self.assertTrue(resumed.wait(2))
            background.join(2)

    def test_overlapping_saved_reads_do_not_extend_the_deadline(self):
        with list_reader.saved_read(True):
            deadline = list_reader._read_deadline
            with list_reader.saved_read(True):
                self.assertEqual(list_reader._read_deadline, deadline)
                with mock.patch.object(list_reader.time, "monotonic", return_value=deadline), \
                        mock.patch.object(list_reader._read_idle, "wait") as wait:
                    list_reader._yield_to_saved_reads()
                wait.assert_not_called()

    def test_rebuilding_has_no_gap_between_reload_and_warm(self):
        # CCC-691: stale bodies are served only while rebuilding() is true;
        # the warm must be claimed before "reloading" clears.
        seen = []
        list_reader._state["reloading"] = True
        with mock.patch.object(list_reader, "_reload"), \
                mock.patch.object(list_reader, "_warm_bodies",
                                  side_effect=lambda: seen.append(list_reader.rebuilding())):
            list_reader._reload_in_background()
        self.assertEqual(seen, [True])
        self.assertFalse(list_reader.rebuilding())

    def test_stale_ok_overlay_only_for_prebuilt_bodies_and_starts_a_warm(self):
        list_reader._state["windows"] = {}
        with mock.patch.object(list_reader.threading, "Thread") as thread:
            self.assertTrue(list_reader.stale_ok("overlay", ("k", "1d", True)))
            self.assertFalse(list_reader.stale_ok("overlay", ("k", "7d", True)))
            list_reader.note_window("7d", layouts=True)
            self.assertFalse(list_reader.stale_ok("overlay", ("k", "7d", True)))
            # Second call while the first warm is claimed coalesces.
            self.assertTrue(list_reader.stale_ok("overlay", ("k:layouts", "7d", True)))
        self.assertEqual(thread.call_count, 1)
        self.assertTrue(list_reader._state["warm_again"])
        # The claimed warm counts as rebuilding.
        self.assertTrue(list_reader.stale_ok("rebuilding", ("k", "1d", True)))

    def test_stale_ok_inputs_follows_the_overlay_rule(self):
        # CCC-704: a new snapshot/context may serve the previous body only
        # for prebuilt windows, and always starts the warm that replaces it.
        list_reader._state["windows"] = {}
        with mock.patch.object(list_reader.threading, "Thread") as thread:
            self.assertFalse(list_reader.stale_ok("inputs", ("k", "8h", True)))
            self.assertEqual(thread.call_count, 0)
            list_reader.note_window("7d", layouts=True)
            self.assertTrue(list_reader.stale_ok("inputs", ("k:layouts", "7d", True)))
        self.assertEqual(thread.call_count, 1)
        self.assertTrue(list_reader.rebuilding())

    def test_layouts_7d_read_warms_the_layouts_body(self):
        # CCC-691: the browser's 7d read asks for row layouts, a separate body
        # from the plain 7d one CCC-690 warmed.
        list_reader._state["windows"] = {}
        list_reader.note_window("7d", now=1000.0, layouts=True)
        self.assertEqual(list_reader.warm_windows(now=1001.0), ("1d", list_reader.LAYOUTS))
        list_reader.note_window("7d", layouts=True)
        list_reader._warm_bodies()
        self.assertEqual(self.srv.calls, [("warm", {}, "1d", True, {}),
                                          ("warm", {}, "7d", True, {"scoped_layouts": True})])

    def test_initial_read_warms_the_preview(self):
        # CCC-742: a page load paints a newest-rows preview first; it was
        # projected and compressed again on every read.
        list_reader._state["windows"] = {}
        list_reader.note_window("7d", now=1000.0, initial=True)
        list_reader.note_window("1d", now=1000.0, initial=True)
        list_reader.note_window("bogus", now=1000.0, initial=True)
        self.assertEqual(list_reader.warm_windows(now=1001.0), ("1d", "1d+initial", "7d+initial"))
        self.assertEqual(list_reader.warm_windows(now=1000.0 + list_reader.RECENT_WINDOW_S + 1), ("1d",))
        list_reader._state["windows"] = {}
        list_reader.note_window("7d", initial=True)
        list_reader._warm_bodies()
        self.assertEqual(self.srv.calls, [("warm", {}, "1d", True, {}), ("warm_initial", {}, "7d")])

    def test_history_layer_all_read_warms_only_what_it_reads(self):
        # CCC-745: the page's All reads carry history_layer=1 and never use
        # the prebuilt plain All body; warming it cost ~3 s CPU per warm.
        # Their newest-rows preview is warmed (as the indexed preview).
        list_reader._state["windows"] = {}
        list_reader.note_window("all", now=1000.0, layouts=True, history_layer=True)
        list_reader.note_window("all", now=1000.0, initial=True)
        self.assertEqual(list_reader.warm_windows(now=1001.0), ("1d", "all+initial"))
        list_reader.note_window("all", now=1000.0)
        self.assertEqual(list_reader.warm_windows(now=1001.0), ("1d", "all", "all+initial"))

    def test_setup_uses_the_short_thread_switch_interval(self):
        # CCC-742: reads overlapping this child's warm waited 5 ms per GIL
        # release at Python's default interval.
        import types
        from ccc_server import archive_store, list_lineage
        srv = types.SimpleNamespace(_tune_thread_switch_interval=mock.Mock(),
                                    record_diag=lambda *a, **k: None)
        with mock.patch.object(archive_store, "_connect", archive_store._connect), \
                mock.patch.dict(os.environ, {"CCC_EPHEMERAL": "1"}), \
                mock.patch.object(list_lineage, "start"), \
                mock.patch.object(list_reader, "_provisional_acp"), \
                mock.patch.object(list_reader, "_reload"), \
                mock.patch.object(list_reader, "_reload_in_background"), \
                mock.patch.object(list_reader.threading, "Thread"):
            list_reader.setup(srv)
        srv._tune_thread_switch_interval.assert_called_once_with()

    def _setup_with_first_load(self, first_load):
        import types
        from ccc_server import list_lineage
        srv = types.SimpleNamespace(_tune_thread_switch_interval=mock.Mock(),
                                    record_diag=lambda *a, **k: None)
        threads = []
        with mock.patch.object(archive_store, "_connect", archive_store._connect), \
                mock.patch.dict(os.environ, {"CCC_EPHEMERAL": "1"}), \
                mock.patch.object(list_lineage, "start"), \
                mock.patch.object(list_reader, "_provisional_acp"), \
                mock.patch.object(list_reader, "_reload", side_effect=first_load), \
                mock.patch.object(list_reader.threading, "Thread",
                                  side_effect=lambda **kw: threads.append(kw) or mock.Mock()), \
                mock.patch("builtins.print"):
            list_reader.setup(srv)
        return threads

    def test_locked_store_at_start_up_keeps_retrying(self):
        # CCC-929: one 'database is locked' during a dashboard restart left
        # the child declining every list read for 32 minutes.
        import sqlite3
        list_reader._state["loaded"] = False
        list_reader._hydrated.clear()
        threads = self._setup_with_first_load(sqlite3.OperationalError("database is locked"))
        self.assertEqual([t["name"] for t in threads], ["list-reader-recover"])
        # Busy store: serve() keeps waiting so the previous child answers.
        self.assertFalse(list_reader._hydrated.is_set())

        attempts = []

        def reload(hydrate=True, **_):
            attempts.append(hydrate)
            if len(attempts) < 3:
                raise sqlite3.OperationalError("database is locked")
            list_reader._state["loaded"] = True

        with mock.patch.object(list_reader, "_reload", side_effect=reload), \
                mock.patch.object(list_reader.time, "sleep") as sleep, \
                mock.patch.object(list_reader, "_reload_in_background") as hydrate, \
                mock.patch("builtins.print"):
            list_reader._recover_first_load()
        self.assertEqual(attempts, [False, False, False])
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [0.5, 1.0, 2.0])
        hydrate.assert_called_once_with()
        self.assertTrue(list_reader._state["reloading"])
        list_reader._state["acp"] = True
        self.assertTrue(list_reader.ready())

    def test_missing_store_binds_at_once_and_recovers_later(self):
        list_reader._state["loaded"] = False
        list_reader._hydrated.clear()
        threads = self._setup_with_first_load(RuntimeError("archive store has no compatible entries"))
        self.assertEqual([t["name"] for t in threads], ["list-reader-recover"])
        self.assertTrue(list_reader._hydrated.is_set())

    def test_recovery_backoff_is_capped(self):
        calls = []

        def reload(hydrate=True, **_):
            calls.append(1)
            if len(calls) < 9:
                raise RuntimeError("archive store has no compatible entries")

        with mock.patch.object(list_reader, "_reload", side_effect=reload), \
                mock.patch.object(list_reader.time, "sleep") as sleep, \
                mock.patch.object(list_reader, "_reload_in_background"), \
                mock.patch("builtins.print") as printed:
            list_reader._recover_first_load()
        delays = [c.args[0] for c in sleep.call_args_list]
        self.assertEqual(max(delays), list_reader.FIRST_LOAD_RETRY_MAX_S)
        # One log line for the repeated error, one for the recovery.
        self.assertEqual(printed.call_count, 2)

    def test_unknown_op_and_bad_acp(self):
        self.assertEqual(list_reader.handle_op({"op": "list_nope"}), {"ok": False})
        self.assertEqual(list_reader.handle_op({"op": "list_acp", "state": []}), {"ok": False})

    def test_sync_reloads_on_newer_publication(self):
        list_reader._state["stamps"] = {"k": 10.0}
        started = threading.Event()
        with mock.patch.object(list_reader, "_store_stamps", return_value={"k": 11.0}), \
                mock.patch.object(list_reader, "_reload", side_effect=lambda *a, **k: started.set()):
            list_reader.sync(now=100.0)
            self.assertTrue(started.wait(5))
        self.assertEqual([c for c in self.srv.calls if c[0] != "warm"], [])  # no restamp

    def test_background_sync_reloads_without_a_read(self):
        # CCC-730: an idle child reloaded only inside the next browser read
        # (a phone boot), which then shared the GIL with reload + warm.
        list_reader._state.update(stamps={"k": 10.0}, last_read=None, sync_thread=None,
                                  reload_triggers={"read": 0, "background": 0})
        started, stop = threading.Event(), threading.Event()
        with mock.patch.object(list_reader, "_store_stamps", return_value={"k": 11.0}), \
                mock.patch.object(list_reader, "_reload_in_background",
                                  side_effect=lambda keys: started.set()):
            thread = list_reader.start_background_sync(interval_s=0.01, stop=stop)
            try:
                self.assertTrue(started.wait(5))
                # A second start is a no-op while the first thread lives.
                self.assertIsNone(list_reader.start_background_sync(interval_s=0.01, stop=stop))
            finally:
                stop.set()
                thread.join(5)
        self.assertEqual(list_reader.status()["reload_triggers"], {"read": 0, "background": 1})
        self.assertTrue(list_reader.status()["background_sync"])

    def test_background_sync_idles_without_recent_reads(self):
        now = time.monotonic()
        list_reader._state.update(last_read=now - list_reader.RECENT_WINDOW_S - 1, sync_thread=None)
        stop = threading.Event()
        with mock.patch.object(list_reader, "sync") as sync:
            thread = list_reader.start_background_sync(interval_s=0.01, stop=stop)
            time.sleep(0.1)
            stop.set()
            thread.join(5)
        sync.assert_not_called()
        self.assertFalse(list_reader._recently_read(now))

    def test_served_read_counts_as_recent_but_declined_does_not(self):
        list_reader._state.update(last_read=None, served=0, declined=0)
        list_reader.note_served(declined=True)
        self.assertIsNone(list_reader._state["last_read"])
        list_reader.note_served()
        self.assertTrue(list_reader._recently_read(time.monotonic()))

    def test_reload_warms_page_load_body(self):
        # CCC-686: a full 1d read after each publication rebuilt the body on
        # the request path; the background reload now prebuilds it.
        list_reader._state["reloading"] = True
        with mock.patch.object(list_reader, "_reload"):
            list_reader._reload_in_background()
        self.assertEqual(self.srv.calls, [("warm", {}, "1d", True, {})])
        self.assertFalse(list_reader._state["reloading"])
        self.assertEqual(list_reader.status()["warms"], 1)

    def test_reload_warms_recently_read_windows(self):
        # CCC-690: a 7d sidebar rebuilt its full body on every page load
        # after a publication; windows read in the last day are prebuilt too.
        list_reader._state["windows"] = {}
        list_reader.note_window("7d", now=1000.0)
        list_reader.note_window("bogus", now=1000.0)
        list_reader.note_window("1d", now=1000.0)  # always warmed anyway
        self.assertEqual(list_reader.warm_windows(now=1001.0), ("1d", "7d"))
        self.assertEqual(list_reader.warm_windows(
            now=1000.0 + list_reader.RECENT_WINDOW_S + 1), ("1d",))
        list_reader._state["reloading"] = True
        with mock.patch.object(list_reader, "_reload"), \
                mock.patch.object(list_reader, "warm_windows", return_value=("1d", "7d")):
            list_reader._reload_in_background()
        self.assertEqual(self.srv.calls, [("warm", {}, "1d", True, {}), ("warm", {}, "7d", True, {})])

    def test_hydrated_reload_loads_stored_titles_first(self):
        # CCC-746: without stored titles every titled All row differed from
        # the history basis. Only the background (hydrated) reload pays the scan.
        self.srv._ARCHIVE_RESPONSE_CACHE_FILE = "/nonexistent/archive"
        list_reader._state["loaded"] = False
        observed = []
        for hydrate, expected in ((False, 0), (True, 1)):
            observed.clear()
            with mock.patch.object(list_reader, "_store_stamps", return_value={"k": 1.0}), \
                    mock.patch.object(list_reader, "_refresh_titles",
                                      side_effect=lambda: observed.append("titles")) as refresh, \
                    mock.patch.object(archive_store, "load",
                                      side_effect=lambda *a, **k: observed.append("rows")) as load:
                with self.assertRaises(RuntimeError):
                    list_reader._reload(hydrate=hydrate)
            self.assertEqual(refresh.call_count, expected)
            self.assertEqual(observed, ["titles"] * expected + ["rows"])
            load.assert_called_once_with("/nonexistent/archive", key="k", hot=True,
                                         include_signature_maps=False, retain_hot_tokens=True,
                                         checkpoint=list_reader._yield_to_saved_reads if hydrate else None)

    def test_mixed_store_versions_reload_only_new_publications(self):
        self.srv._ARCHIVE_RESPONSE_CACHE_SCHEMA_VERSION = 20
        self.srv._ARCHIVE_RESPONSE_CACHE_BUILD_ID = "20"
        now = time.time()
        with tempfile.TemporaryDirectory() as directory:
            self.srv._ARCHIVE_RESPONSE_CACHE_FILE = Path(directory) / "archive.json"

            def save(key, version, stamp, sid):
                archive_store.save(self.srv._ARCHIVE_RESPONSE_CACHE_FILE, {
                    "schema_version": version, "build_id": str(version),
                    "entries": {key: {"cached_at": stamp, "conversations": [
                        {"session_id": sid, "mtime": stamp, "turn_driver": "owner"}
                    ]}},
                }, complete=True)

            save("legacy", 19, now, "old")
            save("base", 20, now + 1, "first")
            list_reader._state.update(loaded=False, reloads=0)
            with mock.patch.object(list_reader, "_publish_snapshot_entry", return_value=True) as publish, \
                    mock.patch.object(list_reader, "_refresh_titles"):
                list_reader._reload(hydrate=False)
                entries = {call.args[1]: call.args[2] for call in publish.call_args_list}
                self.assertEqual(entries["legacy"]["cached_at"], 0)
                self.assertEqual(entries["base"]["cached_at"], now + 1)
                self.assertEqual(entries["base"]["conversations"][0]["turn_driver"], "owner")
                self.assertEqual(list_reader._state["stamps"], {"legacy": now, "base": now + 1})

                with mock.patch.object(list_reader.threading, "Thread") as thread:
                    list_reader.sync(now=100.0)
                    thread.assert_not_called()
                    save("base", 20, now + 2, "second")
                    list_reader.sync(now=102.0)
                    keys, = thread.call_args.kwargs["args"]
                self.assertEqual(keys, ["base"])

                publish.reset_mock()
                with mock.patch.object(archive_store, "load", wraps=archive_store.load) as load:
                    list_reader._reload_in_background(keys)
                self.assertEqual([call.kwargs["key"] for call in load.call_args_list], ["base"])
                publish.assert_called_once()
                self.assertEqual(publish.call_args.args[2]["conversations"][0]["session_id"], "second")
                with mock.patch.object(list_reader.threading, "Thread") as thread:
                    list_reader.sync(now=104.0)
                    thread.assert_not_called()

    def test_first_load_recovers_after_a_real_store_lock(self):
        # CCC-929: a real 'database is locked' from the store, then recovery
        # once the writer lets go, through the real _reload.
        import sqlite3
        self.srv._ARCHIVE_RESPONSE_CACHE_SCHEMA_VERSION = 20
        self.srv._ARCHIVE_RESPONSE_CACHE_BUILD_ID = "20"
        with tempfile.TemporaryDirectory() as directory:
            cache = self.srv._ARCHIVE_RESPONSE_CACHE_FILE = Path(directory) / "archive.json"
            archive_store.save(cache, {
                "schema_version": 20, "build_id": "20",
                "entries": {"base": {"cached_at": time.time(), "conversations": [
                    {"session_id": "s1", "mtime": 1.0}]}},
            }, complete=True)
            holder = sqlite3.connect(archive_store.database_path(cache), check_same_thread=False)
            holder.execute("PRAGMA locking_mode=EXCLUSIVE")
            holder.execute("BEGIN EXCLUSIVE")
            list_reader._state.update(loaded=False, stamps={})
            with mock.patch.object(list_reader, "_publish_snapshot_entry", return_value=True), \
                    mock.patch.object(list_reader, "_refresh_titles"):
                with self.assertRaises(sqlite3.OperationalError) as raised:
                    list_reader._reload(hydrate=False)
                self.assertTrue(list_reader._store_busy(raised.exception))
                self.assertFalse(list_reader._state["loaded"])

                real_sleep = time.sleep
                slept = []

                def sleep(seconds):
                    slept.append(seconds)
                    if len(slept) == 2:  # the writer lets go after two retries
                        holder.rollback()
                        holder.close()
                    real_sleep(0)

                with mock.patch.object(list_reader.time, "sleep", side_effect=sleep), \
                        mock.patch.object(list_reader, "_reload_in_background") as hydrate, \
                        mock.patch("builtins.print"):
                    list_reader._recover_first_load()
            self.assertTrue(list_reader._state["loaded"])
            self.assertEqual(list(list_reader._state["stamps"]), ["base"])
            hydrate.assert_called_once_with()
            self.assertGreaterEqual(len(slept), 2)

    def test_failed_reload_does_not_warm(self):
        list_reader._state["reloading"] = True
        with mock.patch.object(list_reader, "_reload", side_effect=RuntimeError("no snapshot")), \
                mock.patch("builtins.print"):
            list_reader._reload_in_background()
        self.assertEqual(self.srv.calls, [])
        self.assertFalse(list_reader._state["reloading"])

    def test_sync_restamps_on_missed_sidecar_change(self):
        list_reader._state["stamps"] = {"k": 10.0}
        list_reader._state["sidecars"] = ("stale",)
        with mock.patch.object(list_reader, "_store_stamps", return_value={"k": 10.0}):
            with mock.patch.object(list_reader, "_warm_after_mutation") as warm:
                list_reader.sync(now=100.0)
                list_reader.sync(now=100.5)  # throttled
        self.assertEqual(self.srv.calls, [("restamp", None, None, None)])
        warm.assert_called_once_with()

    def test_acp_snapshot_keeps_attached_scalars(self):
        snap = list_reader.acp_snapshot({"claude": {
            "a": {"attached": True, "title": "x", "proc": object()},
            "b": {"attached": False}}})
        self.assertEqual(snap, {"claude": {"a": {"attached": True, "title": "x"}}})
        self.assertEqual(list_reader.acp_signature(snap), list_reader.acp_signature(dict(snap)))


class DashboardForwardTest(unittest.TestCase):
    def test_mutation_forward_skipped_when_child_not_ready(self):
        saved = dict(conv_reader._state)
        try:
            conv_reader._state.update(ready=False)
            with mock.patch.object(conv_reader, "call") as call:
                conv_reader.list_mutation("clear")
            call.assert_not_called()
        finally:
            conv_reader._state.clear()
            conv_reader._state.update(saved)

    def test_kill_switch(self):
        with mock.patch.dict(os.environ, {"CCC_LIST_READER": "0"}):
            self.assertFalse(list_reader.enabled())
        with mock.patch.dict(os.environ, {"CCC_LIST_READER": ""}):
            self.assertTrue(list_reader.enabled())


if __name__ == "__main__":
    unittest.main()
