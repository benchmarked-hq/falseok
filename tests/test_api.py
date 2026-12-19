"""check_api: JSON endpoint answers that are errors, block pages or empty, and the normal answers that must stay ok."""
import gzip
import json
import time
import unittest

from falseok.api import check_api
from falseok.page import ACTIONS, VERDICTS


def run(body, **kw):
    """check_api on a value given as Python data, sent as its JSON text."""
    return check_api(json.dumps(body), **kw)


class Shape(unittest.TestCase):
    def test_fields_are_valid(self):
        for body in ['{"a": 1}', '{"error": "x"}', "", "<html><body>hi</body></html>", "{", "[]"]:
            r = check_api(body)
            self.assertIn(r.verdict, VERDICTS)
            self.assertIn(r.action, ACTIONS)
            self.assertIn(r.confidence, ("high", "medium", "low"))
            self.assertTrue(r.reason)
            self.assertIsInstance(r.to_dict(), dict)

    def test_parsed_input(self):
        self.assertEqual(check_api({"error": "boom"}).verdict, "http_error")
        self.assertEqual(check_api([{"id": 1}]).verdict, "ok")


class HtmlInsteadOfJson(unittest.TestCase):
    def test_block_page_judged_by_core(self):
        page = ("<html><head><title>Just a moment...</title></head><body><div id='cf-browser-verification'>"
                "Checking your browser before accessing</div><script>window._cf_chl_opt={}</script></body></html>")
        r = check_api(page, status=200, headers={"content-type": "application/json"})
        self.assertNotEqual(r.verdict, "ok")
        self.assertTrue(any(s.id == "api-html-not-json" for s in r.signals))
        self.assertIn("JSON was expected", r.reason)

    def test_normal_html_is_ok_but_low(self):
        page = "<!doctype html><html><head><title>Docs</title></head><body>" + "<p>%s</p>" % ("word " * 400) + "</body></html>"
        r = check_api(page)
        self.assertEqual(r.verdict, "invalid_payload")
        self.assertEqual(r.confidence, "low")
        self.assertEqual(r.signals[-1].id, "api-html-not-json")

    def test_xml_is_not_json(self):
        r = check_api('<?xml version="1.0"?><rss><channel/></rss>')
        self.assertEqual((r.verdict, r.signals[0].id), ("invalid_payload", "api-not-json"))


class NotParseable(unittest.TestCase):
    def test_truncated(self):
        r = check_api('{"items": [{"id": 1}, {"id": 2')
        self.assertEqual((r.verdict, r.action, r.signals[0].id), ("invalid_payload", "retry", "api-truncated"))
        self.assertEqual(r.confidence, "medium")

    def test_garbage(self):
        r = check_api("OK")
        self.assertEqual((r.verdict, r.action, r.signals[0].id), ("invalid_payload", "drop", "api-not-json"))

    def test_empty_body(self):
        r = check_api(b"")
        self.assertEqual((r.verdict, r.signals[0].id, r.content_kind), ("empty_shell", "api-empty-body", "empty"))

    def test_204_empty_ok(self):
        self.assertEqual(check_api(b"", status=204).verdict, "ok")

    def test_binary(self):
        self.assertEqual(check_api(bytes(range(256)) * 20).verdict, "invalid_payload")

    def test_text_error_with_status(self):
        r = check_api("Too Many Requests", status=429, headers={"Retry-After": "30"})
        self.assertEqual((r.verdict, r.retry_after), ("rate_limited", 30.0))


class Wrappers(unittest.TestCase):
    def test_bom(self):
        self.assertEqual(check_api(b'\xef\xbb\xbf{"error": "invalid api key"}').verdict, "login_wall")

    def test_utf16_bom(self):
        self.assertEqual(check_api('{"a": [1]}'.encode("utf-16")).verdict, "ok")

    def test_gzip(self):
        self.assertEqual(check_api(gzip.compress(b'{"success": false, "message": "quota exceeded"}')).verdict,
                         "rate_limited")

    def test_hijack_prefixes(self):
        for prefix in (")]}'\n", ")]}',\n", "while(1);", "for(;;);"):
            self.assertEqual(check_api(prefix + '{"error": "not found"}').verdict, "soft_404", prefix)
            self.assertEqual(check_api(prefix + '{"rows": [1, 2]}').verdict, "ok", prefix)

    def test_jsonp(self):
        self.assertEqual(check_api('cb({"rows": [1]});').verdict, "ok")
        self.assertEqual(check_api('/**/ jQuery123.cb({"status": "error", "message": "rate limit"})').verdict,
                         "rate_limited")

    def test_nan_infinity_accepted(self):
        r = check_api('{"price": NaN, "max": Infinity, "rows": [1]}')
        self.assertEqual((r.verdict, r.confidence), ("ok", "medium"))


