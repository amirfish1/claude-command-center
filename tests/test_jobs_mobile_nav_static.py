"""Jobs tab is reachable from the phone bottom nav (static wiring checks)."""

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
HTML = (ROOT / "static" / "index.html").read_text()
JS = (ROOT / "static" / "app.js").read_text()
CSS = (ROOT / "static" / "app.css").read_text()


class JobsMobileNavTest(unittest.TestCase):
    def test_bottom_nav_has_advanced_jobs_button(self):
        self.assertRegex(
            HTML, r'data-mobile-nav="jobs"\s+data-nav-chrome="advanced"')

    def test_nav_handler_and_active_state_know_jobs(self):
        self.assertIn(
            "dest === 'coding' || dest === 'workers' || dest === 'clients' || dest === 'queues' || dest === 'jobs'", JS)
        self.assertIn("queues: 'queues', jobs: 'jobs'", JS)

    def test_clients_button_is_after_workers_and_conditional(self):
        workers_at = HTML.index('data-mobile-nav="workers"')
        clients_at = HTML.index('data-mobile-nav="clients"')
        menu_at = HTML.index('class="mobile-nav-menu"')
        self.assertLess(workers_at, clients_at)
        self.assertLess(clients_at, menu_at)
        self.assertRegex(
            HTML, r'data-mobile-nav="clients"[^>]*style="display:none"')
        self.assertIn("_clientSessionsPresent ? '' : 'none'", JS)
        self.assertIn("clients: 'clients'", JS)
        self.assertIn("targetTab = 'archived'", JS)

    def test_mobile_css_tap_targets_and_dialog(self):
        for sel in (".jobs-seg-btn", ".jobs-sort-toggle .grouping-opt", ".job-live",
                    ".jobs-add-card"):
            self.assertRegex(CSS, r"has-mobile-bottom-nav[^{}]*" + re.escape(sel))
        self.assertIn("max-height: calc(100dvh - 32px)", CSS)


if __name__ == "__main__":
    unittest.main()
