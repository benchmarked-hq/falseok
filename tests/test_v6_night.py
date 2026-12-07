"""0.6: a result waiting to measure its text or count its scripts holds only the unread part of the page, and the
action field says retry (not stop) for a site that is down for now, drop (not render_js) for an empty page with no
script."""
import copy
import pickle
import unittest

from falseok import check_page
from falseok.page import _Page

ROW = "<div>" + "word " * 30 + "</div>\n"  # no paragraph: the check stops reading early on such a page
SCRIPT = '<script src="/a.js"></script>'
MAINT = "<p>Our site is currently under maintenance. Please come back soon.</p>"
DENIED = "<p>You don't have permission to access this page.</p>"


def held(result):
    """The reader a lazy result holds (None when nothing waits to be read)."""
    for name in ("_count_text", "_count_scripts"):
        f = result.__dict__.get(name)
        if f is not None:
            return next(c.cell_contents for c in f.__closure__ if isinstance(c.cell_contents, _Page))
    return None


class HeldMemoryTests(unittest.TestCase):
    def page(self, n=3000):
        return f"<html><head><title>Shop Product Page</title></head><body>{SCRIPT}{ROW * n}{SCRIPT * 3}</body></html>"

    def test_lazy_result_holds_only_the_rest(self):
        page = self.page()
        r = check_page(page)
        reader = held(r)
        self.assertIsNotNone(reader)  # still lazy: nothing measured past what the checks needed
        self.assertLess(len(reader.raw) + len(reader._shown), len(page))  # not the whole page twice
        self.assertIsNone(reader._markup)
        self.assertTrue(all(p == "" for p in reader._out[:reader._done]))

    def test_same_values_as_reading_everything(self):
        for n in (60, 400, 3000, 9000):
            page = self.page(n)
            whole = _Page(page)
            r = check_page(page)
            self.assertEqual(r.script_count, whole.scripts)
            self.assertEqual(r.text_length, len(whole.text))
            self.assertIsNone(held(r))  # read once: the reader is let go

    def test_copy_pickle_and_dict_unchanged(self):
        page = self.page()
        want = check_page(page).to_dict()
        self.assertEqual(pickle.loads(pickle.dumps(check_page(page))).to_dict(), want)
        self.assertEqual(copy.deepcopy(check_page(page)).to_dict(), want)
        r = check_page(page)
        r.text_length = 7  # set by hand: replaces the one waiting
        self.assertEqual((r.text_length, r.script_count), (7, want["script_count"]))


class ActionTests(unittest.TestCase):
    def step(self, body, **kw):
        r = check_page(f"<html><title>Shop</title><body>{body}</body></html>", **kw)
        return r.verdict, r.action

    def test_down_for_now_retries(self):
        self.assertEqual(self.step(MAINT), ("soft_block", "retry"))
        self.assertEqual(self.step(MAINT, status=503, headers={"Retry-After": "120"}), ("soft_block", "backoff"))
        fatal = "<p>Fatal error: Uncaught Exception in /var/www/x.php</p>"
        self.assertEqual(self.step(fatal), ("soft_block", "retry"))
        self.assertEqual(self.step("<p>Error 503</p>"), ("soft_block", "retry"))

    def test_refusal_still_stops(self):
        self.assertEqual(self.step(DENIED), ("soft_block", "stop"))
        self.assertEqual(self.step(MAINT + DENIED), ("soft_block", "stop"))  # a refusal among them wins

    def test_empty_without_script(self):
        self.assertEqual(check_page("").action, "drop")
        self.assertEqual(check_page("<html><body><p>Hi</p></body></html>").action, "drop")
        self.assertEqual(check_page("", status=503).action, "retry")
        self.assertEqual(check_page("", status=429, headers={"Retry-After": "5"}).action, "backoff")
        self.assertEqual(check_page("", status=404).action, "drop")
        self.assertEqual(check_page(f"<html><body>{SCRIPT}</body></html>").action, "render_js")  # a browser may help

    def test_verdicts_unchanged(self):
        r = check_page(f"<html><title>Shop</title><body>{MAINT}</body></html>")
        self.assertEqual((r.verdict, r.confidence, [x.id for x in r.signals]),
                         ("soft_block", "medium", ["under-maintenance", "too-little-text"]))


if __name__ == "__main__":
    unittest.main()
