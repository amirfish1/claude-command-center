#!/usr/bin/env python3
"""Build the feature pages under docs/features/ from scripts/feature_pages/.

The site is plain static HTML served from docs/ (no bundler). Each feature
gets one page at docs/features/<slug>/index.html, plus a hub page, a sitemap
and robots.txt. scripts/feature_pages/site.json holds the hub text and the
groups; every other *.json there is one page. Edit the JSON, then run:

    python3 scripts/build_feature_pages.py            # write the files
    python3 scripts/build_feature_pages.py --check    # fail if they are stale

Stdlib only.
"""
from __future__ import annotations

import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
SOURCE = ROOT / "scripts" / "feature_pages"
SITE = "https://ccc.amirfish.ai"
REPO = "https://github.com/amirfish1/claude-command-center"
INSTALL_UNIX = (
    "curl -fsSL https://raw.githubusercontent.com/amirfish1/claude-command-center"
    "/main/scripts/install.sh | CCC_FROM=landing bash"
)
INSTALL_WIN = (
    "irm https://raw.githubusercontent.com/amirfish1/claude-command-center"
    "/main/scripts/install.ps1 | iex"
)

CSS = """
  :root {
    --bg: #0a0d11; --bg-2: #11151b; --bg-3: #161b22; --fg: #e6ebf2;
    --fg-dim: #9aa3ad; --fg-mute: #7f8791; --line: #232830;
    --line-strong: #2e343d; --orange: #f5a623;
    --orange-soft: rgba(245, 166, 35, 0.12); --green: #6ee7b7;
    --code-bg: #0a0c0f;
    --mono: ui-monospace, "SF Mono", Menlo, Consolas, monospace;
    --sans: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", Roboto, sans-serif;
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; background: var(--bg); color: var(--fg); font-family: var(--sans); -webkit-font-smoothing: antialiased; }
  body { line-height: 1.55; }
  a { color: var(--fg); text-decoration: underline; text-decoration-color: var(--line-strong); text-underline-offset: 3px; }
  a:hover { text-decoration-color: var(--orange); }
  code, pre { font-family: var(--mono); font-size: 0.92em; }
  code { background: var(--bg-3); padding: 1px 6px; border-radius: 4px; }
  .wrap { max-width: 1040px; margin: 0 auto; padding: 0 24px; }
  header.nav { border-bottom: 1px solid var(--line); background: rgba(10, 13, 17, 0.85); backdrop-filter: blur(8px); position: sticky; top: 0; z-index: 10; }
  .nav-inner { display: flex; align-items: center; justify-content: space-between; height: 56px; gap: 16px; }
  .brand { font-family: var(--mono); font-size: 14px; display: flex; align-items: center; gap: 10px; white-space: nowrap; text-decoration: none; }
  .brand .dot { width: 8px; height: 8px; background: var(--orange); border-radius: 50%; box-shadow: 0 0 12px var(--orange); }
  .nav-links { display: flex; gap: 22px; font-size: 14px; align-items: center; }
  .nav-links a { text-decoration: none; color: var(--fg-dim); }
  .nav-links a:hover { color: var(--fg); }
  .nav-links a.install { color: var(--orange); }
  @media (max-width: 640px) { .nav-links a.extra { display: none; } .nav-links { gap: 16px; } }
  .crumb { font-family: var(--mono); font-size: 12px; color: var(--fg-mute); margin: 36px 0 14px; }
  .crumb a { color: var(--fg-mute); text-decoration: none; }
  .crumb a:hover { color: var(--fg); }
  h1 { font-size: clamp(34px, 6vw, 56px); line-height: 1.06; letter-spacing: -0.02em; margin: 0 0 18px; }
  h1 .orange, h2 .orange { color: var(--orange); }
  .lede { font-size: 19px; color: var(--fg-dim); max-width: 62ch; margin: 0 0 22px; }
  .cta-row { display: flex; gap: 12px; flex-wrap: wrap; align-items: center; }
  .btn { display: inline-flex; align-items: center; gap: 8px; padding: 13px 22px; border-radius: 8px; font-family: var(--mono); font-size: 14px; text-decoration: none; border: 1px solid var(--line-strong); background: var(--bg-2); color: var(--fg); cursor: pointer; transition: border-color 120ms, background 120ms; }
  .btn:hover { border-color: var(--orange); }
  .btn-primary { background: var(--orange); color: #0a0d11; border-color: var(--orange); font-weight: 600; }
  .btn-primary:hover { background: #ffb930; }
  .btn-soft { background: transparent; color: var(--fg-dim); }
  .btn-soft:hover { color: var(--fg); }
  @media (max-width: 560px) { .cta-row .btn { width: 100%; justify-content: center; } }
  .cta-sub { font-size: 13px; color: var(--fg-mute); margin: 12px 0 0; }
  figure.shot { margin: 40px 0 0; }
  figure.shot img { display: block; width: 100%; height: auto; border: 1px solid var(--line-strong); border-radius: 10px; background: var(--bg-2); }
  figure.shot.narrow { max-width: 360px; }
  figure.shot figcaption { font-size: 13px; color: var(--fg-mute); margin-top: 10px; }
  section { padding: 44px 0 0; }
  h2 { font-size: 26px; letter-spacing: -0.01em; margin: 0 0 14px; }
  .eyebrow { font-family: var(--mono); font-size: 12px; color: var(--orange); letter-spacing: 0.08em; text-transform: uppercase; margin: 0 0 10px; }
  .prose p { color: var(--fg-dim); max-width: 68ch; margin: 0 0 14px; font-size: 17px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 14px; margin-top: 8px; }
  .card { border: 1px solid var(--line); background: var(--bg-2); border-radius: 10px; padding: 18px 20px; }
  .card h3 { font-size: 16px; margin: 0 0 6px; }
  .card p { margin: 0; color: var(--fg-dim); font-size: 15px; }
  a.card { text-decoration: none; display: block; }
  a.card:hover { border-color: var(--orange); }
  a.card .more { display: block; margin-top: 10px; font-family: var(--mono); font-size: 12px; color: var(--orange); }
  ol.steps { margin: 0; padding: 0; list-style: none; counter-reset: step; max-width: 780px; }
  ol.steps li { counter-increment: step; position: relative; padding: 0 0 18px 44px; color: var(--fg-dim); font-size: 16px; }
  ol.steps li::before { content: counter(step); position: absolute; left: 0; top: 0; width: 28px; height: 28px; border-radius: 50%; border: 1px solid var(--orange); color: var(--orange); font-family: var(--mono); font-size: 13px; display: flex; align-items: center; justify-content: center; }
  ol.steps li b { color: var(--fg); }
  pre { background: var(--code-bg); border: 1px solid var(--line); border-radius: 8px; padding: 14px 16px; overflow-x: auto; color: var(--fg); margin: 10px 0 0; font-size: 13px; line-height: 1.6; }
  ul.notes { margin: 0; padding-left: 20px; color: var(--fg-dim); max-width: 72ch; }
  ul.notes li { margin-bottom: 8px; }
  .install-box { border: 1px solid var(--line-strong); background: var(--bg-2); border-radius: 12px; padding: 26px; margin-top: 8px; }
  .install-box p { color: var(--fg-dim); margin: 0 0 6px; }
  .install-box .cta-row { margin-top: 16px; }
  .copied { color: var(--green); font-family: var(--mono); font-size: 12px; min-height: 18px; margin-top: 10px; }
  .hub-group { margin-top: 36px; }
  .hub-group h2 { font-size: 20px; }
  footer { padding: 64px 0 80px; color: var(--fg-mute); font-size: 14px; }
  footer .foot-row { display: flex; justify-content: space-between; gap: 20px; flex-wrap: wrap; border-top: 1px solid var(--line); padding-top: 28px; }
  footer .links { display: flex; gap: 18px; flex-wrap: wrap; }
  footer a { color: var(--fg-dim); text-decoration: none; }
  footer a:hover { color: var(--fg); }
"""

