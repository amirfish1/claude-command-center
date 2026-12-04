"""The feature pages under docs/features/ are generated; keep them honest."""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "scripts" / "feature_pages"
PAGES = sorted(p for p in SOURCE.glob("*.json") if p.name != "site.json")


def test_generated_pages_match_their_source():
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_feature_pages.py"), "--check"],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stdout


def test_every_page_is_grouped_and_linked_from_the_hub():
    site = json.loads((SOURCE / "site.json").read_text())
    grouped = [s for g in site["groups"] for s in g["slugs"]]
    assert sorted(grouped) == [p.stem for p in PAGES]
    hub = (ROOT / "docs" / "features" / "index.html").read_text()
    for slug in grouped:
        assert f'href="/features/{slug}/"' in hub


def test_pages_use_real_images_and_existing_docs():
    for path in PAGES:
        page = json.loads(path.read_text())
        assert (ROOT / "docs" / page["image"].lstrip("/")).is_file(), path.name
        assert page["image_alt"].strip() and page["image_caption"].strip()
        assert (ROOT / page["doc"]).is_file(), path.name
        assert len(page["related"]) == 3
        for slug in page["related"]:
            assert (SOURCE / f"{slug}.json").is_file(), (path.name, slug)


def test_pages_keep_the_public_voice():
    # Product voice: no "dashboard", no board metaphor, no long dashes.
    banned = re.compile(r"dashboard|kanban|—|–", re.I)
    for path in PAGES + [SOURCE / "site.json"]:
        assert not banned.search(path.read_text()), path.name


def test_each_page_has_one_install_block_and_tracked_buttons():
    for path in PAGES:
        html = (ROOT / "docs" / "features" / path.stem / "index.html").read_text()
        assert html.count('id="copyInstall"') == 1
        assert 'data-ccc-cta="copy_install"' in html
        assert f'data-ccc-placement="feature-{path.stem}"' in html
        assert '<script src="/analytics.js" defer></script>' in html
        assert f'<link rel="canonical" href="https://ccc.amirfish.ai/features/{path.stem}/">' in html


def test_sitemap_lists_every_page():
    sitemap = (ROOT / "docs" / "sitemap.xml").read_text()
    for path in PAGES:
        assert f"/features/{path.stem}/</loc>" in sitemap
