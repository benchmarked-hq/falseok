"""Tests for the HTML report, the badge and the hint line (synthetic results only)."""
import json
import os
import re
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from unittest import mock

from falseok import report
from falseok.page import PageResult, Signal

VOID = {"meta", "br", "hr", "img", "input", "link", "area", "base", "col", "source", "wbr", "embed", "track"}


class _Balance(HTMLParser):
    """Collects tags and checks every opened element is closed in order."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.errors, self.tags, self.attrs, self.text = [], [], [], [], []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.attrs.append((tag, dict(attrs)))
        if tag not in VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.tags.append(tag)
        self.attrs.append((tag, dict(attrs)))

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"unexpected </{tag}>, open: {self.stack[-3:]}")
        else:
            self.stack.pop()

    def handle_data(self, data):
        self.text.append(data)


def parse(page):
    p = _Balance()
    p.feed(page)
    p.close()
    return p


def res(verdict, name=None, conf="high", reason="", action="", signals=()):
    d = {"verdict": verdict, "confidence": conf, "reason": reason or f"reason for {verdict}",
         "action": action or ("keep" if verdict == "ok" else "drop"), "signals": [{"id": s} for s in signals]}
    if name is not None:
        d["file"] = name
    return d


def many(n, bad_every=10):
    return [res("captcha" if i % bad_every == 0 else "ok", f"p{i}.html", signals=["x"] if i % bad_every == 0 else ())
            for i in range(n)]


class TestSummary(unittest.TestCase):
    def test_counts(self):
        s = report.summary([res("ok"), res("ok", conf="medium"), res("challenge"), res("empty_shell", conf="low")])
        self.assertEqual((s["checked"], s["usable"], s["not_usable"]), (4, 2, 2))
        self.assertEqual(s["high_confidence"], 2)
        self.assertEqual(s["verdicts"], {"ok": 2, "challenge": 1, "empty_shell": 1})
        self.assertEqual(list(s["verdicts"])[0], "ok")

    def test_json_serialisable(self):
        s = report.summary([PageResult("captcha", "a captcha", [Signal("c1", "captcha", "d")], confidence="high")])
        back = json.loads(json.dumps(s))
        self.assertEqual(back["not_ok"][0]["signals"], ["c1"])

    def test_objects_and_dicts_agree(self):
        obj = PageResult("login_wall", "sign in", confidence="medium", action="drop")
        self.assertEqual(report.summary([obj]), report.summary([obj.to_dict()]))

    def test_percent_rounds_down(self):
        s = report.summary(many(1240, bad_every=1240))
        self.assertEqual(s["usable_percent"], 99)

    def test_unreadable_entry_counts_as_error(self):
        s = report.summary([{"file": "x.html", "verdict": None, "error": "No such file"}])
        self.assertEqual(s["verdicts"], {"error": 1})
        self.assertEqual(s["not_ok"][0]["reason"], "No such file")

    def test_name_fallbacks(self):
        s = report.summary([res("captcha"), dict(res("captcha"), url="https://e.test/a")])
        self.assertEqual([x["name"] for x in s["not_ok"]], ["page 1", "https://e.test/a"])


class TestReport(unittest.TestCase):
    def test_well_formed(self):
        p = parse(report.build_report(many(50), title="Shop crawl", generated="2026-12-05 17:00"))
        self.assertEqual(p.errors, [])
        self.assertEqual(p.stack, [])
        self.assertEqual(p.tags[:2], ["html", "head"])

    def test_doctype_and_basics(self):
        page = report.build_report(many(3))
        self.assertTrue(page.startswith("<!DOCTYPE html>\n<html lang=\"en\">"))
        self.assertIn('<meta charset="utf-8">', page)
        self.assertIn("name=\"viewport\"", page)
        self.assertIn("prefers-color-scheme:dark", page)

    def test_headline(self):
        page = report.build_report([res("ok")] * 1198 + [res("captcha")] * 42)
        self.assertIn("1,240 pages checked: 1,198 usable, 42 not", page)

    def test_escapes_hostile_names(self):
        evil = '<script>alert("x")</script>\'"&'
        page = report.build_report([res("captcha", evil, reason=evil, action=evil, signals=[evil])], title=evil,
                                   generated=evil)
        self.assertNotIn("<script", page)
        self.assertNotIn('alert("x")', page)
        self.assertIn("&lt;script&gt;", page)
        p = parse(page)
        self.assertEqual(p.errors, [])
        self.assertIn(evil, "".join(p.text))

    def test_empty(self):
        page = report.build_report([])
        self.assertIn("No pages checked", page)
        self.assertNotIn("<table", page)
        self.assertEqual(parse(page).errors, [])

    def test_one_result(self):
        page = report.build_report([res("ok", "only.html")])
        self.assertIn("1 page checked: all usable", page)
        self.assertNotIn("<table", page)

    def test_none_usable(self):
        self.assertIn("2 pages checked: none usable", report.build_report([res("captcha"), res("challenge")]))

    def test_cap_rows(self):
        page = report.build_report([res("captcha", f"b{i}") for i in range(700)])
        self.assertEqual(page.count("<tr><td"), report.MAX_ROWS)
        self.assertIn("...and 200 more.", page)
        self.assertIn("Pages not usable (700)", page)

    def test_ten_thousand_fast(self):
        rows = many(10000)
        t = time.perf_counter()
        page = report.build_report(rows)
        self.assertLess(time.perf_counter() - t, 1.0)
        self.assertIn("10,000 pages checked: 9,000 usable, 1,000 not", page)

    def test_deterministic(self):
        rows = many(300)
        a = report.build_report(rows, title="t", generated="g").encode()
        b = report.build_report(list(rows), title="t", generated="g").encode()
        self.assertEqual(a, b)

    def test_loads_nothing(self):
        page = report.build_report(many(20), generated="now")
        p = parse(page)
        self.assertNotIn("script", p.tags)
        self.assertNotIn("link", p.tags)
        self.assertNotIn("img", p.tags)
        self.assertNotIn("iframe", p.tags)
        self.assertNotIn("@import", page)
        self.assertNotIn("url(", page)
        hrefs = [a.get("href") for t, a in p.attrs if "href" in a or "src" in a]
        self.assertTrue(hrefs and all(h == report.REPO for h in hrefs))
        for u in re.findall(r"https?://[^\s\"'<)]+", page):
            self.assertTrue(u.startswith(report.REPO) or u == "http://www.w3.org/2000/svg", u)

    def test_footer_and_version(self):
        page = report.build_report(many(2), generated="5 Dec 2026, 17:00")
        self.assertIn(f'Checked with <a href="{report.REPO}">falseok</a> {report.__version__}', page)
        self.assertIn("5 Dec 2026, 17:00", page)

    def test_write_report(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "r.html")
            s = report.write_report(iter(many(30)), path, generated="g")
            with open(path, encoding="utf-8") as f:
                self.assertEqual(f.read(), report.build_report(many(30), generated="g"))
            self.assertEqual(s["checked"], 30)
            self.assertNotIn("not_ok", s)

    def test_load_results(self):
        with tempfile.TemporaryDirectory() as d:
            one, lst = os.path.join(d, "a.json"), os.path.join(d, "b.json")
            with open(one, "w") as f:
                json.dump(res("ok", "a"), f)
            with open(lst, "w") as f:
                json.dump(many(4), f)
            self.assertEqual(len(report.load_results(one)), 1)
            self.assertEqual(len(report.load_results(lst)), 4)


class TestBadge(unittest.TestCase):
    def test_parses_as_xml(self):
        for args in [(), (1240,), (1240, 1203), (1, 0)]:
            root = ET.fromstring(report.badge_svg(*args))
            self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")
            self.assertEqual(root.get("role"), "img")
            self.assertIsNotNone(root.find("{http://www.w3.org/2000/svg}title"))

    def test_text(self):
        self.assertIn(">checked<", report.badge_svg())
        self.assertIn("1,240 pages · 97% usable", report.badge_svg(1240, 1203))

    def test_widths_grow(self):
        w = [int(ET.fromstring(report.badge_svg(*a)).get("width")) for a in [(5,), (1240,), (1240, 1203)]]
        self.assertEqual(w, sorted(w))
        self.assertLess(w[0], w[-1])

    def test_brand_design(self):
        # The plain badge is the 170x32 brand badge: dark card, ghost, "false" + orange "ok", divider, "checked".
        svg = report.badge_svg()
        root = ET.fromstring(svg)
        self.assertEqual((root.get("width"), root.get("height"), root.get("aria-label")), ("170", "32", "falseok: checked"))
        self.assertIn('rx="6" fill="#15181C"', svg)
        self.assertIn('fill="#E8590C" textLength="16" lengthAdjust="spacingAndGlyphs">ok<', svg)
        self.assertIn(">|<", svg)

    def test_layout_does_not_depend_on_fonts(self):
        # Every text run has its own x; every word has a fixed length; the right text ends inside the card.
        for args in [(), (1,), (1240, 1203), (10 ** 9, 10 ** 9)]:
            root = ET.fromstring(report.badge_svg(*args))
            texts = list(root.iter("{http://www.w3.org/2000/svg}text"))
            self.assertEqual(len(texts), 4)
            self.assertTrue(all(t.get("x") for t in texts))
            right = texts[-1]
            end = float(right.get("x")) + float(right.get("textLength"))
            self.assertLessEqual(end + 14, int(root.get("width")))
            self.assertAlmostEqual(float(right.get("textLength")), len(right.text) * 7.2)

    def test_system_fonts_only(self):
        svg = report.badge_svg(1240, 1203)
        for word in ("@font-face", "@import", "url(", "<style", "Space Grotesk", "JetBrains"):
            self.assertNotIn(word, svg)
        self.assertIn("sans-serif", svg)
        self.assertIn("monospace", svg)

    def test_bad_numbers(self):
        with self.assertRaises(ValueError):
            report.badge_svg(10, 11)
        with self.assertRaises(ValueError):
            report.badge_svg(None, 3)

    def test_no_remote_resources(self):
        svg = report.badge_svg(1240, 1203)
        self.assertNotIn("href", svg)
        self.assertEqual(re.findall(r"https?://[^\"]+", svg), ["http://www.w3.org/2000/svg"])

    def test_markdown(self):
        self.assertEqual(report.badge_markdown(), f"[![checked with falseok: checked](falseok-badge.svg)]({report.REPO})")
        line = report.badge_markdown(1240, 1203, image="docs/b.svg", link="report.html")
        self.assertEqual(line, "[![checked with falseok: 1,240 pages · 97% usable](docs/b.svg)](report.html)")


class TestSuggestion(unittest.TestCase):
    def test_small_runs_silent(self):
        with mock.patch.dict(os.environ, {"FALSEOK_QUIET": ""}):
            self.assertIsNone(report.suggestion_line(0))
            self.assertIsNone(report.suggestion_line(report.SUGGEST_MIN - 1))

    def test_large_run(self):
        with mock.patch.dict(os.environ, {"FALSEOK_QUIET": ""}):
            line = report.suggestion_line(1240)
        self.assertIn("1,240 pages", line)
        self.assertIn("falseok report", line)
        self.assertIn("FALSEOK_QUIET=1", line)
        self.assertNotIn("\n", line)

    def test_quiet(self):
        with mock.patch.dict(os.environ, {"FALSEOK_QUIET": "1"}):
            self.assertIsNone(report.suggestion_line(100000))
        with mock.patch.dict(os.environ, {"FALSEOK_QUIET": "0"}):
            self.assertIsNotNone(report.suggestion_line(100000))


if __name__ == "__main__":
    unittest.main()
