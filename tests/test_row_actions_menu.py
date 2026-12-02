"""The sidebar row menu keeps primary actions and disclosure in an anchored dropdown."""
import re
import unittest
from pathlib import Path

from tests.dashboard_source import dashboard_source

STATIC = Path(__file__).resolve().parent.parent / "static"


class RowActionsMenuTest(unittest.TestCase):
    def test_open_state_is_an_anchored_labelled_dropdown(self):
        css = (STATIC / "app.css").read_text()
        block = re.search(
            r"\.conv-item\.is-actions-open \.conv-row-actions:not\(:empty\) \{(.*?)\}", css, re.S)
        self.assertIsNotNone(block)
        body = block.group(1)
        self.assertIn("position: fixed", body)
        self.assertIn("var(--ca-top", body)
        self.assertIn("var(--ca-right", body)
        self.assertIn("flex-direction: column", body)
        self.assertIn("overflow-y: auto", body)
        self.assertIn("content: attr(aria-label);", css)

    def test_kebab_stays_visible_while_open(self):
        css = (STATIC / "app.css").read_text()
        self.assertRegex(
            css, r"\.conv-item\.is-actions-open \.conv-row-hover-slot \{\s*opacity: 1;")

    def test_js_anchors_menu_and_distinguishes_sidebar_from_menu_scroll(self):
        js = dashboard_source(STATIC / "app.js")
        self.assertIn("setProperty('--ca-top'", js)
        self.assertIn("setProperty('--ca-right'", js)
        self.assertIn("if (row) positionRowActions(row);", js)
        self.assertIn("if (!row.querySelector('.conv-row-actions').contains(ev.target)) closeRowActions(row);", js)

    def test_archive_pin_and_copy_are_available_before_more_actions(self):
        js = (STATIC / "app.js").read_text(encoding="utf-8")
        self.assertIn(
            """'<div class="conv-row-actions">' + lifecycleButtons + startBtn + pinBtn + sessionIdChipHtml""",
            js)
        self.assertIn(
            """'<details class="conv-row-more-actions"><summary>More actions</summary>' + extraRowActions""",
            js)


if __name__ == "__main__":
    unittest.main()
