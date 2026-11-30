"""Resolve an app page's relative asset links to its /app-static/ folder.

A user app's index.html is served at /view/<id> (no trailing slash), and the
same markup is also embedded in the /?ccc_app=<id> startup document. In both
cases a natural ``<img src="logo.png">`` resolves against the wrong base
(/view/logo.png or /logo.png) and 404s, so an app author had to know the
/app-static/<id>/ prefix. Rewrite those links to absolute /app-static/ URLs,
but only for files that really exist in the app folder with an extension the
/app-static/ route serves, so every rewrite points at a URL that works and
nothing else in the page changes.
"""

import re

# Attribute-position links only: whitespace, the attribute, then a quoted
# value. Values carrying markup or whitespace are never asset paths.
_ATTR = re.compile(r'''(\s(?:src|href|poster)\s*=\s*)(["'])([^"'<>\s]{1,300})\2''', re.I)
# A plain relative path: optional ./, then segments that start with a letter,
# digit or underscore. That excludes absolute paths, schemes (data:, https:),
# fragments, queries, template placeholders and any ../ or hidden segment.
_PATH = re.compile(r'(?:\./)?([A-Za-z0-9_][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_][A-Za-z0-9_.-]*)*)')
MAX_CHECKS = 200


def rewrite(html, app_id, folder, extensions):
    """Return html with existing relative asset links made /app-static/ URLs."""
    try:
        root = folder.resolve(strict=True)
    except (OSError, RuntimeError):
        return html
    found = {}

    def exists(rel):
        if rel not in found:
            if len(found) >= MAX_CHECKS:
                return False
            try:
                target = (root / rel).resolve(strict=True)
                target.relative_to(root)
                found[rel] = target.is_file()
            except (OSError, RuntimeError, ValueError):
                found[rel] = False
        return found[rel]

    def sub(match):
        value = match[3]
        cut = min((i for i in (value.find("?"), value.find("#")) if i >= 0), default=len(value))
        path = _PATH.fullmatch(value[:cut])
        if not path:
            return match[0]
        rel = path[1]
        if not rel.lower().endswith(extensions) or not exists(rel):
            return match[0]
        return f"{match[1]}{match[2]}/app-static/{app_id}/{rel}{value[cut:]}{match[2]}"

    return _ATTR.sub(sub, html)
