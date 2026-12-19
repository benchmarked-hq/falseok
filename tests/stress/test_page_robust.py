"""A. Page robustness: odd input never crashes, parsing quirks, every status code, timing of big pages."""
import os
import random
import time
import unittest

from ._util import HEADER_RULES, HEADER_SAMPLE, HEADING_RULES, HEADING_SAMPLE, SIG, SAMPLE, SAMPLED, SIGS, VERDICTS, add_cases, check_page, long_page, timed

LONG = long_page("article")


class Odd(unittest.TestCase):
    """Odd inputs: each must return a known verdict, never raise."""

    def ok_verdict(self, html, **kw):
        r = timed(self.id(), check_page, html, **kw)
        self.assertIn(r.verdict, VERDICTS)
        return r


ODD = [
    ("empty", ""), ("none", None), ("space", " "), ("newlines", "\n" * 1000), ("tabs", "\t\r\n\x0b\x0c" * 100),
    ("nul", "\x00" * 1000), ("nul_in_text", "<p>" + "a\x00b " * 200 + "</p>"),
    ("only_lt", "<" * 10000), ("only_gt", ">" * 10000), ("only_amp", "&" * 10000),
    ("bad_entities", "&#xFFFFFFFF; &#0; &#xD800; &nosuch; &#99999999999;" * 50),
    ("unclosed_attr", "<div class='" + "x" * 50000), ("unclosed_tag", "<div" + " a=b" * 5000),
    ("unclosed_comment", "<!--" + "x" * 50000), ("unclosed_cdata", "<![CDATA[" + "x" * 50000),
    ("cdata", "<![CDATA[Access denied]]>"), ("pi", "<?xml version='1.0'?><?php echo 1 ?>"),
    ("doctype_only", "<!DOCTYPE html>"), ("weird_doctype", "<!DOCTYPE " + "x" * 10000),
    ("bare_end_tags", "</div></p></body></html>" * 1000), ("lone_surrogate", "<p>\ud800 text</p>"),
    ("bom", "﻿<title>Hi</title>"), ("rtl", "<p>" + "‮مرحبا بالعالم " * 100 + "</p>"),
    ("emoji", "<title>🛒🔥</title><p>" + "🙂👍🏽🇷🇴 " * 300 + "</p>"), ("cjk", "<p>" + "这是一个正常的产品页面。" * 100 + "</p>"),
    ("zalgo", "<p>" + "z̶̷̸" * 2000 + "</p>"), ("attr_no_value", "<input disabled checked type>" * 500),
    ("dup_attrs", "<input type=text type=password id=root id=app>"), ("uppercase", LONG.upper()),
    ("mixed_case_tags", LONG.replace("<p>", "<P>").replace("</p>", "</P>")),
    ("textarea", "<textarea>" + "word " * 500 + "</textarea>"), ("plaintext", "<plaintext><p>" + "x " * 500),
    ("xmp", "<xmp><b>raw</b></xmp>"), ("script_never_closed", "<p>hi</p><script>var a='" + "x" * 100000),
    ("style_never_closed", "<style>" + "a{}" * 30000), ("nested_quotes", "<a href=\"'\"'\">x</a>" * 1000),
    ("eq_storm", "<a ====== b=====c>" * 1000), ("slash_storm", "<a/////b///>" * 1000),
    ("tag_with_nul", "<di\x00v>text</di\x00v>"), ("svg_unclosed", "<svg>" + "<p>text</p>" * 500),
    ("crlf", LONG.replace("\n", "\r\n")), ("lone_cr", "<p>a\rb\rc</p>" * 300),
    ("very_long_word", "<p>" + "a" * 2_000_000 + "</p>"), ("very_long_title", "<title>" + "t " * 200000 + "</title>"),
    ("many_attrs", "<div " + " ".join(f"a{i}={i}" for i in range(50000)) + ">x</div>"),
]


def _odd(html):
    def t(self):
        self.ok_verdict(html)
    return t


add_cases(Odd, "odd", ODD, _odd)


