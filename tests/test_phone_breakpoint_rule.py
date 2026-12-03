"""Guard the phone-layout rule.

Phone layout = a touch device up to 1200px wide, or any window under 700px.
Mouse-driven desktop windows keep the desktop layout down to 700px. A
width-only 1200px query (once a "temporary" test breakpoint) made every
narrow desktop window render as a phone, so new code must use the shared
query strings below, not a bare (max-width: 1200px) / (min-width: 1201px).
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
PHONE = "(max-width: 1200px) and (pointer: coarse), (max-width: 700px)"
DESKTOP = ("(min-width: 1201px), (min-width: 701px) and (pointer: fine), "
           "(min-width: 701px) and (pointer: none)")
ALLOWED = {
    PHONE,
    DESKTOP,
    "(max-width: 1200px) and (pointer: coarse)",
    "(min-width: 701px) and (max-width: 1200px) and (pointer: coarse)",
    "(max-width: 1200px) and (pointer: coarse) and (prefers-reduced-motion: reduce), "
    "(max-width: 700px) and (prefers-reduced-motion: reduce)",
}
QUERY = re.compile(
    r"""@media\s*([^{"'`]*?120[01]px[^{"'`]*?)\s*\{"""
    r"""|matchMedia\(\s*['"]([^'"]*?120[01]px[^'"]*?)['"]\s*\)""")


def _norm(q):
    q = re.sub(r"\s+", " ", q.strip())
    q = re.sub(r"\(\s*([a-z-]+)\s*:\s*([^)]+?)\s*\)", r"(\1: \2)", q)
    return re.sub(r"\s*,\s*", ", ", q)


class PhoneBreakpointRuleTest(unittest.TestCase):
    def _queries(self):
        for path in sorted((ROOT / "static").rglob("*")):
            if path.suffix not in (".css", ".js", ".html") or path.name.endswith(".min.js"):
                continue
            for m in QUERY.finditer(path.read_text(encoding="utf-8")):
                yield path.relative_to(ROOT), _norm(m.group(1) or m.group(2))

    def test_no_width_only_1200px_phone_query(self):
        bad = [(str(p), q) for p, q in self._queries() if q not in ALLOWED]
        self.assertEqual(bad, [], "use the shared phone/desktop queries from this test")

    def test_desktop_query_is_exact_complement_of_phone(self):
        def phone(w, pointer):
            return (w <= 1200 and pointer == "coarse") or w <= 700

        def desktop(w, pointer):
            return w >= 1201 or (w >= 701 and pointer in ("fine", "none"))

        for w in (320, 700, 701, 950, 1200, 1201, 1600):
            for pointer in ("coarse", "fine", "none"):
                self.assertNotEqual(phone(w, pointer), desktop(w, pointer), (w, pointer))

    def test_rule_is_used(self):
        queries = {q for _, q in self._queries()}
        self.assertIn(PHONE, queries)
        self.assertIn(DESKTOP, queries)

    def test_no_width_only_1200_js_comparisons(self):
        js = (ROOT / "static" / "conversation-core.js").read_text(encoding="utf-8")
        self.assertNotRegex(js, r"innerWidth\s*(<=|>)\s*1200")


if __name__ == "__main__":
    unittest.main()
