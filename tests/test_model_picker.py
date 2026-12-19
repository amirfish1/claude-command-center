"""Tests for the quick model picker above the composer."""

from tests.dashboard_source import dashboard_source
import json
import pathlib
import tempfile
import unittest
from unittest.mock import patch

import server

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
INDEX_HTML = PROJECT_ROOT / "static" / "index.html"
APP_CSS = PROJECT_ROOT / "static" / "app.css"
APP_JS = PROJECT_ROOT / "static" / "app.js"


class TestModelPickerContracts(unittest.TestCase):
    def test_fresh_install_uses_only_enabled_installed_spawn_defaults(self):
        defaults = {"engine": "codex", "models": {"codex": "configured-model", "claude": ""},
                    "disabled_engines": ["kimi"]}
        inventory = {"engines": [
            {"engine": "claude", "installed": True, "kind": "spawn"},
            {"engine": "codex", "installed": True, "kind": "spawn"},
            {"engine": "kimi", "installed": True, "kind": "spawn"},
            {"engine": "cursor", "installed": False, "kind": "spawn"},
            {"engine": "copilotchat", "installed": True, "kind": "readonly"},
        ]}
        with tempfile.TemporaryDirectory() as tmpdir:
            history = pathlib.Path(tmpdir) / "history.json"
            with patch.object(server, "MODEL_PICKER_HISTORY_FILE", history), \
                 patch.object(server, "_mine_real_model_history_last_7_days", return_value=[]), \
                 patch.object(server, "_load_spawn_defaults", return_value=defaults), \
                 patch.object(server, "_engines_installed", return_value=inventory):
                picks = server.get_model_picker_picks()
                self.assertEqual([(p["engine"], p["model"]) for p in picks],
                                 [("codex", "configured-model"), ("claude", "")])
                self.assertTrue(all(p["count"] == 0 for p in picks))
                self.assertFalse(history.exists(), "Defaults must not become fabricated history")
                server.record_model_picker_pick("claude", "sonnet-5")
                self.assertEqual(server.get_model_picker_picks()[0]["model"], "sonnet-5")

    def test_dom_and_css_contracts(self):
        index_html = INDEX_HTML.read_text(encoding="utf-8")
        self.assertIn('id="convModelPickerStrip"', index_html)
        self.assertIn('id="nsModelPickerPills"', index_html)

        app_css = APP_CSS.read_text(encoding="utf-8")
        self.assertIn('.conv-model-picker-strip', app_css)
        self.assertIn('.conv-pane > .conv-model-picker-strip', app_css)

        app_js = dashboard_source(APP_JS)
        self.assertIn('fetchModelPickerPicksFromServer', app_js)
        self.assertIn('/api/model-picker/picks', app_js)
        self.assertIn('/api/model-picker/record', app_js)
        self.assertIn('convModelPickerStrip', app_js)

    def test_opus_5_5_is_available_across_model_picker_surfaces(self):
        self.assertIn("opus-5-5", server._ENGINE_KNOWN_MODELS["claude"])
        self.assertTrue(server._claude_model_supports_1m("claude-opus-5-5"))
        self.assertIn("claude-opus-5-5", {model["id"] for model in server._CLAUDE_ANTHROPIC_MODELS})
        app_js = dashboard_source(APP_JS)
        self.assertIn("{ id: 'opus-5-5'", app_js)
        self.assertIn("label: 'Opus 5.5'", app_js)

    def test_gemini_4_carbon_is_available_across_antigravity_surfaces(self):
        for level in ("High", "Medium", "Low"):
            label = f"Gemini 4 Carbon ({level})"
            slug = f"gemini-4-carbon-{level.lower()}"
            self.assertIn(label, server._ENGINE_KNOWN_MODELS["antigravity"])
            self.assertEqual(server._antigravity_model_settings_label(slug), label)
        self.assertEqual(
            server._antigravity_model_settings_label("gemini-4-carbon"),
            "Gemini 4 Carbon (High)",
        )
        app_js = dashboard_source(APP_JS)
        self.assertIn("{ id: 'Gemini 4 Carbon (High)', label: 'Gemini 4 Carbon (High)' }", app_js)
        self.assertIn("{ id: 'Gemini 4 Carbon (Medium)', label: 'Gemini 4 Carbon (Medium)' }", app_js)
        self.assertIn("{ id: 'Gemini 4 Carbon (Low)', label: 'Gemini 4 Carbon (Low)' }", app_js)

    def test_gemini_4_neon_is_available_across_antigravity_surfaces(self):
        app_js = dashboard_source(APP_JS)
        for level in ("High", "XHigh", "Medium", "Low"):
            label = f"Gemini 4 Neon ({level})"
            self.assertIn(label, server._ENGINE_KNOWN_MODELS["antigravity"])
            self.assertEqual(
                server._antigravity_model_settings_label(f"gemini-4-neon-{level.lower()}"),
                label,
            )
            self.assertEqual(server._antigravity_model_settings_label(label), label)
            self.assertIn(f"{{ id: '{label}', label: '{label}' }}", app_js)
        self.assertEqual(server._antigravity_model_settings_label("gemini-4-neon"),
                         "Gemini 4 Neon (High)")

    def test_gemini_4_hydrogen_is_available_across_antigravity_surfaces(self):
        app_js = dashboard_source(APP_JS)
        for level in ("High", "Medium", "Low"):
            label = f"Gemini 4 Hydrogen ({level})"
            self.assertIn(label, server._ENGINE_KNOWN_MODELS["antigravity"])
            self.assertEqual(
                server._antigravity_model_settings_label(f"gemini-4-hydrogen-{level.lower()}"),
                label,
            )
            self.assertEqual(
                server._antigravity_model_settings_label(f"gemini-hydrogen-{level.lower()}"),
                label,
            )
            self.assertEqual(server._antigravity_model_settings_label(label), label)
            self.assertEqual(
                server._antigravity_model_settings_label(f"Gemini Hydrogen ({level})"),
                label,
            )
            self.assertIn(f"{{ id: '{label}', label: '{label}' }}", app_js)
        self.assertEqual(server._antigravity_model_settings_label("gemini-4-hydrogen"),
                         "Gemini 4 Hydrogen (High)")
        self.assertEqual(server._antigravity_model_settings_label("gemini-hydrogen"),
                         "Gemini 4 Hydrogen (High)")

    def test_antigravity_xhigh_clamps_to_high_where_agy_has_no_xhigh(self):
        # CCC-942: agy 1.6.1 offers xhigh only for Neon and Helium. An unknown
        # label made agy silently fall back to Gemini 4 Carbon (Medium).
        app_js = dashboard_source(APP_JS)
        self.assertNotIn("Gemini 4 Hydrogen (XHigh)", server._ENGINE_KNOWN_MODELS["antigravity"])
        self.assertNotIn("Gemini 4 Hydrogen (XHigh)", app_js)
        for raw in ("Gemini 4 Hydrogen (XHigh)", "Gemini Hydrogen (XHigh)",
                    "Gemini Hydrogen (Extra High)", "gemini-4-hydrogen-xhigh",
                    "gemini-4-hydrogen-extra-high", "gemini-hydrogen-xhigh"):
            self.assertEqual(server._antigravity_model_settings_label(raw),
                             "Gemini 4 Hydrogen (High)", raw)
        for family in ("Carbon", "Argon"):
            self.assertEqual(server._antigravity_model_settings_label(f"Gemini 4 {family} (XHigh)"),
                             f"Gemini 4 {family} (High)")
        self.assertEqual(server._antigravity_model_settings_label("Gemini 3.7 Flash (XHigh)"),
                         "Gemini 3.7 Flash (High)")
        # Models whose agy ladder really has xhigh keep it.
        self.assertEqual(server._antigravity_model_settings_label("Gemini 4 Neon (XHigh)"),
                         "Gemini 4 Neon (XHigh)")
        self.assertEqual(server._antigravity_model_settings_label("Gemini Helium (XHigh)"),
                         "Gemini Helium (XHigh)")
        # Old picks and catalog snapshots holding the bad label are dropped.
        self.assertTrue(server._retired_picker_model("Gemini 4 Hydrogen (XHigh)"))
        self.assertTrue(server._retired_picker_model("gemini-hydrogen-extra-high"))
        self.assertFalse(server._retired_picker_model("Gemini 4 Hydrogen (High)"))
        self.assertFalse(server._retired_picker_model("Gemini 4 Neon (XHigh)"))
        for entry in server._ENGINE_KNOWN_MODELS["antigravity"]:
            if "XHigh" in entry:
                self.assertTrue(entry.startswith("Gemini 4 Neon"), entry)

    def test_record_and_get_model_picker_picks(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_history = pathlib.Path(tmpdir) / "model-picker-history.json"
            with patch.object(server, "MODEL_PICKER_HISTORY_FILE", tmp_history),                  patch.object(server, "_mine_real_model_history_last_7_days", return_value=[]):
                server.record_model_picker_pick("claude", "opus-5", "high")
                server.record_model_picker_pick("claude", "opus-5", "high")
                server.record_model_picker_pick("codex", "gpt-5.6-terra", "")

                picks = server.get_model_picker_picks()
                self.assertGreaterEqual(len(picks), 2)
                # Most recently recorded pick is first
                top = picks[0]
                self.assertEqual(top["engine"], "codex")
                self.assertEqual(top["model"], "gpt-5.6-terra")

                second = picks[1]
                self.assertEqual(second["engine"], "claude")
                self.assertEqual(second["model"], "opus-5")
                self.assertEqual(second["effort"], "high")
                self.assertEqual(second["count"], 2)

                # If antigravity was used, next time it remains in top 8
                server.record_model_picker_pick("antigravity", "Gemini 3.8 Flash (High)", "")
                server.record_model_picker_pick("claude", "opus-5", "high")
                updated_picks = server.get_model_picker_picks()
                engines = [p["engine"] for p in updated_picks[:8]]
                self.assertIn("antigravity", engines)


if __name__ == "__main__":
    unittest.main()
