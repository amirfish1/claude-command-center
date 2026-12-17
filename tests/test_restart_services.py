"""Restart controls for the dashboard / worker pair.

A committed fix is not a live fix: Python loads code once at process start,
and worker_engines.py lazily `import server`, so the worker keeps its own copy
of server.py's module state. Restarting only the dashboard after a server.py
change therefore looks exactly like the fix not working. Settings used to
offer a dashboard restart and nothing else, so the service that most often
needed restarting could not be restarted from the UI at all.

These cover the mechanics only; launchctl is always mocked so the suite never
kicks a real service.
"""

import importlib
import os
import pathlib
import subprocess
import json
import unittest
from unittest import mock


class LaunchdJobPidTests(unittest.TestCase):
    """`launchctl list <label>` parsing: the plist-style dump only carries a
    "PID" key while the job is actively running."""

    @classmethod
    def setUpClass(cls):
        cls.server = importlib.import_module("server")

    def test_parses_pid_from_launchctl_list_output(self):
        server = self.server
        stdout = (
            '{\n\t"Label" = "com.github.claude-command-center";\n'
            '\t"PID" = 36700;\n\t"LastExitStatus" = 0;\n}\n'
        )
        with mock.patch.object(server.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0, stdout=stdout, stderr="")
            self.assertEqual(
                server._launchd_job_pid("com.github.claude-command-center"), 36700,
            )

    def test_none_when_the_job_is_not_loaded(self):
        server = self.server
        with mock.patch.object(server.subprocess, "run") as run:
            run.return_value = mock.Mock(
                returncode=113, stdout="", stderr="Could not find service",
            )
            self.assertIsNone(server._launchd_job_pid("com.github.claude-command-center"))

    def test_none_when_the_job_is_loaded_but_stopped(self):
        """No PID key at all -- loaded, but not currently running."""
        server = self.server
        stdout = '{\n\t"Label" = "com.github.claude-command-center";\n\t"LastExitStatus" = 0;\n}\n'
        with mock.patch.object(server.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0, stdout=stdout, stderr="")
            self.assertIsNone(server._launchd_job_pid("com.github.claude-command-center"))

    def test_none_on_timeout(self):
        server = self.server
        with mock.patch.object(
            server.subprocess, "run",
            side_effect=subprocess.TimeoutExpired("launchctl", 3),
        ):
            self.assertIsNone(server._launchd_job_pid("com.github.claude-command-center"))

    def test_launchctl_print_pid_parser(self):
        server = self.server
        stdout = "state = running\npid = 36700\nprogram = /usr/bin/python3\n"
        with mock.patch.object(server.platform, "system", return_value="Darwin"), \
             mock.patch.object(server.os, "getuid", return_value=501), \
             mock.patch.object(server.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0, stdout=stdout, stderr="")
            self.assertEqual(
                server._launchd_print_job_pid("com.github.claude-command-center"),
                36700,
            )
        self.assertEqual(run.call_args[0][0], [
            "launchctl",
            "print",
            "gui/501/com.github.claude-command-center",
        ])


class LaunchdRestartTargetsPidTests(unittest.TestCase):
    """The decision logic that fixes the actual bug: a plist existing on
    disk only means the label is installed, not that it's the process
    currently serving traffic. This is what a manually started dev/
    duplicate instance (CCC_ALLOW_DUPLICATE_REPO=1 on another port) or a
    stray leftover process exposes -- kickstarting the label in that case
    restarts a process nobody is talking to, `returncode == 0` still reads
    as success, and the live process nobody touched keeps serving stale
    code."""

    @classmethod
    def setUpClass(cls):
        cls.server = importlib.import_module("server")

    def test_safe_when_nothing_is_running_under_the_label(self):
        """Job not loaded / stopped -- kickstart will start it fresh, no
        other live copy to conflict with."""
        server = self.server
        with mock.patch.object(server, "_launchd_job_pid", return_value=None):
            self.assertTrue(server._launchd_restart_targets_pid("label", 555))
            self.assertTrue(server._launchd_restart_targets_pid("label", None))

    def test_safe_when_the_tracked_pid_matches(self):
        server = self.server
        with mock.patch.object(server, "_launchd_job_pid", return_value=36700):
            self.assertTrue(server._launchd_restart_targets_pid("label", 36700))

    def test_unsafe_when_a_different_process_owns_the_label(self):
        """The exact bug: a dev/duplicate instance (PID 90210) asks to
        restart, but launchd's own bookkeeping for the label points at the
        real dashboard (PID 36700) -- kickstarting it would restart the
        wrong process and leave the caller's stale code running."""
        server = self.server
        with mock.patch.object(server, "_launchd_job_pid", return_value=36700):
            self.assertFalse(server._launchd_restart_targets_pid("label", 90210))

    def test_unsafe_when_something_is_running_but_expected_pid_is_unknown(self):
        server = self.server
        with mock.patch.object(server, "_launchd_job_pid", return_value=36700):
            self.assertFalse(server._launchd_restart_targets_pid("label", None))


class RestartWorkerProcessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = importlib.import_module("server")

    def setUp(self):
        env = mock.patch.dict(os.environ, {"CCC_WORKER_AUTO_RESTART": "1"})
        env.start()
        self.addCleanup(env.stop)
        # The launchd/respawn cases below must not depend on whether the
        # test host runs a systemd worker unit; the systemd tests opt in.
        scope = mock.patch.object(
            self.server, "_worker_systemd_scope", return_value=(None, False),
        )
        scope.start()
        self.addCleanup(scope.stop)

    @staticmethod
    def _idle_cpr(health):
        """Idle worker on the gated build: zero live Codex turns, freeze ok."""
        # A missing count is unknown and blocks the roll, so send them all.
        health = {"active": 0, "queued": 0, "uncertain": 0,
                  **health, "codex_live_turns": 0}

        def fake(method, params=None, *, engine_timeout=False):
            if method == "codex.restart_freeze":
                return {"ok": True, "frozen": True, "live_turns": 0,
                        "token": "tok-A", "remaining_s": 300.0,
                        "committed": bool((params or {}).get("commit"))}
            return health
        return fake

    def test_systemd_user_worker_restarts_through_systemctl_never_respawns(self):
        """A detached respawn beside the unit's own worker holds worker.sock
        while the unit's copy crash-loops "already running"."""
        server = self.server
        with mock.patch.object(
            server, "_worker_systemd_scope", return_value=("user", True),
        ), mock.patch.object(server.subprocess, "run") as run, \
             mock.patch.object(server.subprocess, "Popen") as popen, \
             mock.patch.object(server.os, "kill") as kill:
            run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
            out = server._restart_worker_process({"pid": 4242})
        self.assertTrue(out["restarted"])
        self.assertEqual(out["via"], "systemd")
        self.assertEqual(
            run.call_args[0][0],
            ["systemctl", "--user", "restart", "ccc-worker.service"],
        )
        kill.assert_not_called()
        popen.assert_not_called()

    def test_stray_worker_is_stopped_before_the_unit_restarts(self):
        server = self.server
        with mock.patch.object(
            server, "_worker_systemd_scope", return_value=("user", False),
        ), mock.patch.object(server.subprocess, "run") as run, \
             mock.patch.object(server.subprocess, "Popen") as popen, \
             mock.patch.object(server.os, "kill") as kill, \
             mock.patch.object(server.time, "sleep"):
            run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
            out = server._restart_worker_process({"pid": 4242})
        kill.assert_called_once_with(4242, server.signal.SIGTERM)
        self.assertEqual(out["via"], "systemd")
        popen.assert_not_called()

    def test_failed_systemctl_restart_reports_failure_without_respawning(self):
        server = self.server
        with mock.patch.object(
            server, "_worker_systemd_scope", return_value=("user", True),
        ), mock.patch.object(server.subprocess, "run") as run, \
             mock.patch.object(server.subprocess, "Popen") as popen:
            run.return_value = mock.Mock(returncode=1, stdout="", stderr="boom")
            out = server._restart_worker_process({"pid": 4242})
        self.assertFalse(out["restarted"])
        self.assertIn("boom", out["reason"])
        popen.assert_not_called()

    def test_system_unit_worker_is_signalled_and_left_to_restart_always(self):
        server = self.server
        with mock.patch.object(
            server, "_worker_systemd_scope", return_value=("system", True),
        ), mock.patch.object(server.subprocess, "run") as run, \
             mock.patch.object(server.subprocess, "Popen") as popen, \
             mock.patch.object(server.os, "kill") as kill:
            out = server._restart_worker_process({"pid": 4242})
        kill.assert_called_once_with(4242, server.signal.SIGTERM)
        run.assert_not_called()
        popen.assert_not_called()
        self.assertEqual(out["via"], "systemd")

    def test_skips_kickstart_when_a_different_pid_owns_the_worker_label(self):
        """A duplicate/dev worker (pid 4242) must not trust a kickstart that
        would actually target the real service's worker (pid 9999) -- it
        should fall straight to killing its own known pid and respawning,
        never touching the unrelated launchd-owned process."""
        server = self.server
        with mock.patch.object(server, "_launchd_job_pid", return_value=9999), \
             mock.patch.object(server.subprocess, "run") as run, \
             mock.patch.object(server.subprocess, "Popen") as popen, \
             mock.patch.object(server.os, "kill") as kill, \
             mock.patch("builtins.open", mock.mock_open()):
            out = server._restart_worker_process({"pid": 4242})
        run.assert_not_called()
        self.assertEqual(out["via"], "respawn")
        kill.assert_any_call(4242, server.signal.SIGTERM)
        popen.assert_called_once()

    def test_restart_uses_launchd_when_the_service_exists(self):
        server = self.server
        with mock.patch.object(server.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
            out = server._restart_worker_process({})
        self.assertTrue(out["restarted"])
        self.assertEqual(out["via"], "launchd")
        argv = run.call_args[0][0]
        self.assertEqual(argv[:3], ["launchctl", "kickstart", "-k"])
        self.assertIn(server._WORKER_LAUNCHD_LABEL, argv[3])

    def test_falls_back_to_respawn_when_there_is_no_launchd_service(self):
        """Homebrew's single service and the DMG app spawn have no worker job."""
        server = self.server
        with mock.patch.object(server.subprocess, "run") as run, \
             mock.patch.object(server.subprocess, "Popen") as popen, \
             mock.patch.object(server.os, "kill"), \
             mock.patch("builtins.open", mock.mock_open()):
            run.return_value = mock.Mock(returncode=1, stdout="", stderr="no such service")
            out = server._restart_worker_process({"pid": 4242})
        self.assertTrue(out["restarted"])
        self.assertEqual(out["via"], "respawn")
        popen.assert_called_once()
        self.assertIn("ccc_worker.py", " ".join(popen.call_args[0][0]))

    def test_launchctl_timeout_does_not_raise(self):
        server = self.server
        with mock.patch.object(
            server.subprocess, "run",
            side_effect=subprocess.TimeoutExpired("launchctl", 10),
        ), mock.patch.object(server.subprocess, "Popen"), \
             mock.patch.object(server.os, "kill"), \
             mock.patch("builtins.open", mock.mock_open()):
            out = server._restart_worker_process({"pid": 1})
        self.assertEqual(out["via"], "respawn")

    def test_kickstart_success_is_not_trusted_when_the_known_pid_survives(self):
        """MEMO-FIX-24: a stale-code orphan not managed by launchd (a
        foreground ./run.sh leftover, started outside any service) can still
        answer our health check and be reported as `pid`, with nothing else
        running under the launchd label -- `_launchd_restart_targets_pid`
        reads that as safe and `launchctl kickstart` returns 0, but the
        orphan never dies because launchd was never tracking it. Trusting
        that alone leaves the orphan holding worker.sock forever while
        launchd's freshly kickstarted worker crash-loops "already running".
        Once the known pid is confirmed still alive after kickstart, this
        must fall through and kill + respawn it directly."""
        server = self.server
        with mock.patch.object(server, "_launchd_job_pid", return_value=None), \
             mock.patch.object(server.subprocess, "run") as run, \
             mock.patch.object(server.subprocess, "Popen") as popen, \
             mock.patch.object(server.os, "kill") as kill, \
             mock.patch.object(server.time, "sleep"), \
             mock.patch("builtins.open", mock.mock_open()):
            run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
            kill.return_value = None  # os.kill(pid, 0) never raises -- pid stays alive
            out = server._restart_worker_process({"pid": 4242})
        self.assertEqual(out["via"], "respawn")
        kill.assert_any_call(4242, server.signal.SIGTERM)
        popen.assert_called_once()

    def test_kickstart_success_is_trusted_once_the_known_pid_is_confirmed_dead(self):
        """The healthy case: kickstart actually replaced the tracked pid, so
        no separate kill/respawn should happen."""
        server = self.server
        with mock.patch.object(server, "_launchd_job_pid", return_value=None), \
             mock.patch.object(server.subprocess, "run") as run, \
             mock.patch.object(server.subprocess, "Popen") as popen, \
             mock.patch.object(server.os, "kill", side_effect=OSError("no such process")), \
             mock.patch.object(server.time, "sleep"):
            run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
            out = server._restart_worker_process({"pid": 4242})
        self.assertEqual(out["via"], "launchd")
        popen.assert_not_called()

    def test_stale_worker_check_still_skips_a_current_worker(self):
        """The update path must not restart a worker that is already current."""
        server = self.server
        with mock.patch.object(
            server, "_control_plane_request",
            return_value={"ok": True, "worker": {"server_version": "9.9.9"}},
        ), mock.patch.object(server, "_repo_version_on_disk", return_value="9.9.9"), \
             mock.patch.object(server, "_restart_worker_process") as restart:
            out = server._restart_stale_worker()
        self.assertFalse(out["restarted"])
        self.assertEqual(out["reason"], "current")
        restart.assert_not_called()

    def test_stale_worker_delegates_to_the_shared_restart(self):
        server = self.server
        with mock.patch.object(
            server, "_control_plane_request",
            side_effect=self._idle_cpr({"ok": True, "worker": {"server_version": "1.0.0"}}),
        ), mock.patch.object(server, "_repo_version_on_disk", return_value="2.0.0"), \
             mock.patch.object(
                 server, "_restart_worker_process",
                 return_value={"restarted": True, "via": "launchd"},
             ) as restart:
            out = server._restart_stale_worker()
        self.assertTrue(out["restarted"])
        restart.assert_called_once()

    def test_same_version_but_different_content_hash_is_stale(self):
        """A fix that never bumps __version__ must still restart the worker."""
        server = self.server
        with mock.patch.object(
            server, "_control_plane_request",
            side_effect=self._idle_cpr({"ok": True, "worker": {
                "server_version": "2.0.0", "server_content_hash": "old0000000000000",
            }}),
        ), mock.patch.object(server, "_repo_version_on_disk", return_value="2.0.0"), \
             mock.patch(
                 "ccc_server.content_hash.compute",
                 return_value=("2.0.0", "new1111111111111"),
             ), \
             mock.patch.object(
                 server, "_restart_worker_process",
                 return_value={"restarted": True, "via": "launchd"},
             ) as restart:
            out = server._restart_stale_worker()
        self.assertTrue(out["restarted"])
        restart.assert_called_once()

    def test_matching_content_hash_is_current(self):
        server = self.server
        with mock.patch.object(
            server, "_control_plane_request",
            return_value={"ok": True, "worker": {
                "server_version": "2.0.0", "server_content_hash": "same000000000000",
            }},
        ), mock.patch.object(server, "_repo_version_on_disk", return_value="2.0.0"), \
             mock.patch(
                 "ccc_server.content_hash.compute",
                 return_value=("2.0.0", "same000000000000"),
             ), \
             mock.patch.object(server, "_restart_worker_process") as restart:
            out = server._restart_stale_worker()
        self.assertEqual(out["reason"], "current")
        restart.assert_not_called()

    def test_run_sh_waits_for_the_new_worker_before_starting_dashboard(self):
        """Restarting only the dashboard must not race a dying worker."""
        src = (pathlib.Path(__file__).resolve().parent.parent / "run.sh").read_text()
        kick = src.index('launchctl kickstart -k "$(worker_service_target)"')
        wait = src.index('"$new_worker_pid" != "${existing_worker_pid:-0}"', kick)
        self.assertLess(kick, wait)
        self.assertLess(wait, src.index('exec "$PYTHON" "$HERE/ccc_server/boot.py" "$HERE/server.py"'))

    def test_stale_but_busy_worker_is_deferred_not_restarted(self):
        server = self.server
        with mock.patch.object(
            server, "_control_plane_request",
            return_value={"ok": True, "active": 1, "queued": 0, "uncertain": 0,
                          "worker": {"server_version": "1.0.0"}},
        ), mock.patch.object(server, "_repo_version_on_disk", return_value="2.0.0"), \
             mock.patch.object(server, "_restart_worker_process") as restart:
            out = server._restart_stale_worker()
        self.assertFalse(out["restarted"])
        self.assertEqual(out["reason"], "stale_deferred_busy")
        self.assertEqual(out["active"], 1)
        restart.assert_not_called()

    def test_stale_and_idle_worker_is_restarted(self):
        server = self.server
        with mock.patch.object(
            server, "_control_plane_request",
            side_effect=self._idle_cpr({"ok": True, "active": 0, "queued": 0, "uncertain": 0,
                          "worker": {"server_version": "1.0.0"}}),
        ), mock.patch.object(server, "_repo_version_on_disk", return_value="2.0.0"), \
             mock.patch.object(
                 server, "_restart_worker_process",
                 return_value={"restarted": True, "via": "launchd"},
             ) as restart:
            out = server._restart_stale_worker()
        self.assertTrue(out["restarted"])
        restart.assert_called_once()

    def test_stale_idle_worker_restarts_by_default(self):
        """KillMode=process keeps the sessions alive across a worker restart,
        so an idle stale worker rolls without asking."""
        server = self.server
        env = {k: v for k, v in os.environ.items() if k != "CCC_WORKER_AUTO_RESTART"}
        with mock.patch.dict(os.environ, env, clear=True), \
             mock.patch.object(
                 server, "_control_plane_request",
                 side_effect=self._idle_cpr({"ok": True, "active": 0, "queued": 0, "uncertain": 0,
                               "worker": {"server_version": "1.0.0"}}),
             ), mock.patch.object(server, "_repo_version_on_disk", return_value="2.0.0"), \
             mock.patch.object(server, "_restart_worker_process",
                               return_value={"restarted": True}) as restart:
            out = server._restart_stale_worker()
        self.assertTrue(out["restarted"])
        restart.assert_called_once()

    def test_owner_can_opt_out_of_automatic_worker_restarts(self):
        server = self.server
        with mock.patch.dict(os.environ, {"CCC_WORKER_AUTO_RESTART": "0"}), \
             mock.patch.object(
                 server, "_control_plane_request",
                 return_value={"ok": True, "active": 0, "queued": 0, "uncertain": 0,
                               "worker": {"server_version": "1.0.0"}},
             ), mock.patch.object(server, "_repo_version_on_disk", return_value="2.0.0"), \
             mock.patch.object(server, "_restart_worker_process") as restart:
            out = server._restart_stale_worker()
        self.assertFalse(out["restarted"])
        self.assertEqual(out["reason"], "stale_needs_approval")
        restart.assert_not_called()

    def test_reexeced_systemd_dashboard_honors_the_installed_worker_opt_out(self):
        server = self.server
        env = {key: value for key, value in os.environ.items()
               if key != "CCC_WORKER_AUTO_RESTART"}
        health = {
            "ok": True, "active": 0, "queued": 0, "uncertain": 0, "codex_live_turns": 0,
            "worker": {"pid": 42, "server_version": "1.0.0"},
        }
        with mock.patch.dict(os.environ, env, clear=True), \
             mock.patch.object(pathlib.Path, "read_text", autospec=True,
                               return_value="0::/user.slice/user@1000.service/app.slice/ccc.service\n"), \
             mock.patch.object(server.subprocess, "run", return_value=mock.Mock(
                 returncode=0, stdout='OTHER=x CCC_WORKER_AUTO_RESTART=0\n',
             )) as systemctl, \
             mock.patch.object(server, "_control_plane_request", return_value=health), \
             mock.patch.object(server, "_repo_version_on_disk", return_value="2.0.0"), \
             mock.patch.object(server, "_codex_restart_freeze",
                               return_value=(False, {"code": "test_refusal"})) as freeze, \
             mock.patch.object(server, "_worker_compat_self_heal_restart") as retire:
            out = server._restart_stale_worker()
            server._worker_compat_maintenance_check()
        self.assertEqual(out["reason"], "stale_needs_approval")
        systemctl.assert_any_call(
            ["systemctl", "--user", "show", "--property=Environment", "--value", "ccc.service"],
            capture_output=True, text=True, timeout=3,
        )
        freeze.assert_not_called()
        retire.assert_not_called()

    def test_run_sh_restarts_stale_worker_unless_opted_out(self):
        src = (pathlib.Path(__file__).resolve().parent.parent / "run.sh").read_text()
        gate = src.index('CCC_WORKER_AUTO_RESTART:-1}" = "0"')
        self.assertLess(gate, src.index("restart deferred until it is idle"))
        self.assertLess(gate, src.index('launchctl kickstart -k "$(worker_service_target)"', gate))

    def test_run_sh_starts_a_systemd_worker_only_through_systemd(self):
        """Both run.sh worker starts (missing worker, stale worker) must go
        through the unit when it exists, before any nohup/launchctl path."""
        src = (pathlib.Path(__file__).resolve().parent.parent / "run.sh").read_text()
        boot = src.index('"${worker_compatible:-0}" != "1" ] && worker_systemd_managed')
        self.assertLess(boot, src.index('nohup "$PYTHON" "$HERE/ccc_worker.py"', boot))
        stale = src.index("if worker_systemd_managed; then")
        self.assertLess(stale, src.index('launchctl kickstart -k "$(worker_service_target)"', stale))

    def test_run_sh_defers_stale_restart_when_worker_busy(self):
        src = (pathlib.Path(__file__).resolve().parent.parent / "run.sh").read_text()
        defer = src.index("restart deferred until it is idle")
        self.assertLess(src.index('existing_worker_idle:-0}" != "1"'), defer)
        self.assertLess(defer, src.index('launchctl kickstart -k "$(worker_service_target)"', defer))


class ScheduleRestartTests(unittest.TestCase):
    """The dashboard's own in-place restart: kickstart via launchd when
    that's safe to trust, os.execvp self otherwise. Fakes threading.Timer
    to run synchronously so the decision is observable without the real
    0.5s delay."""

    @classmethod
    def setUpClass(cls):
        cls.server = importlib.import_module("server")

    def _run_schedule_restart(self):
        server = self.server

        class ImmediateTimer:
            def __init__(self, delay, fn):
                self.fn = fn
                self.daemon = False

            def start(self):
                self.fn()

        with mock.patch.object(server.threading, "Timer", ImmediateTimer):
            server._schedule_restart()

    def test_kickstarts_self_when_launchd_owns_this_pid(self):
        server = self.server
        with mock.patch.object(server.sys, "platform", "darwin"), \
             mock.patch.object(server.Path, "is_file", return_value=True), \
             mock.patch.object(server, "_launchd_restart_targets_pid", return_value=True), \
             mock.patch.object(server.subprocess, "run") as run, \
             mock.patch.object(server.os, "execvp") as execvp:
            run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
            self._run_schedule_restart()
        run.assert_called_once()
        argv = run.call_args[0][0]
        self.assertEqual(argv[:3], ["launchctl", "kickstart", "-k"])
        execvp.assert_not_called()

    def test_execs_self_when_a_different_pid_owns_the_label(self):
        """A dev/duplicate dashboard instance (CCC_ALLOW_DUPLICATE_REPO=1 on
        another port) must restart ITSELF, not kickstart the real service
        it happens to share a plist label with -- the launchctl call it
        would otherwise trust as "restart done" targets a process nobody
        here is actually watching."""
        server = self.server
        with mock.patch.object(server.sys, "platform", "darwin"), \
             mock.patch.object(server.Path, "is_file", return_value=True), \
             mock.patch.object(server, "_launchd_restart_targets_pid", return_value=False), \
             mock.patch.object(server.subprocess, "run") as run, \
             mock.patch.object(server.os, "execvp") as execvp:
            self._run_schedule_restart()
        run.assert_not_called()
        execvp.assert_called_once()


class RestartRoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = importlib.import_module("server")

    def test_restart_all_is_routed_alongside_plain_restart(self):
        """/api/restart/all must share the dashboard restart's safety handoff."""
        import pathlib
        src = pathlib.Path(self.server.__file__).read_text()
        self.assertIn('if path in ("/api/restart", "/api/restart/all"):', src)
        self.assertIn('if path == "/api/restart/worker":', src)

    def test_worker_is_kicked_after_the_session_handoff_not_before(self):
        """adopt/drain need a live worker; kicking it first strands sessions."""
        import pathlib
        src = pathlib.Path(self.server.__file__).read_text()
        block = src[src.index('if path in ("/api/restart", "/api/restart/all"):'):]
        handoff = block.index("_safe_worker_restart_precheck(")
        kick = block.index("if restart_all:\n                worker_outcome = _restart_worker_process(")
        self.assertLess(
            handoff, kick,
            "the worker restart must come after the safety precheck (which "
            "runs drain.set before returning ok), or the dashboard hands "
            "its sessions to a worker that is already going down",
        )


class SafeWorkerRestartPrecheckTests(unittest.TestCase):
    """/api/restart/worker used to skip this precheck entirely -- straight
    to launchctl kickstart, no drain, no adopt, no check for a Kimi turn
    this dashboard still owned. That asymmetry with /api/restart/all was
    the actual answer to "when is it safe to restart the worker": the safe
    sequence existed, it just wasn't wired to the worker-only button."""

    @classmethod
    def setUpClass(cls):
        cls.server = importlib.import_module("server")

    def test_blocks_on_active_kimi_work_without_touching_the_worker(self):
        server = self.server
        with mock.patch.object(
            server, "_dashboard_owned_active_executions",
            return_value=[{"engine": "kimi", "session_id": "s1"}],
        ), mock.patch.object(server, "_control_plane_request") as cpr:
            ok, err, adopted, protected = server._safe_worker_restart_precheck()
        self.assertFalse(ok)
        self.assertIn("Kimi", err["error"])
        self.assertIsNone(adopted)
        self.assertIsNone(protected)
        cpr.assert_not_called()

    def test_happy_path_adopts_then_drains_in_order(self):
        server = self.server
        calls = []

        def fake_cpr(method, params=None, *, engine_timeout=False):
            calls.append(method)
            if method == "codex.restart_freeze":
                return {"ok": True, "frozen": True, "live_turns": 0,
                        "token": "tok-A", "remaining_s": 300.0,
                        "committed": bool((params or {}).get("commit"))}
            if method == "engine.adopt":
                return {"ok": True, "available": True, "adopted": 2}
            if method == "drain.set":
                return {"ok": True, "available": True, "queued": 1}
            raise AssertionError(f"unexpected control-plane method {method!r}")

        with mock.patch.object(
            server, "_dashboard_owned_active_executions", return_value=[],
        ), mock.patch.object(server, "_control_plane_request", side_effect=fake_cpr):
            ok, err, adopted, protected = server._safe_worker_restart_precheck()
        self.assertTrue(ok)
        self.assertIsNone(err)
        self.assertEqual(calls, ["codex.restart_freeze", "engine.adopt", "drain.set"])
        self.assertEqual(adopted["adopted"], 2)
        self.assertEqual(protected["queued"], 1)

    def test_worker_restart_endpoint_waits_for_health_then_reconciles(self):
        """The endpoint itself: precheck -> kickstart -> wait -> reconcile
        -> lift the precheck drain (a leaked "worker-restart:" drain defers
        every later submit forever; nothing else used to release it)."""
        import pathlib
        src = pathlib.Path(self.server.__file__).read_text()
        block = src[src.index('if path == "/api/restart/worker":'):
                     src.index('if path in ("/api/restart", "/api/restart/all"):')]
        precheck = block.index("_safe_worker_restart_precheck(")
        kick = block.index("outcome = _restart_worker_process(")
        wait = block.index("_wait_worker_healthy(")
        reconcile = block.index('"work.reconcile"')
        release = block.index('"drain.release"')
        self.assertLess(precheck, kick)
        self.assertLess(kick, wait)
        self.assertLess(wait, reconcile)
        self.assertLess(reconcile, release)


if __name__ == "__main__":
    unittest.main()


class CodexLiveTurnRestartGateTests(unittest.TestCase):
    """CCC-250: a worker restart SIGTERMs its stdio Codex app-server, which
    aborts every in-flight turn. Those turns hold no ledger job, so every
    worker-restart path freezes Codex admissions first and fails safe."""

    @classmethod
    def setUpClass(cls):
        cls.server = importlib.import_module("server")

    def _precheck(self, freeze_reply, **kwargs):
        server = self.server
        calls = []

        def fake_cpr(method, params=None, *, engine_timeout=False):
            calls.append((method, dict(params or {})))
            if method == "codex.restart_freeze":
                if (params or {}).get("enabled") is False:
                    return {"ok": True, "released": True}
                return freeze_reply
            return {"ok": True, "available": True}

        with mock.patch.object(
            server, "_dashboard_owned_active_executions", return_value=[],
        ), mock.patch.object(server, "_control_plane_request", side_effect=fake_cpr), \
                mock.patch.object(server, "_log_activity"):
            result = server._safe_worker_restart_precheck(**kwargs)
        return result, [c[0] for c in calls]

    def test_worker_restart_refused_while_codex_turns_run(self):
        (ok, err, adopted, protected), calls = self._precheck(
            {"ok": True, "frozen": False, "live_turns": 3, "threads": ["a", "b", "c"]},
        )
        self.assertFalse(ok)
        self.assertEqual(err["code"], "codex_turns_running")
        self.assertEqual(err["codex_live_turns"], 3)
        # No adopt and, crucially, no drain left behind by a refusal.
        self.assertEqual(calls, ["codex.restart_freeze"])

    def test_loaded_threads_are_not_reported_as_running_turns(self):
        (ok, err, _, _), _ = self._precheck(
            {"ok": True, "frozen": False, "reason": "threads_loaded",
             "live_turns": 1, "threads": ["idle-thread"]},
        )
        self.assertFalse(ok)
        self.assertEqual(err["code"], "codex_state_unavailable")
        self.assertNotIn("1 Codex turn(s) are running", err["error"])
        self.assertIn("loaded", err["error"])

    def test_failed_proof_is_not_reported_as_running_turn(self):
        (ok, err, _, _), _ = self._precheck(
            {"ok": True, "frozen": False, "reason": "process_table_unreadable",
             "live_turns": 1, "threads": []},
        )
        self.assertFalse(ok)
        self.assertEqual(err["code"], "codex_state_unavailable")
        self.assertNotIn("1 Codex turn(s) are running", err["error"])

    def test_old_worker_without_gate_fails_safe(self):
        (ok, err, _, _), calls = self._precheck(
            {"ok": False, "code": "method_not_found"},
        )
        self.assertFalse(ok)
        self.assertEqual(err["code"], "codex_gate_unsupported")
        self.assertEqual(calls, ["codex.restart_freeze"])

    def test_unreachable_worker_fails_safe(self):
        (ok, err, _, _), _ = self._precheck(
            {"ok": False, "available": False, "error": "connection refused"},
        )
        self.assertFalse(ok)
        self.assertEqual(err["code"], "codex_state_unavailable")
        self.assertIn("allow_codex_interrupt", err["error"])

    def test_explicit_override_skips_the_gate(self):
        (ok, _, _, _), calls = self._precheck(
            {"ok": True, "frozen": False, "live_turns": 3},
            allow_codex_interrupt=True,
        )
        self.assertTrue(ok)
        self.assertNotIn("codex.restart_freeze", calls)

    def test_dashboard_only_restart_ignores_codex_turns(self):
        (ok, _, _, _), calls = self._precheck(
            {"ok": True, "frozen": False, "live_turns": 3}, restarts_worker=False,
        )
        self.assertTrue(ok)
        self.assertNotIn("codex.restart_freeze", calls)

    def test_later_precheck_refusal_releases_the_freeze(self):
        server = self.server
        calls = []

        def fake_cpr(method, params=None, *, engine_timeout=False):
            calls.append((method, (params or {}).get("enabled")))
            if method == "codex.restart_freeze":
                return {"ok": True, "frozen": True, "live_turns": 0,
                        "token": "tok-A", "remaining_s": 300.0,
                        "committed": bool((params or {}).get("commit"))}
            if method == "engine.adopt":
                return {"ok": False, "available": True, "error": "nope"}
            return {"ok": True}

        with mock.patch.object(
            server, "_dashboard_owned_active_executions", return_value=[],
        ), mock.patch.object(server, "_control_plane_request", side_effect=fake_cpr):
            ok, _, _, _ = server._safe_worker_restart_precheck()
        self.assertFalse(ok)
        self.assertEqual(calls[-1], ("codex.restart_freeze", False))

    def test_refused_freeze_never_sends_a_release(self):
        """A restart whose freeze was refused owns no lease, so its cleanup
        sends nothing that could lift another restart's freeze."""
        server = self.server
        calls = []

        def fake_cpr(method, params=None, *, engine_timeout=False):
            calls.append((method, dict(params or {})))
            if method == "codex.restart_freeze":
                return {"ok": True, "frozen": False, "live_turns": 1,
                        "reason": "restart_in_progress"}
            return {"ok": True}

        with mock.patch.object(
            server, "_dashboard_owned_active_executions", return_value=[],
        ), mock.patch.object(server, "_control_plane_request", side_effect=fake_cpr):
            ok, err, _, _ = server._safe_worker_restart_precheck()
            server._codex_restart_release("did not restart")
        self.assertFalse(ok)
        self.assertEqual(err["code"], "codex_restart_in_progress")
        self.assertEqual([c[0] for c in calls], ["codex.restart_freeze"])

    def test_release_sends_only_this_threads_token(self):
        server = self.server
        sent = []

        def fake_cpr(method, params=None, *, engine_timeout=False):
            sent.append(dict(params or {}))
            if (params or {}).get("enabled"):
                return {"ok": True, "frozen": True, "live_turns": 0,
                        "token": "tok-A", "remaining_s": 300.0,
                        "committed": bool((params or {}).get("commit"))}
            return {"ok": True, "released": True}

        with mock.patch.object(server, "_control_plane_request", side_effect=fake_cpr):
            self.assertTrue(server._codex_restart_freeze("A")[0])
            server._codex_restart_release("done")
            server._codex_restart_release("done again")
        self.assertEqual(sent[1], {"enabled": False, "reason": "done", "token": "tok-A"})
        self.assertEqual(len(sent), 2)

    def test_final_check_aborts_kill_when_a_turn_appeared(self):
        server = self.server

        def fake_cpr(method, params=None, *, engine_timeout=False):
            if method == "codex.restart_freeze":
                return {"ok": True, "frozen": False, "live_turns": 1,
                        "reason": "threads_loaded"}
            return {"ok": True, "codex_live_turns": 0, "worker": {"pid": 4242}}

        with mock.patch.object(server, "_control_plane_request", side_effect=fake_cpr), \
                mock.patch.object(server, "_worker_systemd_scope", return_value=(None, False)), \
                mock.patch.object(server.subprocess, "run") as run, \
                mock.patch.object(server.os, "kill") as kill, \
                mock.patch.object(server, "_log_activity"):
            outcome = server._restart_worker_process(codex_final_check=True)
        self.assertFalse(outcome["restarted"])
        self.assertEqual(outcome["reason"], "codex_turns_running")
        run.assert_not_called()
        kill.assert_not_called()

    def test_final_check_unknown_state_is_busy(self):
        server = self.server
        check = server._codex_restart_final_check
        server._CODEX_RESTART_LEASE.token = ""
        with mock.patch.object(server, "_control_plane_request") as cpr:
            self.assertEqual(check(), -1)    # no lease of its own: no proof
        cpr.assert_not_called()
        server._CODEX_RESTART_LEASE.token = "tok-A"
        self.addCleanup(setattr, server._CODEX_RESTART_LEASE, "token", "")
        for reply, want_zero in (
            ({"ok": True, "frozen": True, "live_turns": 0}, False),   # no token
            ({"ok": True, "frozen": True, "live_turns": 0,
              "token": "tok-B", "remaining_s": 300.0}, False),         # foreign
            ({"ok": True, "frozen": True, "live_turns": 0,
              "token": "tok-A", "remaining_s": 300.0}, False),         # not committed
            ({"ok": True, "frozen": False, "live_turns": 1, "reason": "lease_lost"}, False),
            ({"ok": True, "frozen": True, "live_turns": 0,
                        "token": "tok-A", "remaining_s": 0.001,
                        "committed": True}, True),
            ({"ok": True, "frozen": False, "live_turns": 0, "reason": "freeze_lapsed"}, False),
            ({"ok": False, "code": "method_not_found"}, False),  # older worker
            ({"ok": False, "available": False}, False),
            (None, False),
        ):
            with mock.patch.object(server, "_control_plane_request", return_value=reply):
                self.assertEqual(check() == 0, want_zero, reply)
        with mock.patch.object(server, "_control_plane_request",
                               side_effect=OSError("worker gone")):
            self.assertEqual(check(), -1)

    def test_stale_roll_defers_on_codex_turns_and_unknown(self):
        server = self.server
        base = {"ok": True, "active": 0, "queued": 0, "uncertain": 0,
                "worker": {"pid": 1, "server_version": "0.0.0-old"}}
        for health in (dict(base, codex_live_turns=2), dict(base)):
            with mock.patch.object(server, "_control_plane_request", return_value=health), \
                    mock.patch.object(server, "_repo_version_on_disk", return_value="9.9.9"), \
                    mock.patch.object(server, "_log_activity"), \
                    mock.patch.object(server, "_restart_worker_process") as kill:
                out = server._restart_stale_worker()
            self.assertFalse(out["restarted"])
            self.assertEqual(out["reason"], "stale_deferred_busy")
            kill.assert_not_called()

    def test_stale_roll_freezes_then_kills_with_final_check(self):
        server = self.server
        health = {"ok": True, "active": 0, "queued": 0, "uncertain": 0,
                  "codex_live_turns": 0,
                  "worker": {"pid": 1, "server_version": "0.0.0-old"}}

        def fake_cpr(method, params=None, *, engine_timeout=False):
            if method == "codex.restart_freeze":
                return {"ok": True, "frozen": True, "live_turns": 0,
                        "token": "tok-A", "remaining_s": 300.0,
                        "committed": bool((params or {}).get("commit"))}
            return health

        with mock.patch.object(server, "_control_plane_request", side_effect=fake_cpr), \
                mock.patch.object(server, "_repo_version_on_disk", return_value="9.9.9"), \
                mock.patch.object(server, "_log_activity"), \
                mock.patch.object(server, "_restart_worker_process",
                                  return_value={"restarted": True}) as kill:
            out = server._restart_stale_worker()
        self.assertTrue(out["restarted"])
        self.assertTrue(kill.call_args.kwargs.get("codex_final_check"))

    def test_restart_endpoints_wire_the_gate(self):
        src = pathlib.Path(self.server.__file__).read_text()
        block = src[src.index('if path in ("/api/restart", "/api/restart/all"):'):]
        call = block[block.index("_safe_worker_restart_precheck("):][:300]
        self.assertIn("restarts_worker=restart_all", call)
        self.assertIn("codex_final_check=not allow_codex_interrupt", block[:3000])
        worker = src[src.index('if path == "/api/restart/worker":'):]
        self.assertIn("codex_final_check=not allow_codex_interrupt", worker[:3000])

    def test_compat_snapshot_not_idle_with_codex_turns(self):
        snap = self.server._worker_compat_snapshot(
            {"ok": True, "active": 0, "queued": 0, "uncertain": 0, "codex_live_turns": 1},
        )
        self.assertFalse(snap["idle"])

    def test_missing_or_failed_health_is_never_idle(self):
        server = self.server
        idle = {"ok": True, "active": 0, "queued": 0, "uncertain": 0, "codex_live_turns": 0}
        self.assertTrue(server._worker_compat_snapshot(dict(idle))["idle"])
        old = {k: v for k, v in idle.items() if k != "codex_live_turns"}
        for health in (old, {}, {"ok": False}, dict(idle, ok=False),
                       dict(idle, codex_live_turns="?")):
            self.assertFalse(server._worker_compat_snapshot(health)["idle"], health)
        with mock.patch.object(server, "_control_plane_request",
                               side_effect=OSError("unreachable")):
            self.assertFalse(server._worker_compat_snapshot()["idle"])

    def test_auto_update_counts_missing_codex_field_as_busy(self):
        server = self.server
        old = {"ok": True, "active": 0, "queued": 0, "uncertain": 0,
               "worker": {"pid": 1}}
        with mock.patch.object(server, "_dashboard_owned_active_executions", return_value=[]), \
                mock.patch.object(server, "_control_plane_request", return_value=old), \
                mock.patch.object(server, "_wt_live_workers", return_value=[]), \
                mock.patch.object(server, "_load_last_interactions", return_value={}):
            reasons = server._auto_update_busy_reasons()
        self.assertTrue(any("codex_live_turns=-1" in r for r in reasons), reasons)

    def test_run_sh_gates_the_stale_roll(self):
        run_sh = (pathlib.Path(self.server.__file__).parent / "run.sh").read_text()
        self.assertIn('"active", "queued", "uncertain", "codex_live_turns"', run_sh)
        self.assertIn("&& ! codex_restart_freeze_ok; then", run_sh)
        self.assertIn('worker_kicked=deferred', run_sh)


class CodexLiveTurnsCountTests(unittest.TestCase):
    """_codex_app_server_live_turns: only turns on our own stdio child count,
    and a turn silent past the stale window stops blocking restarts."""

    @classmethod
    def setUpClass(cls):
        cls.server = importlib.import_module("server")

    def _count(self, states, kind="stdio", alive=True, now=10_000.0):
        server = self.server
        transport = mock.Mock(kind=kind)
        transport.alive.return_value = alive
        with mock.patch.object(server, "_CODEX_APP_SERVER_TRANSPORT", transport), \
                mock.patch.object(server, "_CODEX_APP_SERVER_THREAD_STATE", states):
            return server._codex_app_server_live_turns(now=now)

    def test_silence_never_expires_an_uncompleted_turn(self):
        # A long tool call is silent; it is still live until it completes.
        states = {
            "t-active": {"active_turn_id": "u1", "last_activity_at": 9_990.0},
            "t-pending": {"ccc_turn_start_pending": True, "ccc_turn_start_pending_at": 9_999.0},
            "t-idle": {"status": "idle", "last_activity_at": 9_999.0},
            "t-599": {"active_turn_id": "u3", "last_activity_at": 10_000.0 - 599},
            "t-601": {"active_turn_id": "u4", "last_activity_at": 10_000.0 - 601},
            "t-silent": {"active_turn_id": "u2", "last_activity_at": 1_000.0},
            "t-no-clock": {"status": "active"},
        }
        self.assertEqual(
            sorted(self._count(states)),
            ["t-599", "t-601", "t-active", "t-no-clock", "t-pending", "t-silent"],
        )
        self.assertEqual(
            sorted(self._count(states, now=10_000.0 + 86_400 * 30)),
            ["t-599", "t-601", "t-active", "t-no-clock", "t-pending", "t-silent"],
        )

    def test_managed_transport_counts_dead_transport_does_not(self):
        # Whether a managed daemon's turns survive our disconnect is
        # unproven, so they count. A dead transport is proof nothing runs.
        states = {"t": {"active_turn_id": "u1", "last_activity_at": 9_999.0}}
        self.assertEqual(self._count(states, kind="managed-unix"), ["t"])
        self.assertEqual(self._count(states, alive=False), [])


class RestartMergedBodyTests(unittest.TestCase):
    """The real POST routes retain holds, strict override and audit identity."""

    def _request(self, endpoint, payload, hold=None, *, pull_changed=False):
        import io
        from contextlib import ExitStack
        server = importlib.import_module("server")
        from ccc_server import restart_audit
        body = json.dumps(payload).encode()
        handler = server.CommandCenterHandler.__new__(server.CommandCenterHandler)
        handler.path = endpoint
        handler.headers = {"Content-Length": str(len(body))}
        handler.rfile = io.BytesIO(body)
        handler.wfile = io.BytesIO()
        handler.send_json = mock.Mock()
        handler._check_proxy_secret = lambda: True
        handler._check_same_origin = lambda: True
        handler._phone_pin_blocked = lambda path: False
        protected = {"ok": True, "drain": {"enabled": True, "token": "owned"}}
        with ExitStack() as stack:
            def patch(obj, name, **kwargs):
                return stack.enter_context(mock.patch.object(obj, name, **kwargs))
            patch(server, "_log_activity")
            precheck = patch(server, "_safe_worker_restart_precheck",
                             return_value=(True, None, {}, protected))
            patch(server, "_pull_before_restart", return_value={"changed": pull_changed})
            kick = patch(server, "_restart_worker_process", return_value={"restarted": True})
            schedule = patch(server, "_schedule_restart")
            caller = patch(restart_audit, "request_caller", return_value={"source": "fixture"})
            server.CommandCenterHandler.do_POST(handler)
        return handler, precheck, kick, schedule, caller, protected

    def test_legacy_managed_route_refuses_without_lifecycle_actions(self):
        handler, precheck, kick, schedule, caller, protected = self._request(
            "/api/restart/managed", {"allow_codex_interrupt": True})
        precheck.assert_not_called()
        kick.assert_not_called()
        schedule.assert_not_called()
        payload, status = handler.send_json.call_args.args
        self.assertEqual(status, 409)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["code"], "codex_restart_pending")
        self.assertEqual(payload["fallback"], "queue")

    def test_combined_restart_reads_override_and_audit_body_once(self):
        payload = {"routine": True, "allow_codex_interrupt": True,
                   "audit_caller": {"source": "fixture"}}
        handler, precheck, kick, schedule, caller, protected = self._request("/api/restart/all", payload)
        precheck.assert_called_once_with(reason_prefix="dashboard-restart",
                                         restarts_worker=True, allow_codex_interrupt=True,
                                         drain_codex=True)
        kick.assert_called_once_with(codex_final_check=False)
        caller.assert_called_once_with(handler, payload)
        self.assertEqual(schedule.call_args.kwargs["protected"], protected)
        self.assertFalse(schedule.call_args.kwargs["force"])
        self.assertEqual(handler.send_json.call_args.args[0]["ok"], True)

    def test_only_boolean_true_can_override(self):
        for value in (False, "true", 1, None):
            with self.subTest(value=value):
                _, precheck, kick, _, _, _ = self._request("/api/restart/all", {"allow_codex_interrupt": value})
                self.assertFalse(precheck.call_args.kwargs["allow_codex_interrupt"])
                kick.assert_called_once_with(codex_final_check=True)

    def test_dashboard_only_does_not_freeze_or_kill_worker(self):
        server = importlib.import_module("server")
        for routine in (True, False):
            with self.subTest(routine=routine), \
                    mock.patch.object(server, "_restart_stale_worker") as roll_stale:
                handler, precheck, kick, schedule, _, _ = self._request(
                    "/api/restart", {"routine": routine}, pull_changed=True)
                self.assertFalse(precheck.call_args.kwargs["restarts_worker"])
                kick.assert_not_called()
                roll_stale.assert_not_called()
                schedule.assert_called_once()
                self.assertEqual(schedule.call_args.kwargs["force"], not routine)
                result = handler.send_json.call_args.args[0]
                self.assertTrue(result["pull"]["changed"])
                self.assertTrue(result["worker_preserved"])
                self.assertFalse(result["worker_restarted"])
