import unittest
from types import SimpleNamespace

from falseok import RunStats, check_page, check_response, report


PARA = "<p>" + "The west trail follows the river through a stand of birch trees. " * 4 + "</p>"
FULL = "<title>River walks</title><main>" + PARA * 14 + "</main>"


class FullPageTests(unittest.TestCase):
    def test_full_page(self):
        for status in (500, 502, 503):
            with self.subTest(status=status):
                r = check_page(FULL, status=status)
                self.assertEqual((r.ok, r.verdict, r.confidence, r.action), (True, "ok", "low", "keep"))
                self.assertEqual(r.reason, f"error status over a full page (HTTP {status})")
                self.assertEqual(r.signals, [])
        article = "<title>River walks</title>" + PARA * 5
        self.assertEqual(check_page(article, status=503).verdict, "ok")
        self.assertTrue(check_page(FULL.replace("River walks", "500 river walks"), status=503).ok)
        self.assertEqual(check_page(FULL, status=200).confidence, "high")
        self.assertEqual(check_page(FULL, status="503", expect="absent").verdict, "missing_content")

    def test_client_errors(self):
        for status, verdict, action in [(403, "http_error", "stop"), (404, "http_error", "drop"),
                                        (429, "rate_limited", "backoff")]:
            r = check_page(FULL, status=status)
            self.assertEqual((r.verdict, r.confidence, r.action), (verdict, "high", action))

    def test_refusals(self):
        cases = [
            (500, "<title>Error 500</title>Internal Server Error", "soft_block", "high", "retry"),
            (522, "Error code 522 Visit cloudflare.com for more information", "soft_block", "high", "stop"),
            (503, "<title>Access Denied</title>You do not have permission to access this resource.",
             "soft_block", "high", "stop"),
            (503, "<title>Notes</title><style>" + "x" * 50000 + "</style>gone", "empty_shell", "high", "retry"),
            (503, "<title>Notes</title>" + "words " * 50, "http_error", "high", "retry"),
            (500, FULL.replace("<main>", "<main>Internal Server Error"), "http_error", "medium", "retry"),
            (525, FULL, "http_error", "medium", "retry"),
            (503, FULL.replace("River walks", "Service Unavailable"), "http_error", "medium", "retry"),
            (502, "<h1>Bad Gateway</h1>" + FULL, "http_error", "medium", "retry"),
            (503, FULL.replace("River walks", "Page not found"), "soft_404", "high", "drop"),
            (503, "<title>Notes</title><input type=password>Sign in", "login_wall", "high", "stop"),
            (503, "<title>Index</title>" + "Menu " * 800 + "<script>" + PARA * 5 + "</script>",
             "http_error", "medium", "retry"),
        ]
        for status, html, verdict, confidence, action in cases:
            with self.subTest(status=status, verdict=verdict):
                r = check_page(html, status=status)
                self.assertEqual((r.verdict, r.confidence, r.action), (verdict, confidence, action))
        self.assertEqual(check_page(FULL, status=503, headers={"cf-mitigated": "challenge"}).verdict, "challenge")
        self.assertEqual(check_page(FULL, status=503, url="https://example.test/search?q=missing").verdict,
                         "http_error")

    def test_counts(self):
        r = check_response(SimpleNamespace(content=FULL, status_code=503, headers={"Retry-After": "30"}))
        self.assertEqual((r.to_dict()["ok"], r.action, r.retry_after), (True, "keep", 30))
        run = RunStats()
        run.add(r, kind="review")
        self.assertEqual(run.not_ok, 0)
        for source in ([r.to_dict()], run):
            s = report.summary(source)
            self.assertEqual((s["usable"], s["not_usable"], s["high_confidence"]), (1, 0, 0))
            self.assertEqual(s["verdicts"], {"ok": 1})
