"""Regression tests for _codex_custom_tool_arg.

The original regex used a tempered-dot body — `(?:\\.|(?!(?P=quote)).)*` —
whose branches both accepted a backslash, so an escape-heavy string literal
that never closes (Codex truncates long tool-call previews mid-string in the
rollout) sent re.search into exponential backtracking. In production that
pinned a /api/codex/stuck-summary request thread at 100% CPU and made the
whole server unresponsive. The fix keeps the branches disjoint
(`\\.` vs `[^"\\]`); the body is now scanned by hand rather than with a
possessive quantifier (`*+`), which needs Python 3.11 and crashed the archive
refresh on Python 3.9/3.10 (GH-239).
"""

import pathlib
import re
import time
import unittest

import server


class CodexCustomToolArgTests(unittest.TestCase):
    def test_extracts_double_quoted_arg(self):
        src = 'const r = await tools.exec_command({ cmd: "ls -la", sandbox: "x" })'
        self.assertEqual(server._codex_custom_tool_arg(src, "cmd"), "ls -la")

    def test_extracts_json_style_quoted_key(self):
        src = 'tools.exec_command({"cmd":"echo hi"})'
        self.assertEqual(server._codex_custom_tool_arg(src, "cmd"), "echo hi")

    def test_extracts_single_quoted_arg(self):
        src = "tools.exec_command({ cmd: 'single quoted' })"
        self.assertEqual(server._codex_custom_tool_arg(src, "cmd"), "single quoted")

    def test_handles_escaped_quotes_in_body(self):
        src = '({"cmd":"with \\"escaped\\" quotes"})'
        self.assertEqual(
            server._codex_custom_tool_arg(src, "cmd"), 'with "escaped" quotes'
        )

    def test_handles_trailing_escaped_backslashes(self):
        src = '({"cmd":"foo\\\\"})'
        self.assertEqual(server._codex_custom_tool_arg(src, "cmd"), "foo\\")

    def test_missing_key_returns_empty(self):
        self.assertEqual(server._codex_custom_tool_arg("no key here", "cmd"), "")

    def test_unclosed_escape_heavy_literal_returns_fast(self):
        # The production shape: a truncated `git diff | sed -n '/^@@ -1\|...'`
        # command — thousands of backslash escapes, no closing quote. Must
        # return "" in linear time, not hang in regex backtracking.
        evil = '({"cmd":"' + "\\|" * 5000
        start = time.monotonic()
        result = server._codex_custom_tool_arg(evil, "cmd")
        elapsed = time.monotonic() - start
        self.assertEqual(result, "")
        self.assertLess(elapsed, 1.0, "regex backtracking regression: %.3fs" % elapsed)

    def test_unclosed_double_backslash_literal_returns_fast(self):
        evil = 'tools.exec_command({ cmd: "' + "\\\\" * 5000 + "x"
        start = time.monotonic()
        result = server._codex_custom_tool_arg(evil, "cmd")
        elapsed = time.monotonic() - start
        self.assertEqual(result, "")
        self.assertLess(elapsed, 1.0, "regex backtracking regression: %.3fs" % elapsed)

    def test_skips_unclosed_occurrence_and_finds_later_one(self):
        # re.search retried later start positions; the scanner must too.
        src = "cmd: 'never closed " + 'then {"cmd":"real"}'
        self.assertEqual(server._codex_custom_tool_arg(src, "cmd"), "real")

    def test_trailing_lone_backslash_is_unclosed(self):
        self.assertEqual(server._codex_custom_tool_arg('({"cmd":"abc\\', "cmd"), "")

    def test_identifier_prefix_does_not_match(self):
        src = 'tools.x({ subcmd: "no", cmd: "yes" })'
        self.assertEqual(server._codex_custom_tool_arg(src, "cmd"), "yes")


class Python39RegexSyntaxTests(unittest.TestCase):
    """pyproject says requires-python >= 3.9. Possessive quantifiers and
    atomic groups only exist from Python 3.11, and re compiles lazily, so a
    3.9 boot test does not catch them (GH-239). Scan the source instead."""

    def test_no_python311_only_regex_syntax_in_runtime_code(self):
        root = pathlib.Path(__file__).resolve().parent.parent
        files = [root / "server.py"] + sorted((root / "ccc_server").rglob("*.py"))
        offenders = []
        literal = re.compile(r"""\b[rR][bB]?(\"\"\"|'\'\'|"|')(.*?)\1""", re.S)
        for path in files:
            text = path.read_text(encoding="utf-8", errors="replace")
            for m in literal.finditer(text):
                body = m.group(2)
                if "*+" in body or "++" in body or "?+" in body or "(?>" in body:
                    line = text.count("\n", 0, m.start()) + 1
                    offenders.append("%s:%d" % (path.relative_to(root), line))
        self.assertEqual(offenders, [], "Python 3.11+ regex syntax found")


if __name__ == "__main__":
    unittest.main()
