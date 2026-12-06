"""0.6 speed work guards: a giant title stays cheap, and the rules read a title exactly up to TITLE_SCAN characters."""
import time
import unittest

from falseok import check_page
from falseok import page as P


class GiantTitle(unittest.TestCase):
    def test_one_megabyte_title_is_fast(self):
        html = "<html><head><title>" + "word " * 200000 + "</title></head><body>x</body></html>"
        check_page("<title>x</title>x")
        t0 = time.perf_counter()
        r = check_page(html)
        self.assertLess(time.perf_counter() - t0, 1.0)  # 0.5: about 1.3 s; now some 30 ms
        self.assertEqual(len(r.title), len(("word " * 200000).strip()))  # the title field stays whole

    def test_rule_sees_phrase_inside_the_cap(self):
        pad = "x" * (P.TITLE_SCAN - len(" page not found") - 1)
        r = check_page(f"<title>{pad} page not found</title><body>x</body>")
        self.assertIn("not-found-title", [s.id for s in r.signals])

    def test_rule_does_not_see_phrase_past_the_cap(self):
        pad = "x" * P.TITLE_SCAN
        r = check_page(f"<title>{pad} page not found</title><body>x</body>")
        self.assertNotIn("not-found-title", [s.id for s in r.signals])

    def test_title_at_the_cap_is_read_whole(self):
        title = "x" * (P.TITLE_SCAN - len(" page not found")) + " page not found"
        a = check_page(f"<title>{title}</title><body>x</body>")
        self.assertEqual(len(a.title), P.TITLE_SCAN)  # exactly the cap: its last character still read
        self.assertIn("not-found-title", [s.id for s in a.signals])
        b = check_page(f"<title>{title[:-1]}</title><body>x</body>")  # "page not foun": the rule does not match
        self.assertNotIn("not-found-title", [s.id for s in b.signals])


if __name__ == "__main__":
    unittest.main()
