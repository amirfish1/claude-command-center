"""Start apps without waiting for their surrounding dashboard panels."""

import json
import re
from functools import lru_cache
from html.parser import HTMLParser

from .bounded_cache import ByteBudgetCache
from .conversation_assets import SCRIPT_NAME, STYLE_NAME, SCRIPTS, EXTENSIONS, DEFERRED, STYLES


_JSON_ELEMENTS = ByteBudgetCache(max_bytes=16 << 20, max_entries=32)


# Keep the renderer, composer, speech, recovery and conversation extensions on
# the same source as the dashboard. These modules only serve hidden panels.
_PANEL_ASSETS = (
    "settings-", "free-settings", "free-key-wizard", "domestic-providers",
    "onboarding/", "savings", "headroom-bars", "sidebar-", "federated-sidebar",
    "phone-access", "cloud-relay", "config-consent", "queue-attention",
    "q2-worker-idle", "wt-log-bursts",
    "router-detected", "queue-policy", "voice-setup", "engine-connection",
    "service-connections", "mobile-ticket-record",
    "leftover", "runaway", "scheduled-jobs", "jobs-tab", "decision-tab",
    "first-task", "issue-flow", "star-ask", "oncall", "share-run", "app-rail", "app-shell-",
    "archive-boot.js", "client-build", "dashboard-chrome",
)
_SCRIPT = re.compile(
    r'^\s*<script src="/static/([^"?]+)(?:\?[^"\n]*)?"[^>]*></script>', re.M)
_STYLE = re.compile(
    r'^\s*<link rel="stylesheet" href="/static/([^"?]+)(?:\?[^"\n]*)?"[^>]*>', re.M)
_ALL_SCRIPTS = re.compile(r'<script\b([^>]*)>(.*?)</script\s*>', re.S | re.I)
_BODY_CLASS = re.compile(r'(^[ \t]*<body\b[^>]*?[ \t]class=")([^"]*)("[^>]*>)', re.M)


class _DashboardPanels(HTMLParser):
    """Locate complete hidden dashboard trees without copying pane markup."""
    _VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())

    def __init__(self, html, *, sidebar=True, panel_ids=None):
        super().__init__()
        self.sidebar = sidebar
        self.panel_ids = (frozenset(("settingsModal", "kanbanLayout", "cccLoadingOverlay"))
                          if panel_ids is None else panel_ids)
        self.offsets = [0]
        self.offsets.extend(match.end() for match in re.finditer("\n", html))
        self.stack = []
        self.ranges = []
        self.feed(html)

    def _source_offset(self):
        line, column = self.getpos()
        return self.offsets[line - 1] + column

    def handle_starttag(self, tag, attributes):
        if tag in self._VOID:
            return
        attrs = dict(attributes)
        panel = (tag == "div" and ((self.sidebar and attrs.get("class") == "sidebar")
                 or attrs.get("id") in self.panel_ids))
        self.stack.append((tag, self._source_offset() if panel else None))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] != tag:
                continue
            for _, start in self.stack[index:]:
                if start is not None:
                    self.ranges.append((start, self._source_offset() + len(tag) + 3))
            del self.stack[index:]
            break


