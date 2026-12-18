"""CCC-926: app freeze alerts say what held the page."""
import unittest

import server  # noqa: F401 -- resolves the core proxy before perf_events imports
from ccc_server import perf_events as pe


def row(ms, **detail):
    return {"kind": "app_freeze", "ms": ms, "ts": "t", "detail": {"app": "a", **detail}}


class FreezeCause(unittest.TestCase):
    def cause(self, r):
        return pe._worst_rows([r])[0]["cause"]

    def test_old_tab_without_attribution(self):
        self.assertIn("reload", self.cause(row(46378, at_s=8809, framed=False)))

    def test_suspended_machine(self):
        self.assertIn("suspended", self.cause(row(3000, observer="longtask", busy_ms=0, wall_ms=90000)))

    def test_script_held_thread(self):
        c = self.cause(row(3000, observer="longtask", busy_ms=2500, wall_ms=3000,
                           script="app.js:render", in_pane=True))
        self.assertEqual(c, "script held the thread 2500ms in the agent pane (app.js:render)")

    def test_browser_did_not_run_page(self):
        self.assertIn("did not run", self.cause(row(3000, observer="longtask", busy_ms=0, wall_ms=3000)))

    def test_no_observer_support(self):
        self.assertEqual(self.cause(row(3000, observer="none", busy_ms=None)), "browser lists no long tasks")

    def test_other_kinds_have_no_cause(self):
        self.assertEqual(pe._worst_rows([{"kind": "conv_open", "ms": 9000}])[0]["cause"], "")


if __name__ == "__main__":
    unittest.main()
