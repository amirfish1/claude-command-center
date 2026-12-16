"""The app pane shares conversation controls without loading hidden panels."""

from html.parser import HTMLParser
from pathlib import Path

import json

from ccc_server.app_embed import application_page, application_shell_page, conversation_page
from ccc_server.conversation_assets import BUNDLES


SOURCE = (Path(__file__).resolve().parents[1] / "static/index.html").read_text()


class Assets(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.scripts = []
        self.template_depth = 0
        self.template_scripts = []
        self.ids = set()
        self.body_classes = set()
        self.feed(html)

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == "template":
            self.template_depth += 1
        if tag == "script" and attrs.get("src"):
            scripts = self.template_scripts if self.template_depth else self.scripts
            scripts.append(attrs["src"])
        if attrs.get("id"):
            self.ids.add(attrs["id"])
        if tag == "body":
            self.body_classes.update(attrs.get("class", "").split())

    def handle_endtag(self, tag):
        if tag == "template":
            self.template_depth -= 1


def test_embed_preserves_all_shared_controls_and_conversation_extensions():
    before = Assets(SOURCE)
    after = Assets(conversation_page(SOURCE))
    assert {'convInput', 'convInputBar', 'conversationsView', 'convList', 'convSearch',
            'folderPickerBackdrop', 'bridgeRecoveryBackdrop', 'chatFindModal',
            'voiceModal', 'promptModal'} <= after.ids
    assert {'settingsModal', 'settingsRail', 'kanbanLayout', 'sidebarNewBtn'}.isdisjoint(after.ids)
    assert len(after.ids) < len(before.ids)
    shared_pane = SOURCE[SOURCE.index('  <div class="main" id="cccDashboardMain">'):
                         SOURCE.index('  <!-- ── Split Kanban Layout')]
    assert shared_pane in conversation_page(SOURCE)
    delivered = {source for url in after.scripts
                 for source in BUNDLES.get(url.removeprefix("/static/"), (url.removeprefix("/static/"),))}
    for name in ("conversation-entry", "notify", "browser-voice", "codex-live-source",
                 "question-tags", "restart-transport", "restart-recovery", "session-recaps",
                 "free-runtime", "free-router", "queue-ticket-submit", "limit-failover"):
        assert f"{name}.js" in delivered
    assert "/static/app.js" not in after.scripts
    assert "archive-boot.js" not in delivered
    assert "cccLoadingOverlay" not in after.ids
    assert len(after.scripts) < len(before.scripts) / 2
    assert not any("settings-" in url or "onboarding/" in url for url in after.scripts)


def test_embed_boot_precedes_renderer_and_keeps_icon_markup_intact():
    html = conversation_page(SOURCE)
    assert html.index('/static/app-embed-boot.js') < html.index('/static/conversation-app.js')
    assert '<link rel="preload" as="script" fetchpriority="high" href="/static/conversation-app.js">' in html
    icon = next(line for line in SOURCE.splitlines() if 'rel="icon"' in line)
    assert icon in html
    assert Assets(html).body_classes == Assets(SOURCE).body_classes | {
        'conversation-popout', 'ccc-app-embed', 'voice-call-btn-off',
    }


def test_app_shell_keeps_navigation_and_holds_surrounding_assets():
    html = application_shell_page(SOURCE)
    assert {'settingsModal', 'settingsRail', 'kanbanLayout', 'cccDashboardMain',
            'convInput'}.isdisjoint(Assets(html).ids)
    assert {'settingsBtn', 'cccLoadingOverlay', 'convList'} <= Assets(html).ids
    assert '<template data-ccc-dashboard-panel="cccDashboardMain"></template>' in html
    assert '<template data-ccc-dashboard-panel="settingsModal"></template>' in html
    assert '<template data-ccc-dashboard-panel="kanbanLayout"></template>' in html
    assert len(html) < len(SOURCE) - 60000
    source = Assets(SOURCE)
    shell = Assets(html)
    assert [url for url in shell.scripts if 'app-shell-assets.js' not in url] == source.scripts
    assert '/static/settings-health.js' in source.template_scripts
    assert not shell.template_scripts
    assert html.index('/static/app-shell-boot.js') < html.index('rel="stylesheet"')
    assert 'class="ccc-app-starting"' in html
    assert ':not(#cccMobileAppFrame):not(.ccc-side-nav)' in html
    for line in html.splitlines():
        if 'rel="stylesheet"' in line:
            assert 'media="print"' in line
            assert 'onload=' in line
            if '/static/' in line:
                assert 'data-ccc-href=' in line
    main = next(line for line in html.splitlines() if 'href="/static/app.css"' in line)
    assert "ccc-app-starting" not in main
    assert '<script type="application/ccc-dashboard" src="/static/app.js">' in html
    assert '<script src="/static/app-shell-boot.js">' in html
    assert '<script src="/static/app-shell-assets.js" defer>' in html


def test_changed_panel_structure_falls_back_without_cutting_partial_markup():
    changed = SOURCE.replace('id="kanbanLayout"', 'id="changedLayout"')
    assert Assets(conversation_page(changed)).ids == Assets(changed).ids
    assert Assets(application_shell_page(changed)).ids == Assets(changed).ids


def test_shell_discovery_data_cannot_escape_its_json_element():
    app = {"id": "demo", "nav": "/view/demo", "label": '</script><script>alert(1)</script>'}
    html = application_shell_page(SOURCE, selected_app=app)
    start = html.index('<script type="application/json" id="cccAppStartup">')
    data = html[start:].split('>', 1)[1].split('</script>', 1)[0]
    assert json.loads(data) == app
    assert "<" not in data
    assert start < html.index('src="/static/app-shell-boot.js"')


def test_agent_metadata_works_for_static_and_dynamic_shared_kit_loaders():
    html = """<script src='/static/app-kit.js' data-app="demo"></script>
<script src="/static/other.js"></script>"""
    result = application_page(html, "demo", "session:test")
    assert json.loads(result.split('>', 1)[1].split('</script>', 1)[0]) == {
        "app": "demo", "session_id": "session:test"}
    assert '<script src="/static/other.js"></script>' in result
    assert application_page(html, "demo", None) == html
    assert application_page(html, "demo", '\"><script>') == html
    assert '"session_id": ""' in application_page(html, "demo", "")
    dynamic = "<head></head><script>const s=document.createElement('script');s.src='/static/app-kit.js';document.head.appendChild(s)</script>"
    result = application_page(dynamic, "demo", "current", "/static/app-kit.js?v=123")
    assert "s.src='/static/app-kit.js?v=123'" in result
    assert result.index('id="cccAppAgent"') < result.index('s.src=')


def test_with_app_kit_adds_the_kit_to_a_page_without_it():
    from ccc_server.app_embed import with_app_kit
    page = "<html><head><title>P</title></head><body><iframe src='/proxy/p/'></iframe></body></html>"
    out = with_app_kit(page, "portfolio")
    assert '<script src="/static/app-kit.js" data-app="portfolio" defer></script></head>' in out
    # The normal page pipeline then gives it the current agent.
    assert 'id="cccAppAgent"' in application_page(out, "portfolio", "abc")


def test_with_app_kit_leaves_pages_that_load_the_kit_alone():
    from ccc_server.app_embed import with_app_kit
    static = '<head></head><script src="/static/app-kit.js" data-app="x" data-ready="event"></script>'
    dynamic = "<head></head><script>s.src='/static/app-kit.js'</script>"
    assert with_app_kit(static, "x") == static
    assert with_app_kit(dynamic, "x") == dynamic
    assert with_app_kit("<p>hi</p>", 'bad"id') == "<p>hi</p>"
    assert with_app_kit("<p>hi</p>", "x").startswith('<script src="/static/app-kit.js"')


def test_with_app_kit_drawer_keeps_the_page_layout():
    from ccc_server.app_embed import with_app_kit
    out = with_app_kit("<head></head>", "demo", drawer=True)
    assert 'data-app="demo" data-layout="drawer" defer' in out


def test_page_app_gets_an_agent_folder_without_changing_its_page(tmp_path):
    from ccc_server import app_routines
    app = {"id": "savings", "label": "Savings", "icon": "$", "url": "/savings"}
    app_routines.create_page_app(app, "/repo", tmp_path)
    folder = tmp_path / "savings"
    assert app_routines.app_dir("savings", tmp_path) == folder
    assert not (folder / "index.html").exists()
    assert "/repo" in (folder / "CLAUDE.md").read_text()
    (folder / "app.json").write_text('{"label": "Mine"}')
    app_routines.create_page_app(app, "/repo", tmp_path)
    assert (folder / "app.json").read_text() == '{"label": "Mine"}'


def test_builtin_app_pages_offer_the_agent():
    from pathlib import Path
    static = Path(__file__).resolve().parents[1] / "static"
    pages = {"apps-home.html": "apps", "q2.html": "queues", "decision-guide.html": "decision-guide",
             "spawn-ledger.html": "spawn-ledger", "savings.html": "savings",
             "canvas.html": "pipeline-canvas", "allowances/index.html": "allowances",
             "client-conversations/index.html": "client-conversations"}
    for page, app in pages.items():
        assert f'data-app="{app}" data-layout="drawer"' in (static / page).read_text(), page