SCRIPT = """
<script>
  document.querySelectorAll("[data-ccc-cta]").forEach(function (el) {
    el.addEventListener("click", function () {
      if (window.cccTrackCta) window.cccTrackCta(el.dataset.cccCta, el.dataset.cccPlacement);
    });
  });
  (function () {
    var btn = document.getElementById("copyInstall");
    var cmd = document.getElementById("installCmd");
    var note = document.getElementById("copyNote");
    if (!btn || !cmd) return;
    var win = /Windows/i.test(navigator.userAgent);
    if (win) cmd.textContent = cmd.dataset.win;
    btn.addEventListener("click", function () {
      var text = cmd.textContent;
      var done = function () { note.textContent = "Copied. Paste it into " + (win ? "PowerShell." : "a terminal."); };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done, function () { note.textContent = "Select the command above and copy it."; });
      } else {
        note.textContent = "Select the command above and copy it.";
      }
    });
  })();
</script>
"""


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def rich(text: str) -> str:
    """Escape text, then render `code` spans and **bold** runs."""
    out = []
    for i, part in enumerate(text.split("`")):
        if i % 2:
            out.append(f"<code>{esc(part)}</code>")
            continue
        for j, run in enumerate(part.split("**")):
            out.append(f"<b>{esc(run)}</b>" if j % 2 else esc(run))
    return "".join(out)


