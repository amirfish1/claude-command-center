"""Contracts for the new-session model panel floating over the folder row (CCC-734).

The panel opens above the composer strip and overlaps the new-session folder
chips row. If either the stacking order, the strip's scroll clip or the
mid-width chip scroller wins, the engine/model/effort selects end up hidden.
"""

import pathlib
import re
import unittest


PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
APP_CSS = PROJECT_ROOT / "static" / "app.css"


def _rule_body(css, selector):
    match = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", css)
    if not match:
        raise AssertionError("missing rule: " + selector)
    return match.group(1)


def _z_index(body):
    match = re.search(r"z-index:\s*(\d+)", body)
    if not match:
        raise AssertionError("rule has no numeric z-index")
    return int(match.group(1))


class TestNewSessionModelPanelLayering(unittest.TestCase):
    def setUp(self):
        self.css = APP_CSS.read_text(encoding="utf-8")

    def test_panel_paints_above_the_new_session_folder_row(self):
        panel = _rule_body(self.css, "#nsModelOverrides:not(.is-legacy) > .ns-model-panel")
        # Every standalone rule for the folder row, at any breakpoint.
        folder_rows = re.findall(r"(?m)^\s*\.conv-input-context\.is-new-session\s*\{([^}]*)\}", self.css)
        folder_z = [int(z) for body in folder_rows for z in re.findall(r"z-index:\s*(\d+)", body)]
        self.assertTrue(folder_z)
        self.assertGreater(_z_index(panel), max(folder_z))

    def test_open_panel_is_not_clipped_by_the_scrolling_strip(self):
        body = _rule_body(
            self.css,
            ".conv-model-picker-strip:has(> #nsModelOverrides[open]:not(.is-legacy))",
        )
        self.assertIn("overflow: visible !important", body)

    def test_only_the_ranked_list_scrolls_so_selects_stay_visible(self):
        panel = _rule_body(self.css, "#nsModelOverrides:not(.is-legacy) > .ns-model-panel")
        self.assertIn("display: flex", panel)
        self.assertIn("flex-direction: column", panel)
        self.assertIn("var(--ns-panel-bottom", panel)
        inner = _rule_body(
            self.css,
            "#nsModelOverrides:not(.is-legacy) > .ns-model-panel > .conv-model-picker-inner",
        )
        self.assertIn("overflow-y: auto", inner)
        self.assertIn("min-height: 0", inner)

    def test_ranked_rows_stack_at_mid_widths(self):
        block = re.search(
            r"ranked rows must stay a stacked.*?@media \(max-width: 1200px\) and \(pointer: coarse\), \(max-width: 700px\) \{(.*?)\n\}",
            self.css,
            re.S,
        )
        self.assertIsNotNone(block)
        self.assertIn("flex-wrap: wrap !important", block.group(1))
        self.assertIn("flex: 1 0 100%", block.group(1))


if __name__ == "__main__":
    unittest.main()