@lru_cache(maxsize=2)
def conversation_page(html):
    """Compose shared markup and controllers without the dashboard entry."""
    def keep(match):
        return "" if match[1].startswith(_PANEL_ASSETS) else match[0]

    html = _STYLE.sub(keep, _SCRIPT.sub(keep, html))
    html = html.replace('href="/static/app.css"', f'href="/static/{STYLE_NAME}"')
    panels = _DashboardPanels(html).ranges
    # A changed template must fall back to the full shared page, never remove
    # a partial tree. The composer and all its dialogs remain original markup.
    placeholders = ""
    if len(panels) == 4:
        for start, end in sorted(panels, reverse=True):
            html = html[:start] + html[end:]
        placeholders = '<div id="convList" hidden></div><input id="convSearch" hidden>'
    html = _BODY_CLASS.sub(
        lambda match: (match[1] + match[2] + ' conversation-popout ccc-app-embed'
                       + match[3] + placeholders), html, count=1)
    # Start the bounded read and renderer download ahead of optional assets.
    html = html.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n'
                        '<script src="/static/app-embed-boot.js"></script>\n'
                        f'<link rel="preload" as="script" fetchpriority="high" href="/static/{SCRIPT_NAME}">', 1)
    # Unknown script types retain the stamped dependency URL without loading
    # it. The app host loads the canonical details controller on an action.
    for name in ("details", "issues"):
        html = html.replace(f'<script src="/static/conversation-{name}.js"></script>',
                            '<script type="application/ccc-dependency" '
                            f'data-ccc-conversation-{name} src="/static/conversation-{name}.js"></script>')
    # The native modules stay canonical source files for both hosts. Combine
    # their delivery so a cold app does not queue twenty separate requests.
    html = _SCRIPT.sub(lambda match: "" if match[1] in SCRIPTS else match[0], html)
    html = html.replace('<script src="/static/app.js"></script>',
                        f'<script src="/static/{SCRIPT_NAME}" fetchpriority="high"></script>')
    # Coalesce the remaining controls without changing their execution phase
    # or CSS cascade. Keep the early recovery transport and popup helper early.
    def bundled_assets(pattern, names, bundle, tag):
        seen = False
        def replace(match):
            nonlocal seen
            if match[1] not in names:
                return match[0]
            if seen:
                return ""
            seen = True
            return "\n" + tag.format(bundle=bundle)
        return pattern.sub(replace, html)

    html = bundled_assets(_SCRIPT, EXTENSIONS, "conversation-extensions.js",
                          '<script src="/static/{bundle}"></script>')
    html = bundled_assets(_SCRIPT, DEFERRED, "conversation-deferred.js",
                          '<script src="/static/{bundle}" defer></script>')
    html = bundled_assets(_STYLE, STYLES, "conversation-extensions.css",
                          '<link rel="stylesheet" href="/static/{bundle}">')
    return html


def _json_element(element_id, data, *, source=None):
    # Mutable values are serialized before lookup. A child document already
    # has immutable inputs that can key the same bounded cache.
    text = json.dumps(data) if source is None else None
    key = (element_id, text) if source is None else (element_id, *source)
    element = _JSON_ELEMENTS.get(key)
    if element is None:
        if text is None:
            text = json.dumps(data)
        escaped = text.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
        element = f'<script type="application/json" id="{element_id}">{escaped}</script>'
        # Allow four bytes per character for the retained inputs and result.
        _JSON_ELEMENTS.put(key, element, 4 * (sum(map(len, key)) + len(element)))
    return element


def _insert_json_element(html, element):
    head = re.search(r"<head\b[^>]*>", html, re.I)
    if head:
        return html[:head.end()] + element + html[head.end():]
    return element + html


def application_document(html, element_id, url, document):
    """Carry a current canonical child page in its no-store parent response."""
    element = _json_element(element_id, {"url": url, "html": document}, source=(url, document))
    return _insert_json_element(html, element)


def application_json(html, element_id, data):
    """Carry escaped, inert bootstrap data in a current application page."""
    return _insert_json_element(html, _json_element(element_id, data))


_KIT_REF = re.compile(r'/static/app-kit\.js')


def with_app_kit(html, app_id, drawer=False):
    """Give every user app the agent pane, even a page that never added the kit.

    Pages that already load the kit (statically or from their own script)
    are left alone. With ``drawer`` (an app with "agent": false in its
    app.json) the page keeps its layout and gets an Agent button instead.
    """
    if _KIT_REF.search(html) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", str(app_id)):
        return html
    layout = ' data-layout="drawer"' if drawer else ""
    tag = f'<script src="/static/app-kit.js" data-app="{app_id}"{layout} defer></script>'
    close = re.search(r"</head\s*>", html, re.I)
    if close:
        return html[:close.start()] + tag + html[close.start():]
    return tag + html