def title_html(title: list[str]) -> str:
    first, second = title
    return f'{esc(first)}<br><span class="orange">{esc(second)}</span>'


def json_ld(title: str, description: str, url: str) -> str:
    data = {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "name": title,
        "description": description,
        "url": url,
        "isPartOf": {"@type": "WebSite", "name": "Claude Command Center", "url": f"{SITE}/"},
    }
    body = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    return f'<script type="application/ld+json">{body}</script>'


def head(title: str, description: str, path: str, image: str) -> str:
    url = f"{SITE}{path}"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{url}">
<link rel="icon" href="/brand/favicon.svg" type="image/svg+xml">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:type" content="website">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{SITE}{image}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="{SITE}{image}">
{json_ld(title, description, url)}
<style>{CSS}</style>
<script src="/analytics.js" defer></script>
</head>
<body>
<header class="nav">
  <div class="wrap nav-inner">
    <a class="brand" href="/"><span class="dot"></span><span>claude command center</span></a>
    <nav class="nav-links">
      <a href="/features/">Features</a>
      <a class="extra" href="/features/on-call/">On-call</a>
      <a class="extra" href="/demo/">Demo</a>
      <a class="extra" href="{REPO}" rel="noopener">GitHub</a>
      <a class="install" href="/#install" data-ccc-cta="install_options" data-ccc-placement="feature-nav">Install</a>
    </nav>
  </div>
</header>
"""


def install_box(slug: str) -> str:
    return f"""
  <section id="install">
    <p class="eyebrow">Install</p>
    <div class="install-box">
      <h2>Free, local, and yours in one command.</h2>
      <p>CCC runs on your machine and reads the sessions your agents already wrote. macOS, Linux and Windows.</p>
      <pre id="installCmd" data-win="{esc(INSTALL_WIN)}">{esc(INSTALL_UNIX)}</pre>
      <div class="cta-row">
        <button type="button" class="btn btn-primary" id="copyInstall" data-ccc-cta="copy_install" data-ccc-placement="feature-{slug}">Copy the install command</button>
        <a class="btn btn-soft" href="/#install" data-ccc-cta="install_options" data-ccc-placement="feature-{slug}">Mac app, Homebrew and more</a>
        <a class="btn btn-soft" href="{REPO}" rel="noopener" data-ccc-cta="star" data-ccc-placement="feature-{slug}">&#9733; Star on GitHub</a>
      </div>
      <div class="copied" id="copyNote" aria-live="polite"></div>
    </div>
  </section>
"""


FOOTER = f"""
<footer>
  <div class="wrap">
    <div class="foot-row">
      <div>Claude Command Center. FSL-1.1-MIT &copy; 2026 Amir Fish. Not affiliated with Anthropic.</div>
      <div class="links">
        <a href="/">Home</a>
        <a href="/features/">Features</a>
        <a href="/watchtower/">WatchTower</a>
        <a href="/demo/">Demo</a>
        <a href="{REPO}">GitHub</a>
        <a href="{REPO}/blob/main/SECURITY.md">Security</a>
        <a href="{REPO}/blob/main/docs/telemetry.md">Telemetry</a>
      </div>
    </div>
  </div>
</footer>
{SCRIPT}
</body>
</html>
"""


def card_link(page: dict) -> str:
    return (
        f'<a class="card" href="/features/{page["slug"]}/">'
        f'<h3>{esc(page["name"])}</h3><p>{rich(page["card"])}</p>'
        f'<span class="more">Read more &rarr;</span></a>'
    )


def feature_page(page: dict, by_slug: dict) -> str:
    slug = page["slug"]
    title = f'{page["name"]} | CCC'
    image = page["image"]
    narrow = " narrow" if page.get("image_narrow") else ""
    cards = "".join(
        f'<div class="card"><h3>{esc(h)}</h3><p>{rich(b)}</p></div>' for h, b in page["does"]
    )
    steps = []
    for step in page["steps"]:
        code = f'<pre>{esc(step["code"])}</pre>' if step.get("code") else ""
        steps.append(f'<li>{rich(step["text"])}{code}</li>')
    notes = "".join(f"<li>{rich(n)}</li>" for n in page["notes"])
    related = "".join(card_link(by_slug[s]) for s in page["related"])
    problem = "".join(f"<p>{rich(p)}</p>" for p in page["problem"])
    return (
        head(title, page["description"], f"/features/{slug}/", image)
        + f"""