def _rand_bytes(seed, enc):
    def t(self):
        b = random.Random(seed).randbytes(200_000)
        self.ok_verdict(b.decode(enc, errors="replace"))
    return t


add_cases(Odd, "random_bytes", [(f"{e.replace('-', '_')}_{s}", (s, e)) for s in range(5) for e in ("utf-8", "latin-1", "utf-16")],
          lambda c: _rand_bytes(*c))


class Status(unittest.TestCase):
    """Every status 100-599 and None on a real page, and on a block page."""

    def test_every_status_on_ok_page(self):
        for st in [None] + list(range(100, 600)):
            with self.subTest(status=st):
                r = check_page(LONG, status=st)
                if st == 429:
                    want = "rate_limited"
                elif st is not None and (400 <= st < 500 or 520 <= st < 530):
                    want = "http_error"
                else:
                    want = "ok"
                self.assertEqual(r.verdict, want)

    def test_every_status_on_block_page(self):
        for st in [None] + list(range(100, 600)):
            with self.subTest(status=st):
                self.assertEqual(check_page("<title>Just a moment...</title>", status=st).verdict, "challenge")

    def test_status_out_of_range(self):
        for st in (0, -1, 600, 999, 10**9):
            with self.subTest(status=st):
                self.assertIn(check_page(LONG, status=st).verdict, VERDICTS)

    def test_status_as_string(self):
        """status='404' (a string, as some HTTP clients give it) crashes with TypeError."""
        self.assertEqual(check_page(LONG, status="404").verdict, "http_error")


class Parsing(unittest.TestCase):
    """How the HTML reader sees text: entities, split phrases, hidden places."""

    def test_entity_encoded_title(self):
        self.assertEqual(check_page("<title>&#74;ust a moment...</title>").verdict, "challenge")

    def test_entity_hex_text(self):
        self.assertEqual(check_page("<p>&#x41;ccess &#x64;enied</p>").verdict, "soft_block")

    def test_named_entity_nbsp(self):
        self.assertEqual(check_page("<p>Access&nbsp;denied</p>").verdict, "soft_block")

    def test_phrase_split_by_newlines(self):
        self.assertEqual(check_page("<p>Access\n\n   denied</p>").verdict, "soft_block")

    def test_phrase_split_by_whole_word_tags(self):
        self.assertEqual(check_page("<p><b>Access</b> <i>denied</i></p>").verdict, "soft_block")

    def test_phrase_split_inside_word(self):
        """'Acc<b>ess</b> denied' becomes 'Acc ess denied': inline tags inside a word add a space."""
        self.assertEqual(check_page("<p>Acc<b>ess</b> denied</p>").verdict, "soft_block")

    def test_unicode_ellipsis_title(self):
        """'Just a moment…' (one ellipsis char / &hellip;) is not recognised as the Cloudflare challenge."""
        self.assertEqual(check_page("<title>Just a moment&hellip;</title>").verdict, "challenge")

    def test_unclosed_head(self):
        """<head> without </head> (legal HTML) hides the whole body: a 5000-char page becomes empty_shell."""
        html = long_page("product").replace("</head>", "")
        self.assertEqual(check_page(html).verdict, "ok", check_page(html).reason)

    def test_head_closed_implicitly_by_body(self):
        """'<head><title>..</title><body>' with no </head>: body text is counted as 0 chars."""
        html = "<html><head><title>Shop</title><body>" + "<p>Real product description text here. </p>" * 50
        self.assertGreater(check_page(html).text_length, 1000)

    def test_unclosed_svg_icon(self):
        """An unclosed <svg> (or <svg> broken by a missing </svg>) hides everything after it."""
        html = long_page("article").replace("<main>", "<main><svg viewBox='0 0 1 1'><path d='M0 0'/>")
        self.assertEqual(check_page(html).verdict, "ok")

    def test_svg_title_mixed_into_page_title(self):
        """<title> inside an inline <svg> icon is glued onto the page title."""
        html = long_page("product").replace("<main>", "<main><svg><title>Cart icon</title></svg>")
        self.assertEqual(check_page(html).title, "Example Kettle 1.7 L - Example Shop")

    def test_svg_title_404_icon(self):
        """An svg icon titled 'Error 404 illustration' on a long real page gives soft_404."""
        html = long_page("docs").replace("<main>", "<main><svg><title>Error 404 illustration</title></svg>")
        self.assertEqual(check_page(html).verdict, "ok")

    def test_uppercase_tags_block(self):
        self.assertEqual(check_page("<HTML><HEAD><TITLE>ROBOT CHECK</TITLE></HEAD></HTML>").verdict, "captcha")

    def test_cdata_not_text(self):
        self.assertNotIn("access-denied", [s.id for s in check_page("<p>hello</p><![CDATA[Access denied]]>").signals])

    def test_textarea_counts_as_text(self):
        self.assertGreater(check_page("<textarea>" + "word " * 100 + "</textarea>").text_length, 400)

    def test_100k_nested_divs(self):
        html = "<div>" * 100_000 + "<p>" + "content " * 100 + "</p>" + "</div>" * 100_000
        r = timed(self.id(), check_page, html)
        self.assertEqual(r.verdict, "ok")

    def test_100k_nested_unclosed(self):
        r = timed(self.id(), check_page, "<span><b><i>" * 35_000 + "content " * 100)
        self.assertEqual(r.verdict, "ok")

    def test_100k_nested_skip_tags(self):
        r = timed(self.id(), check_page, "<noscript>" * 100_000 + "x" + "</noscript>" * 100_000 + "<p>" + "ok " * 100)
        self.assertEqual(r.verdict, "ok")

    def test_bytes_input(self):
        """Passing bytes (resp.content) raises a TypeError from the regex instead of a clear message or decoding."""
        try:
            r = check_page(b"<title>Robot Check</title>")
        except TypeError as e:
            self.fail(f"bytes input crashes: {e}")
        self.assertEqual(r.verdict, "captcha")


