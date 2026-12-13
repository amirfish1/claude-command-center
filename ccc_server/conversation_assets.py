"""Deliver canonical conversation controllers together, without generated copies."""

import hashlib
import re

from .asset_versions import STATIC_ASSET_VERSIONS


SCRIPT_NAME = "conversation-app.js"
STYLE_NAME = "conversation-base.css"
DASHBOARD_SCRIPT = "dashboard-startup.js"
DASHBOARD_DEPENDENCIES = "dashboard-dependencies.js"
DASHBOARD_CORE = "dashboard-conversation-core.js"
DASHBOARD_CONVERSATION_UI = "dashboard-conversation-ui.js"
DASHBOARD_APP = "dashboard-app.js"
SCRIPTS = tuple("conversation-" + name + ".js" for name in (
    "state", "text", "selection", "events", "composer", "transport", "content",
    "panes", "input", "core", "defaults", "preferences", "bootstrap",
    "annotations", "chrome", "controls", "interactions", "services", "views",
    "host", "entry",
))
# Keep the scripts that register synchronous application dependencies in their
# original execution order. Deferred scripts and inline markup keep their tags.
_DASHBOARD_BEFORE_CORE = (
    "claude-reauth.js", "phone-access.js", "sidebar-navigation.js",
    "q2-worker-idle.js", "wt-log-bursts.js", "ticket-prose.js", "block-params.js",
    "fx.js", "free-router.js", "savings.js",
    "free-runtime.js", "notify.js", "browser-voice.js", "settings-actions.js",
    "settings-context.js", "settings-launch-preview.js", "choice-eligibility.js",
    "settings-routing-policy.js", "voice-setup.js", "engine-connection.js",
    "queue-ticket-submit.js", "conversation-details.js",
    "conversation-issues.js",
)
_CORE_INDEX = SCRIPTS.index("conversation-core.js")
# Independent URLs keep a change in the app or conversation core from
# invalidating the entire workspace download.
_DASHBOARD_GROUPS = {
    DASHBOARD_DEPENDENCIES: (*_DASHBOARD_BEFORE_CORE, *SCRIPTS[:_CORE_INDEX], "session-origin.js"),
    DASHBOARD_CORE: (SCRIPTS[_CORE_INDEX],),
    DASHBOARD_CONVERSATION_UI: SCRIPTS[_CORE_INDEX + 1:-1],
    DASHBOARD_APP: ("session-artifacts.js", "app.js"),
}
DASHBOARD_PRELOADS = tuple(_DASHBOARD_GROUPS)
DASHBOARD_SOURCES = tuple(source for group in _DASHBOARD_GROUPS.values() for source in group)
# Existing documents can still request the original, complete bundle.
DASHBOARD_BUNDLES = {DASHBOARD_SCRIPT: DASHBOARD_SOURCES, **_DASHBOARD_GROUPS}
# These modules own their controls or start background observers. The standalone
# conversation and application hosts retain their original delivery.
_DASHBOARD_BACKGROUND_SCRIPTS = frozenset((
    "app-rail.js", "limit-failover.js", "fleet-failover.js", "headroom-bars.js",
    "sidebar-narrow.js", "config-consent.js", "install-inventory.js",
    "cloud-relay.js", "domestic-providers.js", "free-key-wizard.js",
    "federated-sidebar.js", "queue-attention.js", "router-detected.js",
    "onboarding/onboarding.js", "dashboard-chrome.js",
    "settings-scope.js", "session-recaps.js", "worker-activity.js", "mobile-ticket-record.js",
    "leftover.js", "runaway.js", "scheduled-jobs.js", "jobs-tab.js",
    "decision-tab.js", "first-task.js", "star-ask.js", "question-tags.js",
    "oncall.js", "oncall-home.js", "share-run.js",
))
_DASHBOARD_BACKGROUND_STYLES = frozenset((
    "jobs-tab.css", "star-ask.css", "router-detected.css", "onboarding/onboarding.css",
    "share-run.css", "question-tags.css", "session-recaps.css",
))
_SCRIPT_TAG = re.compile(r'^[ \t]*<script src="/static/([^"]+)"([^>]*)></script>$', re.M)
_STYLE_TAG = re.compile(r'^<link rel="stylesheet" href="/static/([^"]+)">$', re.M)


def dashboard_page(html):
    """Start core workspace delivery early and stage secondary controllers."""
    background = []

    def hold(match, names):
        if match[1] in names:
            background.append(match[0])
            return ""
        return match[0]

    staged = _STYLE_TAG.sub(lambda match: hold(match, _DASHBOARD_BACKGROUND_STYLES), html)
    staged = _SCRIPT_TAG.sub(lambda match: hold(match, _DASHBOARD_BACKGROUND_SCRIPTS), staged)
    start = staged.find('<script src="/static/claude-reauth.js"></script>')
    end = staged.find('<script src="/static/app.js"></script>', start)
    if start < 0 or end < 0:
        return html, False

    end += len('<script src="/static/app.js"></script>')
    region = staged[start:end]
    scripts = list(_SCRIPT_TAG.finditer(region))
    blocking = [match for match in scripts if not match[2]]
    if (region.count("<script") != len(scripts)
            or any(match[2] and "defer" not in match[2].split() for match in scripts)
            or tuple(match[1] for match in blocking) != DASHBOARD_SOURCES):
        return html, False
    # CSS in the region must still be discovered before the application runs.
    tags = "\n".join(f'<script src="/static/{name}"></script>' for name in DASHBOARD_PRELOADS)
    for match in reversed(blocking):
        tag = tags if match[1] == "app.js" else ""
        region = region[:match.start()] + tag + region[match.end():]
    staged = staged[:start] + region + staged[end:]
    if background:
        assets = "\n".join(background)
        staged = staged.replace("</body>", f'<template id="dashboardBackgroundAssets">\n{assets}\n</template>\n</body>', 1)
    issue_flow_style = '<link rel="stylesheet" href="/static/issue-flow.css">'
    issue_flow_template = '<template id="issueFlowAssets">'
    if issue_flow_template in staged and issue_flow_style in staged:
        staged = staged.replace(issue_flow_style, "", 1).replace(
            issue_flow_template, issue_flow_template + "\n      " + issue_flow_style, 1)
    return staged, True


