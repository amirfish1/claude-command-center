"""Hebrew markdown lists must flip as a whole, not just their items."""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SCRIPT = r"""
require(process.argv[1]);
const r = globalThis.CCCConversationText.createRenderer({
  cleanIssuePrompt: x => x, sidebarRowDisplayTitle: x => x,
  shortSessionId: x => x, sessionCompletionDetails: () => null,
});
process.stdout.write(JSON.stringify(r.renderMarkdown(process.argv[2])));
"""


def render(md):
    out = subprocess.run(
        ["node", "-e", SCRIPT, str(ROOT / "static" / "conversation-text.js"), md],
        check=True, capture_output=True, text=True,
    ).stdout
    return json.loads(out)


def test_hebrew_lists_are_rtl_as_a_whole():
    html = render("1. מה אנחנו עושים\n\nפסקה.\n\n- שורה ראשונה\n- שורה שנייה")
    assert '<ol dir="rtl"' in html
    assert '<ul dir="rtl"' in html
    assert '<li dir="auto"' in html


def test_english_list_stays_ltr():
    assert '<ul dir="ltr">' in render("- first item\n- second")


def test_leading_quote_entity_does_not_count_as_latin():
    assert '<ul dir="rtl">' in render('- "כן" או "לא"')


def test_ordered_list_start_attribute_survives():
    html = render("1. א\n\nפסקה.\n\n2. ב")
    assert '<ol dir="rtl" start="2">' in html
