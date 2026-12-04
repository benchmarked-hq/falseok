"""Property tests with hypothesis (skipped cleanly when hypothesis is not installed); derandomized, so reproducible."""
import os
import unittest

from ._util import VERDICTS, check_page
from falseok import compare

try:
    from hypothesis import HealthCheck, given, settings, strategies as st
    HAVE = True
except ImportError:  # pragma: no cover
    HAVE = False

if not HAVE:
    @unittest.skip("hypothesis not installed")
    class Props(unittest.TestCase):
        """Placeholder: the property tests need hypothesis."""

        def test_needs_hypothesis(self):
            pass

if HAVE:
    # FALSEOK_DEEP=20000 runs a long, random (not repeatable) hunt instead of the fixed 300 examples.
    _deep = int(os.environ.get("FALSEOK_DEEP", "0"))
    FIXED = settings(derandomize=not _deep, max_examples=_deep or 300, deadline=None,
                     suppress_health_check=list(HealthCheck))
    TAGS = st.sampled_from(["p", "div", "script", "style", "title", "head", "svg", "noscript", "b", "input", "template"])
    html_bits = st.lists(st.one_of(st.text(max_size=40), TAGS.map(lambda t: f"<{t}>"), TAGS.map(lambda t: f"</{t}>"),
                                   st.just("<input type=password>"), st.just("<!--"), st.just("-->")), max_size=60)
    values = st.one_of(st.none(), st.booleans(), st.integers(), st.floats(allow_nan=False), st.text(max_size=20),
                       st.lists(st.integers(), max_size=3))
    rows = st.lists(st.dictionaries(st.sampled_from(list("abcdef")), values, max_size=6), max_size=40)


    class Props(unittest.TestCase):
        """Properties that must hold for any input."""

        @FIXED
        @given(st.text(max_size=3000))
        def test_any_text_known_verdict(self, s):
            self.assertIn(check_page(s).verdict, VERDICTS)

        @FIXED
        @given(html_bits)
        def test_any_tag_soup_known_verdict(self, bits):
            self.assertIn(check_page("".join(bits)).verdict, VERDICTS)

        @FIXED
        @given(html_bits, st.one_of(st.none(), st.integers(100, 599)))
        def test_status_only_adds(self, bits, status):
            """With a status < 400 other than 429 the verdict never changes."""
            h = "".join(bits)
            if status is None or (status < 400):
                self.assertEqual(check_page(h, status=status).verdict, check_page(h).verdict)

        @FIXED
        @given(st.text(min_size=1, max_size=200))
        def test_text_in_comment_is_invisible(self, s):
            s = s.replace("-->", "")
            base = "<title>T</title><p>" + "word " * 50 + "</p>"
            self.assertEqual(check_page(base + f"<!--{s}-->").text_length, check_page(base).text_length)

        @FIXED
        @given(rows)
        def test_compare_self_no_row_or_field_issue(self, r):
            kinds = {i.kind for i in compare(r, r).issues}
            self.assertTrue(kinds <= {"duplicates", "block_text", "rows_dropped"}, kinds)

        @FIXED
        @given(rows)
        def test_compare_never_raises(self, r):
            compare(r)
            compare(r, list(reversed(r)))

        @FIXED
        @given(rows, st.randoms(use_true_random=False))
        def test_shuffle_invariant(self, r, rnd):
            """Shuffling rows changes the report: main_kind() breaks ties by row order (type_changed appears)."""
            s = r[:]
            rnd.shuffle(s)
            self.assertEqual({i.kind for i in compare(s, r).issues}, {i.kind for i in compare(r, r).issues})