# Keep parser-blocking and deferred extensions in their original phases. These
# are the dashboard files themselves, never generated or forked implementations.
EXTENSIONS = (
    "claude-reauth.js", "ticket-prose.js", "block-params.js", "fx.js",
    "free-router.js", "free-runtime.js", "notify.js",
    "browser-voice.js", "choice-eligibility.js", "session-recaps.js",
    "queue-ticket-submit.js",
)
DEFERRED = (
    "limit-failover.js", "fleet-failover.js", "worker-activity.js",
    "restart-recovery.js", "question-tags.js", "credential-broker.js",
    "model-sliders.js",
)
STYLES = (
    "simple.css", "ticket-prose.css", "fx.css", "limit-failover.css",
    "fleet-failover.css", "question-tags.css",
)
BUNDLES = {
    SCRIPT_NAME: SCRIPTS,
    **DASHBOARD_BUNDLES,
    STYLE_NAME: ("app.css",),
    "conversation-extensions.js": EXTENSIONS,
    "conversation-deferred.js": DEFERRED,
    "conversation-extensions.css": STYLES,
}
BUNDLE_PATHS = frozenset(f"/static/{name}" for name in BUNDLES)


class ConversationScript:
    """A fixed source manifest; callers cannot supply paths or script text."""

    def __init__(self, static_dir, name=SCRIPT_NAME, compact_assets=None):
        self.static_dir = static_dir.resolve()
        self.name = name
        self.sources = BUNDLES[name]
        self.compact_assets = compact_assets if name == SCRIPT_NAME or name in DASHBOARD_BUNDLES else None

    def _prepared(self, versions):
        if not self.compact_assets:
            return {}
        prepared = {}
        for name, *identity in versions:
            asset = self.compact_assets.get((str(self.static_dir / name), tuple(identity)))
            if asset:
                prepared[name] = asset
        return prepared

    def metadata(self):
        versions = STATIC_ASSET_VERSIONS.read(self.static_dir, self.sources)
        return self._metadata(versions)

    def _metadata(self, versions):
        if any(len(info) != 4 for info in versions):
            raise FileNotFoundError("conversation controller source missing")
        prepared = self._prepared(versions)
        size = sum(len(prepared[info[0]][2]) if info[0] in prepared else info[3]
                   for info in versions)
        if prepared:
            versions = (*versions, tuple(sorted((name, body[0]) for name, body in prepared.items())))
        if self.name == STYLE_NAME:
            # Change the representation version when its token-preserving
            # transform changes, so immutable browser/disk entries invalidate.
            versions = ("css-comments-v1", versions)
        version = hashlib.sha256(repr(versions).encode()).hexdigest()[:24]
        return version, (str(self.static_dir), self.name, tuple(versions)), size

    def read_bytes(self):
        # Every file retains its own native function scope. A separator protects
        # against a future module ending without a semicolon or final newline.
        separator = b"\n" if self.name.endswith(".css") else b"\n;\n"
        prepared = self._prepared(STATIC_ASSET_VERSIONS.read(self.static_dir, self.sources))
        base = self.static_dir.resolve()
        sources = []
        for name in self.sources:
            asset = (base / name).resolve()
            if not asset.is_relative_to(base):
                raise FileNotFoundError("conversation controller is outside static assets")
            sources.append(prepared[name][2] if name in prepared else asset.read_bytes())
        body = separator.join(sources)
        if self.name == STYLE_NAME:
            from .css_delivery import compact_comments
            return compact_comments(body)
        return body


def encoding_cache_keys(static_dir, compact_assets=None):
    """Keep only the current pane bundles available across dashboard restarts."""
    names = {source for sources in BUNDLES.values() for source in sources}
    versions = {entry[0]: entry for entry in STATIC_ASSET_VERSIONS.read(static_dir, names)}
    for name, sources in BUNDLES.items():
        try:
            _, key, _ = ConversationScript(static_dir, name, compact_assets)._metadata(
                tuple(versions[source] for source in sorted(set(sources))),
            )
        except OSError:
            continue
        yield key
        yield (key, "br")
        yield ((key, "br"), "q11")  # server._static_br_final_key


def warm_brotli_cache(static_dir, cache, compact_assets=None):
    """Prepare the current app pane's bounded immutable responses off-request."""
    from .static_encoding import brotli

    for name in BUNDLES:
        if name in DASHBOARD_BUNDLES:
            continue
        bundle = ConversationScript(static_dir, name, compact_assets)
        try:
            _, key, _ = bundle.metadata()
            encoding_key = (key, "br")
            if cache.get(encoding_key) is not None:
                continue
            body = brotli(bundle.read_bytes())
            # A checkout update while encoding must not publish its bytes
            # under the preceding version's key.
            if body is not None and bundle.metadata()[1] == key:
                cache.put(encoding_key, body)
        except OSError:
            continue
