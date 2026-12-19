"""Ticket filer catalog: /api/filers data and the Workers row prefix."""

import json
import tempfile
import unittest
from pathlib import Path

from ccc_server import filers

ROOT = Path(__file__).resolve().parent.parent


class TestFilerCatalog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "filers.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_file_is_an_empty_catalog(self):
        self.assertEqual(filers.load_catalog(self.path), {"filers": {}, "version": ""})

    def test_cleans_entries_and_caps_short_label(self):
        self.path.write_text(json.dumps({"filers": {
            "ux-watcher": {"short": "UX", "about": "Reviews sessions", "empty": "  ", "nested": {"x": 1}},
            "long": {"short": "A very long short label here"},
            "": {"short": "Nope"},
            "bad": "not an object",
        }}))
        cat = filers.load_catalog(self.path)
        self.assertEqual(cat["filers"]["ux-watcher"], {"short": "UX", "about": "Reviews sessions"})
        self.assertEqual(len(cat["filers"]["long"]["short"]), 16)
        self.assertNotIn("", cat["filers"])
        self.assertNotIn("bad", cat["filers"])
        self.assertTrue(cat["version"])

    def test_invalid_json_is_empty_and_reloads_when_file_changes(self):
        self.path.write_text("{not json")
        self.assertEqual(filers.load_catalog(self.path)["filers"], {})
        self.path.write_text(json.dumps({"filers": {"prod log monitor": {"short": "Prod", "extra": "x" * 10}}}))
        self.assertEqual(filers.load_catalog(self.path)["filers"]["prod log monitor"]["short"], "Prod")


class TestFilerRowPrefixSource(unittest.TestCase):
    def setUp(self):
        self.app = (ROOT / "static" / "app.js").read_text(encoding="utf-8")

    def test_row_renders_prefix_before_title(self):
        self.assertIn("_workersFilerPrefix(item, ref, title)", self.app)
        self.assertIn("+ filerHtml + titleHtml +", self.app)

    def test_prefix_replaces_the_routines_own_title_tag(self):
        self.assertIn("_filerStripTitle(hit.entry, title)", self.app)
        self.assertIn("title = filer.title;", self.app)

    def test_card_opens_on_hover_and_tap_without_opening_the_row(self):
        start = self.app.index("// Tap (phones) or click toggles the card")
        block = self.app[start:start + 600]
        self.assertIn("ev.stopPropagation()", block)
        self.assertIn("}, true);", self.app[start:start + 900])

    def test_server_route_exists(self):
        server = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn('elif path == "/api/filers":', server)


if __name__ == "__main__":
    unittest.main()
