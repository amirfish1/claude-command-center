"""First-run install choices (ccc_server/install_choices.py) and what reads them.

A tester opened CCC once and found a login item, a voice model, skills in
every agent and PATH commands they never picked, and their "no" to skills
was overruled. These tests pin the rules: optional pieces wait for a choice,
a "no" is never grandfathered into a yes, and older installs (no choices
file) keep working exactly as before.
"""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ccc_server import config_consent as cc
from ccc_server import install_choices as ic
from ccc_server import question_defaults as qd

ROOT = Path(__file__).resolve().parent.parent


class ChoicesFile(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = Path(self._tmp.name)
        env = mock.patch.dict(os.environ, {"CCC_INSTALL_CHOICES_FILE": ""})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CCC_INSTALL_CHOICES_FILE", None)

    def test_no_file_means_unknown(self):
        self.assertFalse(ic.exists(self.home))
        self.assertIsNone(ic.get("queue_watcher", self.home))

    def test_write_fills_defaults_and_drops_unknown_keys(self):
        ic.write({"command_line_tools": True, "bogus": True}, "app", self.home)
        data = ic.load(self.home)
        self.assertEqual(data["via"], "app")
        self.assertEqual(data["choices"], {
            "background_server": False, "queue_watcher": False,
            "command_line_tools": True, "anonymous_ping": True})

    def test_later_write_keeps_earlier_answers(self):
        ic.write({"queue_watcher": True}, "app", self.home)
        ic.write({"anonymous_ping": False}, "settings", self.home)
        self.assertTrue(ic.get("queue_watcher", self.home))
        self.assertFalse(ic.get("anonymous_ping", self.home))

    def test_cli_exit_codes(self):
        env = dict(os.environ, HOME=str(self.home), PYTHONPATH=str(ROOT))
        run = lambda *a: subprocess.run(
            ["python3", "-m", "ccc_server.install_choices", *a],
            env=env, capture_output=True, text=True).returncode
        self.assertEqual(run("get", "queue_watcher"), 2)
        self.assertEqual(run("write", "--via", "test", "queue_watcher=1", "command_line_tools=no"), 0)
        self.assertEqual(run("get", "queue_watcher"), 0)
        self.assertEqual(run("get", "command_line_tools"), 1)
        self.assertEqual(run("write", "nope=1"), 2)


class GrandfatherNeverOverrulesANo(unittest.TestCase):
    """WatchTower's skills got linked before the consent dialog ran; the first
    consent run then recorded them as an approved 'existing install'."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.home = root / "home"
        (self.home / ".claude").mkdir(parents=True)
        self.ccc_root = root / "ccc"
        (self.ccc_root / "skills").mkdir(parents=True)
        (self.ccc_root / "skills" / "ccc-orchestration.md").write_text("---\nname: ccc-orchestration\n---\nv1\n")
        scripts = self.home / ".claude" / "command-center" / "hooks"
        self.ctx = cc.Ctx(home=self.home, state_dir=self.home / ".claude" / "command-center",
                          ccc_root=self.ccc_root, hook_scripts_dir=scripts, codex_present=False,
                          wt_bin="", hook_command=lambda n: f"python3 {scripts / n}")
        skill = self.home / ".claude" / "skills" / "ccc-orchestration" / "SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("already here\n")
        env = mock.patch.dict(os.environ, {"CCC_SKIP_SKILL_INSTALL": ""})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CCC_INSTALL_CHOICES_FILE", None)

    def test_old_install_is_still_grandfathered(self):
        cc.startup(self.ctx, log=None)
        view = cc.overview(self.ctx)
        item = next(i for i in view["items"] if i["id"] == "skill:ccc-orchestration")
        self.assertEqual(item["decided_via"], "existing-install")

    def test_new_install_asks_even_when_something_is_already_there(self):
        ic.write({}, "app", self.home)
        cc.startup(self.ctx, log=None)
        view = cc.overview(self.ctx)
        item = next(i for i in view["items"] if i["id"] == "skill:ccc-orchestration")
        self.assertEqual(item["status"], "pending")
        self.assertFalse(view["notice"]["pending"])


class PathHelpers(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = Path(self._tmp.name)
        os.environ.pop("CCC_INSTALL_CHOICES_FILE", None)
        self.which = mock.patch("shutil.which", return_value=None)
        self.which.start()
        self.addCleanup(self.which.stop)

    def test_q_next_not_linked_when_cli_tools_declined(self):
        ic.write({"command_line_tools": False}, "app", self.home)
        owned = qd.install_helper(ROOT, self.home, self.home / "state")
        self.assertTrue(owned.exists())  # CCC's own copy, inside its folder
        self.assertFalse((self.home / ".local" / "bin" / "q-next").exists())

    def test_q_next_linked_when_chosen_or_older_install(self):
        qd.install_helper(ROOT, self.home, self.home / "state")
        self.assertTrue((self.home / ".local" / "bin" / "q-next").is_symlink())

    def test_link_script_skips_everything_when_declined(self):
        ic.write({"command_line_tools": False}, "app", self.home)
        env = dict(os.environ, HOME=str(self.home), CCC_CLI_SOURCE_DIR=str(ROOT))
        subprocess.run(["bash", str(ROOT / "scripts" / "link-ccc-cli.sh")], env=env, check=True)
        self.assertFalse((self.home / ".local" / "bin").exists())


class WatcherGate(unittest.TestCase):
    def _choice(self, home):
        script = (f'source "{ROOT}/scripts/install-watchtower.sh"; '
                  'if wt_install_choice queue_watcher; then echo yes; else echo no; fi')
        env = dict(os.environ, HOME=str(home), CCC_PYTHON="python3")
        env.pop("CCC_INSTALL_CHOICES_FILE", None)
        return subprocess.run(["bash", "-c", script], env=env, capture_output=True,
                              text=True).stdout.strip().splitlines()[-1]

    def test_watcher_follows_the_choice(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.assertEqual(self._choice(home), "yes")  # older install
            ic.write({"queue_watcher": False}, "app", home)
            self.assertEqual(self._choice(home), "no")
            ic.write({"queue_watcher": True}, "app", home)
            self.assertEqual(self._choice(home), "yes")


class TelemetrySwitch(unittest.TestCase):
    def test_unticked_ping_disables_the_beacon(self):
        from ccc_server import fleet_jobs
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "choices.json"
            with mock.patch.dict(os.environ, {"CCC_INSTALL_CHOICES_FILE": str(target),
                                              "CCC_TELEMETRY_DISABLED": ""}):
                self.assertFalse(fleet_jobs._telemetry_disabled_env())
                ic.write({"anonymous_ping": False}, "app")
                self.assertTrue(fleet_jobs._telemetry_disabled_env())


if __name__ == "__main__":
    unittest.main()
