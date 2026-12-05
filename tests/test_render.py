import json
import unittest

from falseok import check_page
from falseok.render import compare_rendered

_W = ("river stone garden lamp window copper bread violet harbor summer ladder pocket silver orchard cable "
      "meadow pillow ticket marble engine candle forest basket mirror canvas rocket").split()


def _page(words: int, title: str = "Garden notes") -> str:
    """A made-up article page with about `words` words of text."""
    body = " ".join(_W[i % len(_W)] for i in range(words))
    paras = "".join("<p>%s.</p>" % body[i:i + 300] for i in range(0, len(body), 300))
    return "<html><head><title>%s</title></head><body><main><h1>%s</h1>%s</main></body></html>" % (title, title, paras)


SHELL = "<html><head><title>App</title></head><body><div id='root'></div><script src='a.js'></script></body></html>"
BLOCK = ("<html><head><title>Just a moment...</title></head><body><h1>Checking your browser</h1>"
         "<div class='g-recaptcha'></div><p>Please verify you are human.</p></body></html>")
NOT_FOUND = "<html><head><title>Page not found</title></head><body><h1>404 Page not found</h1></body></html>"


class CompareRenderedTest(unittest.TestCase):
    def test_same(self):
        r = compare_rendered(_page(500), _page(520))
        self.assertEqual(r["outcome"], "same")
        self.assertEqual(r["static_verdict"], "ok")
        self.assertEqual(r["rendered_verdict"], "ok")

    def test_identical_pages_growth_one(self):
        r = compare_rendered(_page(400), _page(400))
        self.assertEqual(r["growth"], 1.0)
        self.assertEqual(r["outcome"], "same")

    def test_grew_from_shell(self):
        r = compare_rendered(SHELL, _page(600))
        self.assertEqual(r["outcome"], "grew_after_scripts")
        self.assertIn("characters of text as fetched", r["note"])
        self.assertIn(str(r["rendered_text_length"]), r["note"])

    def test_grew_three_times(self):
        r = compare_rendered(_page(300), _page(1200))
        self.assertGreaterEqual(r["rendered_text_length"], 3 * r["static_text_length"])
        self.assertEqual(r["outcome"], "grew_after_scripts")

    def test_not_grown_enough(self):
        r = compare_rendered(_page(300), _page(500))
        self.assertEqual(r["outcome"], "same")

    def test_browser_blocked_by_page(self):
        r = compare_rendered(_page(500), BLOCK)
        self.assertEqual(r["outcome"], "browser_blocked")
        self.assertEqual(r["static_verdict"], "ok")

    def test_browser_blocked_by_status(self):
        r = compare_rendered(_page(500), _page(500), rendered_status=403)
        self.assertEqual(r["outcome"], "browser_blocked")
        self.assertIn("403", r["note"])

    def test_browser_server_error_status(self):
        r = compare_rendered(_page(500), _page(500), rendered_status=503)
        self.assertEqual(r["outcome"], "browser_blocked")

    def test_differs_when_static_not_ok(self):
        r = compare_rendered(NOT_FOUND, NOT_FOUND)
        self.assertEqual(r["outcome"], "differs")

    def test_differs_when_verdicts_differ(self):
        r = compare_rendered(BLOCK, NOT_FOUND)
        self.assertEqual(r["outcome"], "differs")

    def test_empty_rendered(self):
        r = compare_rendered(_page(500), "")
        self.assertEqual(r["rendered_text_length"], 0)
        self.assertNotEqual(r["outcome"], "same")

    def test_none_rendered(self):
        r = compare_rendered(_page(500), None)
        self.assertEqual(r["rendered_text_length"], 0)

    def test_static_fields_match_check_page(self):
        for html, kw in ((_page(500), {}), (SHELL, {}), (NOT_FOUND, {"status": 200}), (BLOCK, {"status": 403})):
            direct = check_page(html, **kw)
            r = compare_rendered(html, _page(900), **kw)
            self.assertEqual(r["static_verdict"], direct.verdict)
            self.assertEqual(r["static_confidence"], direct.confidence)
            self.assertEqual(r["static_text_length"], direct.text_length)

    def test_rendered_fields_match_check_page(self):
        direct = check_page(_page(700))
        r = compare_rendered(SHELL, _page(700))
        self.assertEqual(r["rendered_verdict"], direct.verdict)
        self.assertEqual(r["rendered_confidence"], direct.confidence)
        self.assertEqual(r["rendered_text_length"], direct.text_length)

    def test_growth_none_when_static_empty(self):
        r = compare_rendered("", _page(500))
        self.assertEqual(r["static_text_length"], 0)
        self.assertIsNone(r["growth"])

    def test_growth_rounded(self):
        r = compare_rendered(_page(300), _page(450))
        self.assertEqual(r["growth"], round(r["rendered_text_length"] / r["static_text_length"], 2))

    def test_deterministic_and_key_order(self):
        a = compare_rendered(SHELL, _page(600))
        b = compare_rendered(SHELL, _page(600))
        self.assertEqual(a, b)
        self.assertEqual(list(a), list(b))
        self.assertEqual(list(a)[:2], ["static_verdict", "static_confidence"])
        self.assertEqual(list(a)[-2:], ["outcome", "note"])

    def test_json_serialisable(self):
        r = compare_rendered(SHELL, _page(600), status=200, url="https://example.com/a")
        self.assertEqual(json.loads(json.dumps(r)), r)

    def test_bytes_input(self):
        r = compare_rendered(_page(500).encode(), _page(500).encode())
        self.assertEqual(r["outcome"], "same")


if __name__ == "__main__":
    unittest.main()
