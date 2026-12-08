"""0.7: the quiet block that answers with a valid, empty API result (expect_more, SiteMemory.check_api)."""
import json
import unittest

from falseok import SiteMemory, check_api, check_page
from falseok.api import _hollow
from falseok.memory import EMPTY_RUN

# The shape seen on 8 Dec 2026: HTTP 200, well-formed JSON, zero results, for every search.
QUIET = {"data": {"search_main": {"search_results_connection": {"count": 0, "edges": [],
                                                                "page_info": {"end_cursor": None}}}}}
FULL = {"data": {"search_main": {"search_results_connection": {"count": 2, "edges": [{"node": 1}, {"node": 2}]}}}}


class Hollow(unittest.TestCase):
    def test_empty_shapes(self):
        for v in ([], {"hits": []}, QUIET, {"query": {"searchinfo": {"totalhits": 0}, "search": []}, "batchcomplete": ""},
                  {"numFound": 0, "docs": [], "q": "x"}, {"a": {"b": {"c": {"d": {"e": {"items": []}}}}}}):
            self.assertTrue(_hollow(v), v)

    def test_not_empty(self):
        for v in (FULL, [1], {"id": 1, "name": "x"}, {}, None, "", 0, {"total": 3, "items": []},
                  {"count": 1.5, "x": []}, {"a": {"b": {"c": {"d": {"e": {"f": {"items": []}}}}}}},
                  {"tags": [], "more": [{"x": 1}]}):
            self.assertFalse(_hollow(v), v)

    def test_bool_count_is_not_a_count(self):
        self.assertTrue(_hollow({"count": True, "items": []}))

    def test_common_api_shapes(self):
        for v in ({"data": {"items": [], "total": 0}}, {"data": {"search": {"edges": [], "pageInfo": {"hasNextPage": False}}}},
                  {"hits": {"total": {"value": 0, "relation": "eq"}, "hits": []}}, {"results": [], "next": None},
                  {"meta": {"page": 3}, "data": []}):
            self.assertTrue(_hollow(v), v)
        for v in ({"data": {"items": [{"id": 1}]}}, {"data": {"search": {"edges": [{"node": {}}]}}},
                  {"results": [], "count": 12}, {"items": None}, {"items": {}}, {"items": "none"}):
            self.assertFalse(_hollow(v), v)

    def test_deep_dict_is_not_read_as_empty(self):
        deep = {"items": []}
        for _ in range(8):
            deep = {"x": deep}
        self.assertFalse(_hollow({"list": [], "deep": deep}))
        self.assertTrue(_hollow({"list": [], "a": {"b": {"c": {"d": {"e": {}}}}}}))

    def test_huge_body(self):
        self.assertFalse(_hollow({"items": list(range(500_000))}))
        self.assertTrue(_hollow({f"k{i}": [] for i in range(100_000)}))


class ExpectMore(unittest.TestCase):
    def test_default_unchanged(self):
        for body in (QUIET, json.dumps(QUIET), "[]", FULL):
            self.assertEqual(check_api(body).to_dict(), check_api(body, expect_more=False).to_dict())
        self.assertEqual(check_api(QUIET).verdict, "ok")

    def test_empty_after_more(self):
        r = check_api(json.dumps(QUIET), status=200, expect_more=True)
        self.assertEqual((r.verdict, r.action, r.confidence), ("empty_shell", "retry", "low"))
        self.assertEqual(r.signals[-1].id, "api-empty-after-more")
        self.assertTrue(r.reason.startswith("api-empty-after-more"))

    def test_items_stay_ok(self):
        self.assertEqual(check_api(FULL, expect_more=True).verdict, "ok")
        self.assertEqual(check_api({"id": 1}, expect_more=True).verdict, "ok")

    def test_errors_keep_their_verdict(self):
        self.assertEqual(check_api('{"error": "rate limit exceeded"}', expect_more=True).verdict, "rate_limited")
        self.assertEqual(check_api("", expect_more=True).verdict, "empty_shell")
        r = check_api("<html><title>Just a moment...</title></html>", status=403, expect_more=True)
        self.assertNotEqual(r.verdict, "ok")

    def test_with_empty_is_error(self):
        r = check_api(QUIET, empty_is_error=True, expect_more=True)
        self.assertEqual(r.verdict, "empty_shell")

    def test_with_expect(self):
        r = check_api(QUIET, expect_more=True, expect={"keys": ["data.search_main"]})
        self.assertEqual(r.verdict, "empty_shell")
        self.assertEqual([s.id for s in r.signals][:1], ["api-empty-after-more"])
        r = check_api(FULL, expect_more=True, expect={"keys": ["data.nothing"]})
        self.assertEqual(r.verdict, "missing_content")


