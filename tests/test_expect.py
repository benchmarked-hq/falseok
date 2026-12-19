"""expect=: the caller says what a good page must contain. The shared cases (tests/data/expect_cases.json, also run by
js/test/expect.test.js) must keep their stored results; then the rules, the CLI flags and the type errors."""
import sys
import contextlib
import io
import json
import os
import re
import tempfile
import unittest

from falseok import VERDICTS, SiteMemory, check_api, check_page, check_pages
from falseok.cli import main
from falseok.report import build_report

HERE = os.path.dirname(__file__)
ROOT = os.path.dirname(HERE)
with open(os.path.join(HERE, "data", "expect_cases.json"), encoding="utf-8") as f:
    CASES = json.load(f)

PAGE = ("<html><head><title>Item</title></head><body>" + "<p>A good long paragraph about the item.</p>" * 30
        + '<span class="price">9.99</span></body></html>')


def _expect(e):
    return re.compile(e["$re"]) if isinstance(e, dict) and "$re" in e else e


def _run(c):
    opts = dict(c["opts"])
    if c["call"] == "page":
        html = c["html"]
        if c.get("file"):
            with open(os.path.join(ROOT, c["file"]), "rb") as f:
                html = f.read()
        if c.get("latin1"):
            html = c["html"].encode("latin-1")
        return check_page(html, expect=_expect(c["expect"]), **opts)
    if c["call"] == "api":
        return check_api(c["json"] if c.get("json") is not None else c["html"], expect=_expect(c["expect"]), **opts)
    return SiteMemory().check_page(c["html"], expect=_expect(c["expect"]), **opts)


class SharedCases(unittest.TestCase):
    def test_at_least_40(self):
        self.assertGreaterEqual(len(CASES), 40)

    def test_every_case_keeps_its_result(self):
        for c in CASES:
            with self.subTest(c["name"]):
                self.assertEqual(json.loads(json.dumps(_run(c).to_dict())), c["result"])


