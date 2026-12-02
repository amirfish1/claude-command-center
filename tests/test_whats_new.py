"""What's New release cards come from CHANGELOG.md (ccc_server/whats_new.py)."""
import tempfile
import unittest
from pathlib import Path

from ccc_server import whats_new

SAMPLE = """# Changelog

## [Unreleased]
- not released

## [7.1.0] - 2026-11-28

### Added
- Steer works on `agy` sessions,
  across lines.
- Second item.

### Fixed
- A fix.

## [7.0.0] - 2026-11-21

### Changed
- Something changed.
"""


class WhatsNewTests(unittest.TestCase):
    def test_parses_released_sections_newest_first(self):
        rels = whats_new.parse_changelog(SAMPLE)
        self.assertEqual([r["version"] for r in rels], ["7.1.0", "7.0.0"])
        self.assertEqual(rels[0]["date"], "2026-11-28")
        self.assertEqual(rels[0]["sections"]["Added"],
                         ["Steer works on `agy` sessions, across lines.", "Second item."])
        self.assertEqual(rels[0]["sections"]["Fixed"], ["A fix."])
        self.assertEqual(rels[1]["sections"]["Changed"], ["Something changed."])

    def test_releases_reads_file_and_limits(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "CHANGELOG.md"
            p.write_text(SAMPLE)
            self.assertEqual([r["version"] for r in whats_new.releases(p, limit=1)], ["7.1.0"])
            self.assertEqual(whats_new.releases(Path(d) / "missing.md"), [])
            capped = whats_new.releases(p, limit=1, max_items=1)[0]
            self.assertEqual(capped["sections"]["Added"], ["Steer works on `agy` sessions, across lines."])
            self.assertEqual(capped["counts"]["Added"], 2)

    def test_repo_changelog_has_a_release(self):
        root = Path(__file__).resolve().parent.parent
        rels = whats_new.releases(root / "CHANGELOG.md", limit=1)
        self.assertEqual(len(rels), 1)
        self.assertTrue(rels[0]["sections"])


if __name__ == "__main__":
    unittest.main()