class EmptyRun(unittest.TestCase):
    def ask(self, mem, body, q, **kw):
        return mem.check_api(body, url=f"https://api.example.com/search?q={q}", **kw)

    def test_k_is_measured_value(self):
        self.assertGreaterEqual(EMPTY_RUN, 2)

    def test_run_after_items_is_flagged(self):
        mem = SiteMemory()
        self.assertEqual(self.ask(mem, FULL, "a").verdict, "ok")
        verdicts = [self.ask(mem, QUIET, f"q{i}").verdict for i in range(EMPTY_RUN + 2)]
        self.assertEqual(verdicts, ["ok"] * (EMPTY_RUN - 1) + ["empty_shell"] * 3)
        r = self.ask(mem, QUIET, "last")
        self.assertEqual((r.action, r.confidence, r.signals[-1].id), ("retry", "low", "api-empty-run"))

    def test_one_empty_alone_never(self):
        mem = SiteMemory()
        for i in range(30):
            self.assertEqual(self.ask(mem, FULL, f"f{i}").verdict, "ok")
            self.assertEqual(self.ask(mem, QUIET, f"e{i}").verdict, "ok")

    def test_needs_items_first(self):
        mem = SiteMemory()
        self.assertEqual({self.ask(mem, QUIET, f"q{i}").verdict for i in range(10)}, {"ok"})

    def test_same_request_counts_once(self):
        mem = SiteMemory()
        self.ask(mem, FULL, "a")
        self.assertEqual({self.ask(mem, QUIET, "same").verdict for _ in range(10)}, {"ok"})

    def test_items_reset_the_run(self):
        mem = SiteMemory()
        self.ask(mem, FULL, "a")
        for i in range(EMPTY_RUN - 1):
            self.ask(mem, QUIET, f"q{i}")
        self.ask(mem, FULL, "b")
        self.assertEqual(self.ask(mem, QUIET, "z").verdict, "ok")

    def test_request_key_for_one_address(self):
        mem = SiteMemory()
        url = "https://api.example.com/graphql"
        mem.check_api(FULL, url=url, request="v=1")
        got = [mem.check_api(QUIET, url=url, request=f"v={i}").verdict for i in range(2, 2 + EMPTY_RUN)]
        self.assertEqual(got[-1], "empty_shell")
        mem2 = SiteMemory()
        mem2.check_api(FULL, url=url)
        self.assertEqual({mem2.check_api(QUIET, url=url).verdict for _ in range(10)}, {"ok"})

    def test_endpoints_apart(self):
        mem = SiteMemory()
        mem.check_api(FULL, url="https://api.example.com/a")
        for i in range(EMPTY_RUN + 1):
            self.assertEqual(mem.check_api(QUIET, url=f"https://api.example.com/b?q={i}").verdict, "ok")
            self.assertEqual(mem.check_api(QUIET, url=f"https://other.example.com/a?q={i}").verdict, "ok")

    def test_errors_not_counted(self):
        mem = SiteMemory()
        self.ask(mem, FULL, "a")
        for i in range(EMPTY_RUN - 1):
            self.ask(mem, QUIET, f"q{i}")
        self.assertEqual(self.ask(mem, '{"error": "rate limit"}', "x").verdict, "rate_limited")
        self.assertEqual(self.ask(mem, QUIET, "last").verdict, "empty_shell")

    def test_without_url_or_memory_unchanged(self):
        mem = SiteMemory()
        for i in range(10):
            self.assertEqual(mem.check_api(QUIET if i else FULL).to_dict(), check_api(QUIET if i else FULL).to_dict())

    def test_paging_requests_are_different_requests(self):
        mem = SiteMemory()
        url = "https://api.example.com/search?q=shoes"
        mem.check_api(FULL, url=url)
        got = [mem.check_api(QUIET, url=f"{url}&cursor=c{i}").verdict for i in range(EMPTY_RUN)]
        self.assertEqual(got[-1], "empty_shell")  # a blocked list paged on: every page empty

    def test_big_request_bodies(self):
        mem = SiteMemory()
        url = "https://api.example.com/graphql"
        mem.check_api(FULL, url=url)
        same = "x" * 100_000
        self.assertEqual({mem.check_api(QUIET, url=url, request=same).verdict for _ in range(10)}, {"ok"})
        got = [mem.check_api(QUIET, url=url, request=same + str(i)).verdict for i in range(EMPTY_RUN)]
        self.assertEqual(got[-1], "empty_shell")
        self.assertTrue(all(len(k) <= 256 for p in mem.endpoints.values() for k in p["run"]))

    def test_threads(self):
        import threading
        mem, errors = SiteMemory(), []

        def work(n):
            try:
                for i in range(300):
                    mem.check_api(FULL if i % 7 == 0 else QUIET, url=f"https://h{i % 50}.example.com/s?q={n}-{i}")
            except Exception as e:  # noqa: BLE001
                errors.append(e)

        ts = [threading.Thread(target=work, args=(n,)) for n in range(8)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(errors, [])
        self.assertLessEqual(len(mem.endpoints), 50)

    def test_not_saved(self):
        mem = SiteMemory()
        self.ask(mem, FULL, "a")
        self.assertEqual(mem.to_dict(), SiteMemory().to_dict())

    def test_page_verdicts_untouched(self):
        mem = SiteMemory()
        html = "<html><title>Hello</title><body>" + "word " * 400 + "</body></html>"
        self.assertEqual(mem.check_page(html, url="https://a.example.com/x").to_dict(),
                         check_page(html, url="https://a.example.com/x").to_dict())


if __name__ == "__main__":
    unittest.main()