class Envelopes(unittest.TestCase):
    def test_problem_details_high(self):
        r = run({"type": "https://example.com/probs/out-of-credit", "title": "Not enough credit", "status": 403,
                 "detail": "Your balance is 30, but that costs 50."}, status=200)
        self.assertEqual((r.verdict, r.confidence, r.signals[0].id), ("soft_block", "high", "api-problem-details"))

    def test_problem_details_404(self):
        r = run({"title": "Not Found", "status": 404}, headers={"content-type": "application/problem+json"})
        self.assertEqual((r.verdict, r.action, r.confidence), ("soft_404", "drop", "high"))

    def test_graphql_failure(self):
        r = run({"data": None, "errors": [{"message": "Cannot query field 'x'", "locations": []}]})
        self.assertEqual((r.verdict, r.confidence, r.signals[0].id), ("http_error", "medium", "api-errors"))
        r = run({"errors": [{"message": "Throttled", "extensions": {"code": "THROTTLED"}}]})
        self.assertEqual(r.verdict, "rate_limited")

    def test_graphql_partial_low(self):
        r = run({"data": {"user": {"name": "a"}, "posts": None}, "errors": [{"message": "posts: internal error"}]})
        self.assertEqual((r.verdict, r.confidence), ("http_error", "low"))

    def test_jsonapi_errors(self):
        r = run({"errors": [{"status": "404", "title": "Resource not found", "code": "E1234"}]})
        self.assertEqual(r.verdict, "soft_404")
        r = run({"errors": [{"status": "401", "title": "Unauthorized"}]})
        self.assertEqual((r.verdict, r.action), ("login_wall", "stop"))

    def test_error_string_and_object(self):
        self.assertEqual(run({"error": "invalid_token", "error_description": "expired"}).verdict, "login_wall")
        r = run({"error": {"code": 429, "message": "Slow down", "retry_after": 12}})
        self.assertEqual((r.verdict, r.action, r.retry_after), ("rate_limited", "backoff", 12.0))
        self.assertEqual(run({"error": {"message": "Internal failure"}}).verdict, "http_error")
        self.assertEqual(run({"error": True, "msg": "captcha required"}).verdict, "captcha")

    def test_success_false(self):
        r = run({"success": False, "error": "Daily quota reached"})
        self.assertEqual((r.verdict, r.confidence, r.action), ("rate_limited", "high", "backoff"))
        r = run({"success": False})
        self.assertEqual((r.verdict, r.confidence), ("http_error", "medium"))
        self.assertEqual(run({"ok": False, "error": "not_authed"}).verdict, "login_wall")

    def test_jsend_status(self):
        self.assertEqual(run({"status": "fail", "data": {"title": "required"}}).verdict, "http_error")
        r = run({"status": "error", "message": "Access denied for this region"})
        self.assertEqual(r.verdict, "soft_block")

    def test_numeric_code_in_200(self):
        r = run({"code": 500, "message": "server busy"}, status=200)
        self.assertEqual((r.verdict, r.action, r.signals[0].id), ("http_error", "retry", "api-error-code"))
        self.assertEqual(run({"statusCode": 404, "message": "Cannot GET /x"}).verdict, "soft_404")
        self.assertEqual(run({"status_code": 403}).verdict, "soft_block")

    def test_one_level_down(self):
        r = run({"response": {"status": "error", "message": "Too many requests"}, "data": None})
        self.assertEqual(r.verdict, "rate_limited")
        self.assertTrue(r.signals[0].detail.startswith("response."))
        self.assertEqual(run({"meta": {"code": 401, "errorType": "invalid_auth"}}).verdict, "login_wall")

    def test_challenge_words(self):
        self.assertEqual(run({"error": "bot detection challenge failed"}).verdict, "challenge")

    def test_retry_after_header(self):
        r = run({"message": "slow down"}, status=429, headers={"retry-after": "7"})
        self.assertEqual((r.verdict, r.retry_after), ("rate_limited", 7.0))

    def test_error_status_plain_json(self):
        r = run({"id": 5}, status=500)
        self.assertEqual((r.verdict, r.action, r.signals[0].id), ("http_error", "retry", "api-http-status"))
        self.assertEqual(run({"detail": "Not found."}, status=404).verdict, "soft_404")