<main class="wrap">
  <p class="crumb"><a href="/">CCC</a> / <a href="/features/">Features</a> / {esc(page["name"])}</p>
  <h1>{title_html(page["title"])}</h1>
  <p class="lede">{rich(page["lede"])}</p>
  <div class="cta-row">
    <a class="btn btn-primary" href="#install" data-ccc-cta="install_options" data-ccc-placement="feature-{slug}-top">Install CCC, free</a>
    <a class="btn btn-soft" href="#try">How to try it</a>
  </div>
  <p class="cta-sub">Runs on your machine. Works with the Claude Code and Codex sessions you already have.</p>

  <figure class="shot{narrow}">
    <img src="{esc(image)}" alt="{esc(page["image_alt"])}" loading="eager">
    <figcaption>{esc(page["image_caption"])}</figcaption>
  </figure>

  <section class="prose">
    <p class="eyebrow">The problem</p>
    <h2>{esc(page["problem_title"])}</h2>
    {problem}
  </section>

  <section>
    <p class="eyebrow">What it does</p>
    <div class="grid">{cards}</div>
  </section>

  <section id="try">
    <p class="eyebrow">Try it</p>
    <h2>{esc(page["steps_title"])}</h2>
    <ol class="steps">{"".join(steps)}</ol>
  </section>

  <section>
    <p class="eyebrow">Good to know</p>
    <ul class="notes">{notes}</ul>
    <p class="cta-sub"><a href="{REPO}/blob/main/{esc(page["doc"])}" rel="noopener">Full documentation: {esc(page["doc"])}</a></p>
  </section>
{install_box(slug)}
  <section>
    <p class="eyebrow">Related</p>
    <div class="grid">{related}</div>
  </section>
</main>
"""
        + FOOTER
    )


def hub_page(data: dict) -> str:
    by_slug = {p["slug"]: p for p in data["pages"]}
    groups = []
    for group in data["groups"]:
        cards = "".join(card_link(by_slug[s]) for s in group["slugs"])
        groups.append(
            f'<div class="hub-group"><h2>{esc(group["title"])}</h2>'
            f'<div class="grid">{cards}</div></div>'
        )
    hub = data["hub"]
    return (
        head(hub["page_title"], hub["description"], "/features/", "/images/social-preview.png")
        + f"""
<main class="wrap">
  <p class="crumb"><a href="/">CCC</a> / Features</p>
  <h1>{title_html(hub["title"])}</h1>
  <p class="lede">{rich(hub["lede"])}</p>
  <div class="cta-row">
    <a class="btn btn-primary" href="#install" data-ccc-cta="install_options" data-ccc-placement="feature-hub-top">Install CCC, free</a>
    <a class="btn btn-soft" href="/demo/">Open the demo</a>
  </div>
  {"".join(groups)}
{install_box("hub")}
</main>
"""
        + FOOTER
    )


def sitemap(data: dict) -> str:
    paths = ["/", "/features/"] + [f'/features/{p["slug"]}/' for p in data["pages"]]
    paths += ["/watchtower/", "/captain/", "/receipts/", "/demo/", "/updates/", "/stats/"]
    rows = "".join(f"  <url><loc>{SITE}{p}</loc></url>\n" for p in paths)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{rows}</urlset>\n"
    )


def build() -> dict[Path, str]:
    data = json.loads((SOURCE / "site.json").read_text(encoding="utf-8"))
    pages = {}
    for path in sorted(SOURCE.glob("*.json")):
        if path.name != "site.json":
            page = json.loads(path.read_text(encoding="utf-8"))
            page["slug"] = path.stem
            pages[path.stem] = page
    order = [s for g in data["groups"] for s in g["slugs"]]
    data["pages"] = [pages[s] for s in order]
    missing = set(pages) - set(order)
    if missing:
        raise SystemExit(f"pages not in any group: {sorted(missing)}")
    by_slug = {p["slug"]: p for p in data["pages"]}
    out: dict[Path, str] = {}
    for page in data["pages"]:
        out[DOCS / "features" / page["slug"] / "index.html"] = feature_page(page, by_slug)
    out[DOCS / "features" / "index.html"] = hub_page(data)
    out[DOCS / "sitemap.xml"] = sitemap(data)
    out[DOCS / "robots.txt"] = f"User-agent: *\nAllow: /\n\nSitemap: {SITE}/sitemap.xml\n"
    return out


def main(argv: list[str]) -> int:
    files = build()
    if "--check" in argv:
        stale = [
            str(p.relative_to(ROOT))
            for p, text in files.items()
            if not p.exists() or p.read_text(encoding="utf-8") != text
        ]
        if stale:
            print("stale, run scripts/build_feature_pages.py:", *stale, sep="\n  ")
            return 1
        return 0
    for path, text in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    print(f"wrote {len(files)} files")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