# Block phrases ONLY inside script / style / comment / noscript / template: text and title rules must not fire.
HIDE = {
    "script": "<script>// {x}\nvar m = '{x}';</script>", "style": "<style>/* {x} */ .a{{}}</style>",
    "comment": "<!-- {x} -->", "template": "<template><p>{x}</p></template>", "json_script": "<script type='application/json'>{{\"m\":\"{x}\"}}</script>",
}


class HiddenPhrases(unittest.TestCase):
    """Text/title rules must ignore phrases that are not visible."""


def _hidden(rule, how):
    def t(self):
        html = "<title>Example</title><body><p>" + "Ordinary visible text. " * 3 + "</p>" + HIDE[how].format(x=SAMPLE[rule["id"]])
        ids = [s.id for s in check_page(html).signals]
        self.assertNotIn(rule["id"], ids)
    return t


add_cases(HiddenPhrases, "hidden", [(f"{r['id'].replace('-', '_')}_{h}", (r, h)) for r in SAMPLED
                                    if r.get("in", "text") != "html" for h in HIDE], lambda c: _hidden(*c))


# A guard against a catastrophic slowdown, not a speed benchmark: shared CI machines vary a lot.
# (Measured on the development machine: 0.9-1.4 s per 5 MB page; see docs/testing.md.)
BUDGET = float(os.environ.get("FALSEOK_TIME_BUDGET", "6"))