class Empty(unittest.TestCase):
    CASES = [None, {}, [], "", {"data": []}, {"results": [], "total": 0}, {"items": []},
             {"data": {"search": {"edges": []}}}, {"hits": {"total": 0, "hits": []}},
             {"success": True, "data": [], "meta": {"page": 1}}, {"data": None}]

    def test_empty_is_ok_low(self):
        for body in self.CASES:
            r = run(body)
            self.assertEqual((r.verdict, r.confidence, r.signals[0].id), ("ok", "low", "api-empty-result"), body)

    def test_empty_is_error(self):
        for body in self.CASES:
            r = run(body, empty_is_error=True)
            self.assertEqual((r.verdict, r.action), ("empty_shell", "retry"), body)

    def test_not_empty(self):
        for body in [{"results": [], "total": 12}, {"name": "x", "tags": []}, {"items": [{"id": 1}]}, [0],
                     {"id": 0}, 0, False, "text"]:
            r = run(body, empty_is_error=True)
            self.assertEqual(r.verdict, "ok", body)
            self.assertFalse(r.signals, body)


class MustNotTrigger(unittest.TestCase):
    def assertOk(self, body, **kw):
        r = run(body, **kw)
        self.assertEqual(r.verdict, "ok", (body, r.reason))
        self.assertFalse([s for s in r.signals if s.id != "api-empty-result"], body)

    def test_null_and_empty_errors(self):
        self.assertOk({"error": None, "data": [1]})
        self.assertOk({"error": False, "data": [1]})
        self.assertOk({"error": "", "data": [1]})
        self.assertOk({"error": 0, "data": [1]})
        self.assertOk({"errors": [], "data": {"a": 1}})
        self.assertOk({"errors": {}, "data": {"a": 1}})

    def test_success_values(self):
        self.assertOk({"success": True, "data": [1]})
        self.assertOk({"ok": True, "rows": [1]})
        self.assertOk({"status": "ok", "rows": [1]})
        self.assertOk({"status": 200, "rows": [1]})
        self.assertOk({"status": "success", "code": 0, "data": {"a": 1}})
        self.assertOk({"code": 200, "msg": "success", "data": [1]})

    def test_error_keys_deep_in_rows(self):
        rows = [{"id": i, "error": "timeout", "message": "row failed", "status": "error", "code": 500}
                for i in range(50)]
        self.assertOk({"data": rows, "total": 50})
        self.assertOk(rows)
        self.assertOk({"data": {"job": {"error": "x", "status": "error"}}})

    def test_codes_that_are_not_http(self):
        self.assertOk({"code": "404", "name": "Gift card", "price": 10})
        self.assertOk({"code": "DE", "country": "Germany"})
        self.assertOk({"code": "75001", "city": "Paris"})
        self.assertOk({"code": 75001, "city": "Paris"})
        self.assertOk({"code": 404, "name": "Room", "floor": 4, "beds": 2, "price": 90})
        self.assertOk({"id": 1, "status": 451, "items": [1, 2]})

    def test_status_error_in_list_items(self):
        self.assertOk([{"status": "error"}, {"status": "ok"}])
        self.assertOk({"results": [{"status": "error", "error": "x"}]})

    def test_message_alone(self):
        self.assertOk({"message": "Hello", "data": [1]})

    def test_large_payload_ok_and_fast(self):
        rows = [{"id": i, "title": "item %d" % i, "price": i * 1.5, "tags": ["a", "b"], "error": None}
                for i in range(1300)]
        body = json.dumps({"items": rows, "total": len(rows)}).encode()
        self.assertGreater(len(body), 100_000)
        self.assertOk(json.loads(body))
        t0 = time.perf_counter()
        for _ in range(20):
            r = check_api(body)
        each = (time.perf_counter() - t0) / 20
        self.assertEqual(r.verdict, "ok")
        self.assertLess(each, 0.05)


if __name__ == "__main__":
    unittest.main()