class Rules(unittest.TestCase):
    def test_without_expect_nothing_changes(self):
        r = check_page(PAGE)
        self.assertNotIn("expected", r.to_dict())
        self.assertIsNone(r.expected)
        self.assertEqual(check_page(PAGE, expect=None).to_dict(), r.to_dict())

    def test_table_rows(self):
        self.assertIs(check_page(PAGE, expect="9.99").expected, True)
        self.assertIs(check_page(PAGE, expect=["nope", "PRICE"]).expected, True)
        self.assertIs(check_page(PAGE, expect=("nope", "price")).expected, True)
        self.assertIs(check_page(PAGE, expect={"nope", "price"}).expected, True)
        self.assertIs(check_page(PAGE, expect=re.compile(r"\d+\.\d\d")).expected, True)
        self.assertIs(check_page(PAGE, expect={"all": ["item", "price"], "any": "nope", "pattern": re.compile("9")})
                      .expected, False)
        self.assertIs(check_page('{"a": {"b": [0]}}', expect={"keys": ["a.b.0"]}).expected, True)

    def test_missing_on_ok_page(self):
        r = check_page(PAGE, expect=["in stock", "sold out"])
        self.assertEqual((r.verdict, r.confidence, r.action), ("missing_content", "high", "drop"))
        self.assertFalse(r.ok)
        self.assertEqual(r.reason, 'expected content missing: none of "in stock", "sold out"')
        self.assertEqual(r.signals[-1].__dict__, {"id": "expect-missing", "category": "missing_content",
                                                  "detail": 'none of "in stock", "sold out"', "vendor": None})
        self.assertIn("missing_content", VERDICTS)

    def test_reason_capped(self):
        r = check_page(PAGE, expect={"all": ["x" * 300]})
        self.assertEqual(len(r.signals[-1].detail), 200)
        self.assertTrue(r.reason.endswith("..."))

    def test_satisfied_never_turns_not_ok_into_ok(self):
        r = check_page(PAGE, status=503, expect="price")
        self.assertEqual((r.verdict, r.expected), ("http_error", True))
        r = check_page(PAGE, status=503, expect="nope")
        self.assertEqual((r.verdict, r.expected, r.signals[-1].id), ("http_error", False, "expect-missing"))

    def test_wrong_values_raise_before_reading(self):
        bad = [(5, TypeError), ("", ValueError), ("   ", ValueError), ([], ValueError), ({}, ValueError),
               ({"some": "x"}, ValueError), ([1], TypeError), ({"keys": []}, ValueError), ({"keys": "a..b"}, ValueError),
               ({"keys": 3}, TypeError), ({"pattern": 3}, TypeError), ({"pattern": "("}, ValueError),
               (re.compile(b"x"), TypeError), (True, TypeError)]
        for value, kind in bad:
            with self.subTest(repr(value)):
                with self.assertRaises(kind):
                    check_page(object(), expect=value)  # never read: the page is not even a string
                with self.assertRaises(kind):
                    check_api("{}", expect=value)
        with self.assertRaisesRegex(TypeError, "expect must be a string, a list of strings"):
            check_page("", expect=5)
        with self.assertRaisesRegex(ValueError, "unknown key some: valid ones are all, any, pattern, keys"):
            check_page("", expect={"some": 1})

    def test_pattern_strings_python_syntax(self):
        """Inline flags, scoped flags and comments in a pattern string (the JS package reads them the same way)."""
        for pattern, found in (("(?i)A GOOD LONG", True), ("(?s)<title>.*</body>", True), ("(?m)^<html>", True),
                               ("(?x) good \\s long  # words", True), ("(?#note)9\\.99", True),
                               ("(?i:A GOOD) long", True), ("(?i)a good (?-i:LONG)", False), ("(?a)\\w+\\.\\d+", True)):
            with self.subTest(pattern):
                self.assertEqual(check_page(PAGE, expect={"pattern": pattern}).expected, found)
        # Python-only constructs keep working here (the JS package refuses them with a RangeError: docs/expect.md)
        self.assertTrue(check_page(PAGE, expect={"pattern": "\\N{FULL STOP}99"}).expected)
        if sys.version_info >= (3, 11):  # Python 3.10 still accepts a global flag in the middle, with a warning (docs/expect.md)
            with self.assertRaisesRegex(ValueError, "global flags not at the start"):
                check_page(PAGE, expect={"pattern": "a(?i)b"})

    def test_check_pages_and_memory(self):
        rs = check_pages([PAGE, {"html": PAGE, "expect": "nothing here"}], jobs=1, expect="price")
        self.assertEqual([r.verdict for r in rs], ["ok", "missing_content"])
        rs = check_pages([PAGE, {"html": PAGE, "expect": "nothing here"}], jobs=2, expect="price")
        self.assertEqual([r.verdict for r in rs], ["ok", "missing_content"])
        mem = SiteMemory()
        mem.check_page(PAGE, url="https://a.example/", expect="nope")
        self.assertNotIn("a.example", mem.to_dict()["hosts"])
        mem.check_page(PAGE, url="https://a.example/", expect="price")
        self.assertIn("a.example", mem.to_dict()["hosts"])

    def test_report_shows_it(self):
        html = build_report([check_page(PAGE, expect="nope"), check_page(PAGE)])
        self.assertRegex(html, r'<code>missing_content</code><b>[^<]*</b></div><div class="tr"><i class="bad"')


class Cli(unittest.TestCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(list(argv))
        return out.getvalue(), err.getvalue(), code

    def test_flags(self):
        with tempfile.TemporaryDirectory() as d:
            page, body = os.path.join(d, "p.html"), os.path.join(d, "a.json")
            with open(page, "w") as f:
                f.write(PAGE)
            with open(body, "w") as f:
                f.write('{"data": {"items": [1]}}')
            self.assertEqual(self.run_cli("page", page, "--expect", "nope", "--expect", "price")[2], 0)
            self.assertEqual(self.run_cli("page", page, "--expect", "nope")[2], 1)
            self.assertEqual(self.run_cli("page", page, "--expect-all", "price", "--expect-all", "nope")[2], 1)
            self.assertEqual(self.run_cli("page", page, "--expect-pattern", r"\d\.\d\d")[2], 0)
            self.assertEqual(self.run_cli("page", page, page, "--expect", "price", "--jobs", "2")[2], 0)
            out, _, code = self.run_cli("page", page, "--expect", "nope", "--json")
            self.assertEqual((code, json.loads(out)["results"][0]["expected"]), (1, False))
            self.assertEqual(self.run_cli("page", page, "--expect-pattern", "(?i)A GOOD")[2], 0)
            self.assertEqual(self.run_cli("api", body, "--expect-keys", "data.items.0")[2], 0)
            self.assertEqual(self.run_cli("api", body, "--expect-keys", "data.items.0,data.next")[2], 1)
            self.assertEqual(self.run_cli("api", body, "--expect", "items")[2], 0)
            _, err, code = self.run_cli("page", page, "--expect", "")
            self.assertEqual(code, 2)
            self.assertIn("must not hold an empty string", err)
            out, _, _ = self.run_cli("page", page, "--json")
            self.assertNotIn("expected", json.loads(out)["results"][0])


if __name__ == "__main__":
    unittest.main()