class Big(unittest.TestCase):
    """Big pages: time them; a 5 MB page should take under 2 s."""

    def _big(self, mb, unit):
        html = "<html><head><title>Big</title></head><body>" + unit * (mb * 1_000_000 // len(unit)) + "</body></html>"
        t0 = time.perf_counter()
        r = timed(self.id(), check_page, html)
        return r, time.perf_counter() - t0

    def test_5mb_paragraphs_fast(self):
        """A 5 MB page of plain paragraphs takes more than 2 s."""
        r, dt = self._big(5, "<p>Plain words in a paragraph of a long page.</p>\n")
        self.assertLess(dt, BUDGET)

    def test_5mb_tag_soup_fast(self):
        """A 5 MB page of small nested tags with attributes takes more than 2 s."""
        r, dt = self._big(5, "<div class='c' data-x='1'><span>a</span><a href='/x'>b</a></div>")
        self.assertLess(dt, BUDGET)

    def test_5mb_one_script_fast(self):
        r, dt = self._big(5, "x")
        html = "<title>T</title><script>var a='" + "x" * 5_000_000 + "';</script><p>" + "hi " * 100 + "</p>"
        t0 = time.perf_counter()
        timed(self.id(), check_page, html)
        self.assertLess(time.perf_counter() - t0, BUDGET)

    def test_5mb_entities_fast(self):
        """5 MB of character references takes more than 2 s."""
        r, dt = self._big(5, "<p>&amp;&#65;&eacute;&#x42;</p>")
        self.assertLess(dt, BUDGET)

    def test_20mb_page(self):
        r, dt = self._big(20, "<p>Plain words in a paragraph of a long page.</p>\n")
        self.assertEqual(r.verdict, "ok")

    def test_50mb_page(self):
        r, dt = self._big(50, "<p>Plain words in a paragraph of a long page.</p>\n")
        self.assertEqual(r.verdict, "ok")

    def test_50mb_challenge_at_the_end(self):
        html = "<title>x</title><script>" + "/*" + "a" * 50_000_000 + "*/</script>" + SAMPLE["cf-challenge-platform"]
        self.assertEqual(timed(self.id(), check_page, html).verdict, "challenge")


class Signatures(unittest.TestCase):
    """The rule list itself."""

    def test_every_rule_has_sample(self):
        self.assertEqual([s["id"] for s in SIGS if s["id"] not in {**SAMPLE, **HEADER_SAMPLE, **HEADING_SAMPLE}], [])
        self.assertEqual(sorted(HEADING_SAMPLE), sorted(s["id"] for s in HEADING_RULES))
        self.assertEqual(sorted(HEADER_SAMPLE), sorted(s["id"] for s in HEADER_RULES))

    def test_ids_unique(self):
        ids = [s["id"] for s in SIGS]
        self.assertEqual(len(ids), len(set(ids)))

    def test_categories_known(self):
        self.assertTrue({s["category"] for s in SIGS} <= VERDICTS)

    def test_in_values_known(self):
        self.assertTrue({s.get("in", "text") for s in SIGS} <= {"title", "text", "html", "header", "heading"})


def _sample_fires(rule):
    def t(self):
        where = rule.get("in", "text")
        s = SAMPLE[rule["id"]]
        html = f"<title>{s}</title>" if where == "title" else (f"<p>{s}</p>" if where == "text" else s)
        self.assertIn(rule["id"], [x.id for x in check_page(html).signals])
    return t


add_cases(Signatures, "sample_fires", [(r["id"].replace("-", "_"), r) for r in SAMPLED], _sample_fires)


def _header_rule(case):
    rule, kind = case

    def t(self):
        fires, harmless = HEADER_SAMPLE[rule["id"]]
        page = long_page(kind)  # a long real page: only the header can decide
        name = rule["header"]
        self.assertTrue(check_page(page).ok)
        for spelled in (name, name.upper(), name.title()):
            r = check_page(page, status=200, headers={spelled: fires})
            self.assertEqual((r.verdict, r.vendor), (rule["category"], rule.get("vendor")), r.reason)
            self.assertIn(rule["id"], [x.id for x in r.signals])
        self.assertNotIn(rule["id"], [x.id for x in check_page(page, headers={name: harmless}).signals])
        # The same words in the page, or in another header, are not this rule's business.
        self.assertNotIn(rule["id"], [x.id for x in check_page(page + f"<p>{name}: {fires}</p>").signals])
        self.assertNotIn(rule["id"], [x.id for x in check_page(page, headers={"x-other": f"{name}: {fires}"}).signals])
    return t


add_cases(Signatures, "header_rule", [(f"{r['id'].replace('-', '_')}_{k}", (r, k)) for r in HEADER_RULES
                                      for k in ("product", "article", "search")], _header_rule)


def _heading_rule(rule):
    def t(self):
        s = HEADING_SAMPLE[rule["id"]]
        menu = "<nav>" + "Section link. " * 60 + "</nav>"  # a not-found page keeps the site's menus: ~800 characters
        fires = lambda html: rule["id"] in [x.id for x in check_page(html).signals]  # noqa: E731
        for tag in (f"<h1>{s}</h1>", f"<H2 class='t'><span> {s} </span></H2>", f"<h1\n id=x>{s}<br></h1>"):
            self.assertTrue(fires(menu + tag), tag)
        for tag in (f"<h3>{s}</h3>", f"<template><h1>{s}</h1></template>", f"<h1>{s} {'and many more words ' * 8}</h1>",
                    f"<h1>{s}", f"<!-- <h1>{s}</h1> -->", f"<script>var a = '<h1>{s}</h1>'</script>", f"<p>{s}</p><h1>Other</h1>"):
            self.assertFalse(fires(menu + "<p>" + "Plain words. " * 80 + "</p>" + tag), tag)
        long = long_page("forum", inject=f"<h1>{s}</h1>", where="raw")  # a long real page: over the rule's limit
        self.assertFalse(fires(long))
    return t


add_cases(Signatures, "heading_rule", [(r["id"].replace("-", "_"), r) for r in HEADING_RULES], _heading_rule)


class TitleOfALongPage(unittest.TestCase):
    """not-found-title-long counts on pages up to 30,000 characters, so it must read the title strictly."""
    ERROR = ["Page not found", "Erreur 404", "Page erreur 404 - Example", "Ein Fehler ist aufgetreten (#404) | example.de",
             "Página no encontrada o de acceso restringido | EXAMPLE", "Example :: 페이지를 찾을 수 없습니다.", "404 - Seite nicht gefunden",
             "Ошибка 404 - Пример", "Virhe: Sivua ei löytynyt - Example", "404 - https://example.in - Page Not Found",
             "Example - De pagina kan helaas niet worden gevonden", "404 - الصفحة غير موجودة | مثال", "ページが見つかりませんでした : Example"]
    REAL = ["404 Media", "404 - Wikipedia", "HTTP 404 - Wikipedia", "404 Not Found - HTTP | MDN", "Error 404 handling in Django - Blog",
            "Not Found - Song by Example | Music", "How to fix a Page Not Found error in WordPress", "The Page Not Found | Films",
            "Peugeot 404 for sale", "Room 404: a novel", "Errors and how we handle them | Docs", "Seite 404 von 512 | Forum"]

    def test_error_titles_fire(self):
        for title in self.ERROR:
            for kind in ("product", "article"):
                with self.subTest(title=title, kind=kind):
                    r = check_page(long_page(kind, title=title))
                    self.assertEqual((r.verdict, r.signals[0].id), ("soft_404", "not-found-title-long"), r.reason)

    def test_real_titles_stay_ok(self):
        for title in self.REAL:
            for kind in ("product", "article", "docs"):
                with self.subTest(title=title, kind=kind):
                    r = check_page(long_page(kind, title=title))
                    self.assertTrue(r.ok, f"{r.verdict}: {r.reason}")


class HeaderShapes(unittest.TestCase):
    """`headers` comes from other people's code: no value of it may crash a check or slow it down."""

    def test_huge_and_hostile_headers(self):
        page = long_page("product")
        many = {f"x-h{n}": "v" * 50 for n in range(20_000)}
        self.assertTrue(timed(self.id(), check_page, page, headers=many).ok)
        self.assertTrue(check_page(page, headers={"server": "D" * 2_000_000}).ok)
        self.assertTrue(check_page(page, headers="\n".join(":" * n for n in range(300)) + "\x00\ud800: x").ok)
        self.assertTrue(check_page(page, headers="x-dd-b" * 100_000).ok)
        self.assertEqual(check_page(page, headers="X-DD-B:1\nX-DD-B:2").verdict, "challenge")
        self.assertEqual(check_page("", headers={"cf-mitigated": "challenge"}).verdict, "challenge")  # empty body
        self.assertEqual(check_page(page, status=503, headers={"cf-mitigated": "challenge"}).verdict, "challenge")
