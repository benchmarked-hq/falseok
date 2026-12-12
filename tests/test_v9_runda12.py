"""Round of 12 Dec 2026: verdicts seen wrong (or checked) on real runs of our actors and probes."""
import random
import string
import unittest
from pathlib import Path

from falseok import check_page

PAGES = Path(__file__).parent / "pages"


def page(name):
    return (PAGES / name).read_text(encoding="utf-8")


class EmptyErrorBody(unittest.TestCase):
    # httpbin.org/status/404, /500, /503: an error status with an empty body was named empty_shell ("the response is
    # empty"). The status speaks first; the action stays as it was (drop a 404, retry a 5xx).
    def test_status_first(self):
        for status, action in ((404, "drop"), (410, "drop"), (500, "retry"), (503, "retry")):
            for body in ("", "  \n", b""):
                with self.subTest(status=status, body=body):
                    r = check_page(body, status=status)
                    self.assertEqual(r.verdict, "http_error")
                    self.assertEqual(r.reason, f"HTTP status {status}")
                    self.assertEqual(r.action, action)
                    self.assertEqual(r.confidence, "high")

    def test_empty_without_error_status_is_still_empty(self):
        for status in (None, 200, 204, 302):
            with self.subTest(status=status):
                self.assertEqual(check_page("", status=status).verdict, "empty_shell")

    def test_header_and_429_still_win(self):
        self.assertEqual(check_page("", status=429).verdict, "rate_limited")
        self.assertEqual(check_page("", status=403, headers={"cf-mitigated": "challenge"}).verdict, "challenge")


class BannedAccess(unittest.TestCase):
    # A ban page for datacenter IPs (seen 12 Dec 2026, HTTP 403, ~8 KB, no anti-bot header): named empty_shell
    # ("76 chars of text"). Saved body, brand and ids removed.
    def test_ban_page_is_a_block(self):
        for status in (403, 200, None):
            with self.subTest(status=status):
                r = check_page(page("block_banned_access.html"), status=status)
                self.assertEqual(r.verdict, "soft_block", r.reason)
                self.assertTrue(r.reason.startswith("banned-access"), r.reason)
                self.assertEqual(r.action, "stop")

    def test_ip_ban_wording(self):
        r = check_page("<h1>Access denied</h1><p>The owner of this website (example.com) has banned your IP address "
                       "(192.0.2.1).</p>", status=403)
        self.assertEqual(r.verdict, "soft_block", r.reason)

    def test_long_page_mentioning_a_ban_stays_ok(self):
        prose = "<p>" + "Forum rules, moderators and how appeals work on this board, explained in full. " * 30 + "</p>"
        r = check_page("<title>Appeals</title><p>If the owner of this website has banned your access, write to us.</p>" + prose)
        self.assertTrue(r.ok, r.reason)


def _token_page(seed=7):
    """A long, real-looking product page (~750 KB) whose embedded JSON holds a random token with "kPsDk" in it."""
    rnd = random.Random(seed)
    chars = string.ascii_letters + string.digits
    rows = ",".join('{"id":%d,"sku":"%s","img":"/i/%s.jpg"}' % (i, "".join(rnd.choice(chars) for _ in range(40)),
                                                              "".join(rnd.choice(chars) for _ in range(30)))
                    for i in range(7500))
    token = "".join(rnd.choice(chars) for _ in range(20)) + "kPsDk" + "".join(rnd.choice(chars) for _ in range(20))
    data = '{"props":{"items":[%s],"session":"%s"}}' % (rows, token)
    return ("<!doctype html><html><head><title>Trail running shoes</title>"
            "<script src='/_next/static/chunks/main.js'></script>"
            '<script id="__NEXT_DATA__" type="application/json">' + data + "</script></head><body><div id='__next'>"
            "<h1>Trail running shoes</h1><p>" + "Light shoes with a firm grip for long runs on rough ground. " * 12 +
            "</p></div></body></html>")


class KasadaContext(unittest.TestCase):
    # A good 750 KB page was named "challenge ... kasada (html: "kPsDk")": the five letters inside a random token.
    def test_token_letters_are_not_kasada(self):
        html = _token_page()
        self.assertGreater(len(html), 700_000)
        self.assertIn("kPsDk", html)
        r = check_page(html, status=200)
        self.assertNotIn("kasada", [x.id for x in r.signals], r.reason)
        self.assertTrue(r.ok, r.reason)

    def test_real_kasada_still_found(self):
        script = "<script src='/149e9513-01fa-4fb0-aad4-566afd725d1b/2d206a39-8ed7-437e-a3be-862e0f06eea3/ips.js?x=1'></script>"
        sdk = ("<script>window.KPSDK={};KPSDK.now=typeof performance!=='undefined'&&performance.now?"
               "performance.now.bind(performance):Date.now.bind(Date);KPSDK.start=KPSDK.now();</script>")
        for name, html in (("ips.js", script), ("sdk object", sdk), ("both", sdk + script),
                           ("configure", "<script>KPSDK.configure([{protocol:'https:'}])</script>")):
            with self.subTest(name):
                r = check_page("<html><head></head><body>" + html + "</body></html>", status=429)
                self.assertEqual(r.verdict, "challenge", r.reason)
                self.assertEqual(r.vendor, "Kasada")


class PerimeterXBlock(unittest.TestCase):
    # 10 Dec 2026 one of our actors named a PerimeterX block page only empty_shell; 0.8.1 already says challenge.
    def test_px_block_page_is_a_challenge(self):
        html = ("<html><head><title>Access to this page has been denied</title>"
                "<script>window._pxAppId='PX00000000';window._pxJsClientSrc='/00000000/init.js';</script>"
                "<script src='/00000000/captcha/captcha.js?a=c&m=0'></script></head><body>"
                "<div class='px-captcha-error-container'><h1>Access to this page has been denied</h1>"
                "<p>Press &amp; Hold to confirm you are a human (and not a bot).</p><div id=\"px-captcha\"></div>"
                "<p>Reference ID 00000000-0000-0000-0000-000000000000</p></div></body></html>")
        for status in (403, 200):
            with self.subTest(status=status):
                r = check_page(html, status=status)
                self.assertEqual(r.verdict, "challenge", r.reason)
                self.assertEqual(r.vendor, "PerimeterX")


class CloudflareMitigated403(unittest.TestCase):
    # A Cloudflare interactive challenge sent as 403 with "cf-mitigated: challenge" (our probe, 12 Dec 2026;
    # tokens, ray id, IP and site removed). Flagged today: it must stay so.
    def test_stays_flagged(self):
        r = check_page(page("block_cf_mitigated_403.html"), status=403,
                       headers={"cf-mitigated": "challenge", "server": "cloudflare", "content-type": "text/html; charset=UTF-8"})
        self.assertEqual(r.verdict, "challenge", r.reason)
        self.assertEqual(r.vendor, "Cloudflare")
        self.assertEqual(r.action, "stop")
        self.assertEqual(r.confidence, "high")
        self.assertIn("cf-mitigated-header", [x.id for x in r.signals])

    def test_body_alone_is_flagged(self):
        self.assertEqual(check_page(page("block_cf_mitigated_403.html"), status=403).verdict, "challenge")


if __name__ == "__main__":
    unittest.main()
