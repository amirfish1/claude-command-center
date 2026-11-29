"""CCC.app first run: nothing is set up before the person chooses, optional
pieces start unticked, the app asks to be moved out of the disk image, and
it can uninstall itself. Static wiring checks always run; the pure helpers
are compiled with swiftc when a toolchain is available."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAIN = ROOT / "scripts" / "macapp" / "main.swift"

DRIVER = r'''
func check(_ ok: Bool, _ name: String) {
    if !ok { print("FAIL: \(name)"); exit(1) }
}
check(bundlePathNeedsMove("/Volumes/CCC/CCC.app"), "disk image")
check(bundlePathNeedsMove("/private/var/folders/x/T/AppTranslocation/ABC/d/CCC.app"), "translocated")
check(!bundlePathNeedsMove("/Applications/CCC.app"), "applications")
check(!bundlePathNeedsMove("/Users/a/Applications/CCC.app"), "user applications")

let defaults = InstallChoices()
check(!defaults.backgroundServer && !defaults.queueWatcher && !defaults.commandLineTools,
      "optional pieces that set things up start off")
check(defaults.anonymousPing, "anonymous ping starts ticked, like the terminal installer")
let none = InstallChoices(anonymousPing: false)
let rec = installChoicesRecord(none, decidedAt: Date(timeIntervalSince1970: 0))
check((rec["via"] as? String) == "app", "via app")
check((rec["decided_at"] as? String) == "1970-01-01T00:00:00Z", "utc timestamp")
let ch = rec["choices"] as? [String: Bool] ?? [:]
check(ch == ["background_server": false, "queue_watcher": false,
             "command_line_tools": false, "anonymous_ping": false], "record keys")

let envOff = installerEnvironment(none)
check(envOff["CCC_INSTALL_CLI"] == "0" && envOff["CCC_INSTALL_WATCHER"] == "0", "env off")
check(envOff["CCC_TELEMETRY_DISABLED"] == "1" && envOff["CCC_APP_SERVICE"] == nil, "no ping, no service")
check(envOff["WT_SKIP_SKILL_SYNC"] == "1", "skills never synced by the installer")
let envOn = installerEnvironment(InstallChoices(backgroundServer: true, queueWatcher: true,
                                                commandLineTools: true, anonymousPing: true))
check(envOn["CCC_APP_SERVICE"] == "1" && envOn["CCC_INSTALL_WATCHER"] == "1"
      && envOn["CCC_INSTALL_CLI"] == "1" && envOn["CCC_TELEMETRY_DISABLED"] == nil, "env on")
let back = installChoicesFromRecord(installChoicesRecord(InstallChoices(queueWatcher: true)))
check(back == InstallChoices(queueWatcher: true), "record round-trips")
check(installChoicesFromRecord(["version": 1]) == nil, "no choices => ask")
print("ok")
'''


@unittest.skipUnless(shutil.which("swiftc"), "swiftc not available")
class InstallConsentHelperTests(unittest.TestCase):
    def test_pure_helpers(self):
        src = MAIN.read_text()
        start = src.index("// ccc-slice-begin: first-run helpers")
        end = src.index("// ccc-slice-end: first-run helpers")
        body = ("import Foundation\n#if canImport(FoundationNetworking)\nimport FoundationNetworking\n#endif\n"
                + src[start:end] + DRIVER)
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / "main.swift").write_text(body)
            exe = td / "t"
            build = subprocess.run(["swiftc", "-o", str(exe), str(td / "main.swift")],
                                   capture_output=True, text=True, timeout=180)
            self.assertEqual(build.returncode, 0, build.stderr)
            run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
            self.assertEqual(run.stdout.strip(), "ok", run.stdout + run.stderr)


class InstallConsentWiringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = MAIN.read_text()

    def _body(self, start, end):
        return self.src[self.src.index(start):self.src.index(end)]

    def test_installer_runs_only_after_the_choices(self):
        body = self._body("    func runInstaller() {", "    func spawnServer() {")
        ask = body.index("askInstallChoices()")
        self.assertLess(ask, body.index("recordInstallChoices(picked)"))
        self.assertLess(body.index("recordInstallChoices(picked)"), body.index("proc.run()"))
        self.assertIn("NSApp.terminate(nil)", body[:body.index("recordInstallChoices(picked)")])
        self.assertIn("installerEnvironment(choices)", body)
        # Choices already on disk skip the screen; otherwise it is asked.
        self.assertLess(body.index("loadRecordedInstallChoices()"), ask)

    def test_only_the_ping_box_starts_ticked(self):
        body = self._body("    func askInstallChoices()", "    func recordInstallChoices")
        self.assertIn("b.state = on ? .on : .off", body)
        self.assertEqual(body.count("on: defaults."), 1)
        self.assertIn("on: defaults.anonymousPing", body)
        self.assertRegex(self.src, r"var anonymousPing = true")
        for name in ("backgroundServer", "queueWatcher", "commandLineTools"):
            self.assertRegex(self.src, r"var %s = false" % name)

    def test_disk_image_check_runs_before_anything_is_set_up(self):
        body = self._body("    func applicationDidFinishLaunching", "    func offerMoveToApplications")
        self.assertLess(body.index("bundlePathNeedsMove(Bundle.main.bundlePath)"), body.index("bootstrap()"))

    def test_uninstall_menu_runs_the_bundled_script(self):
        self.assertIn('action: #selector(uninstallFromMenu)', self.src)
        body = self._body("    @objc func uninstallFromMenu()", "    @objc func stopServerAndQuit()")
        self.assertIn('forResource: "uninstall", ofType: "sh"', body)
        self.assertIn('"--remove-app"', body)
        self.assertIn('"--wait-pid"', body)
        dmg = (ROOT / "scripts" / "build-dmg.sh").read_text()
        self.assertIn("Resources/uninstall.sh", dmg)
        self.assertIn("Resources/install_inventory.py", dmg)

    def test_no_em_dash_in_the_new_copy(self):
        for start, end in (("    func askInstallChoices()", "    func recordInstallChoices"),
                           ("    func offerMoveToApplications", "    func startUpdaterAfterBootstrap"),
                           ("    @objc func uninstallFromMenu()", "    @objc func stopServerAndQuit()")):
            self.assertNotIn("—", self._body(start, end))


if __name__ == "__main__":
    unittest.main()