def application_page(html, app_id, agent_id=None, kit_url="/static/app-kit.js"):
    """Give the shared kit its current agent without another network read."""
    if agent_id is None:
        return html
    agent_id = str(agent_id)
    if agent_id and not re.fullmatch(r"[A-Za-z0-9_.:-]{1,200}", agent_id):
        return html

    # Apps can append the kit dynamically after their own data loads. Keep
    # its metadata separate from the script tag so both loading styles work.
    metadata = _json_element("cccAppAgent", {"app": app_id, "session_id": agent_id})
    if not kit_url.startswith("data:"):
        metadata += f'<link rel="preload" as="script" href="{kit_url}">'
    if agent_id:
        metadata += (f'<link rel="preload" as="script" href="/static/{SCRIPT_NAME}">'
                     f'<link rel="preload" as="style" href="/static/{STYLE_NAME}">')
    html = re.sub(r'(["\'])/static/app-kit\.js\1',
                  lambda match: match[1] + kit_url + match[1], html)
    head = re.search(r"<head\b[^>]*>", html, re.I)
    if head:
        return html[:head.end()] + metadata + html[head.end():]
    return metadata + html


@lru_cache(maxsize=2)
def _application_shell_template(html):
    """Transform the shared template once, rather than on each app reload."""
    # Keep the standalone rail's source controls, but fetch the conversation
    # workspace, settings and board when the dashboard controllers are requested.
    # An unexpected template retains its full markup rather than a partial
    # panel. The normal dashboard remains the single source of these trees.
    panel_ids = frozenset(("cccDashboardMain", "settingsModal", "kanbanLayout"))
    panels = _DashboardPanels(html, sidebar=False, panel_ids=panel_ids).ranges
    identified = [(start, end, re.search(r'\bid="([^"]+)"', html[start:html.index('>', start)]))
                  for start, end in panels]
    if (len(identified) == len(panel_ids) and
            {match[1] for _, _, match in identified if match} == panel_ids and
            all(left[1] <= right[0] for left, right in zip(sorted(panels), sorted(panels)[1:]))):
        for start, end, match in sorted(identified, reverse=True):
            panel_id = match[1]
            html = (html[:start] + '<template data-ccc-dashboard-panel="' + panel_id
                    + '"></template>' + html[end:])

    def nonblocking(match):
        return match[0].replace('href=', 'data-ccc-href=', 1).replace(
            'rel="stylesheet"', 'rel="stylesheet" media="print" '
            'onload="this.media=\'all\'"', 1)

    def hold_script(match):
        attributes, code = match.groups()
        if '/static/app-shell-boot.js' in attributes or re.search(r'\btype=', attributes):
            return match[0]
        return f'<script type="application/ccc-dashboard"{attributes}>{code}</script>'

    html = _STYLE.sub(nonblocking, html)
    html = _ALL_SCRIPTS.sub(hold_script, html)
    html = html.replace('</head>',
                        '<script src="/static/app-shell-assets.js" defer></script>\n</head>', 1)
    html = html.replace('<html lang="en">',
                        '<html lang="en" class="ccc-app-starting">', 1)
    # The frame has its own styles. Hide only the unfinished dashboard,
    # not the app or standalone navigation, until dashboard controls are used.
    return html.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n'
                        '<style>html.ccc-app-starting {background:#0f1115}'
                        'html.ccc-app-starting body > :not(script):not(style)'
                        ':not(#cccMobileAppFrame):not(.ccc-side-nav):not(.ccc-rail-resizer)'
                        ':not(.ccc-report-flag):not(.ccc-account-wrap):not(.ccc-account-pop)'
                        ' {visibility:hidden}</style>', 1)


def application_shell_page(html, selected_app=None):
    """Let an app paint while its surrounding dashboard is still loading."""
    html = _application_shell_template(html)
    if selected_app:
        data = {key: selected_app[key] for key in
                ("id", "nav", "url", "label", "icon", "enabled") if key in selected_app}
        html = html.replace('<script src="/static/app-shell-boot.js">',
                            _json_element("cccAppStartup", data)
                            + '\n<script src="/static/app-shell-boot.js">', 1)
    return html
