"""Fixes from the v6 fuzz run: per_host check, memory file errors, ASCII-only numbers, finite retry values, deep JSON."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

from falseok import check_api, check_page
from falseok.data import load_rows
from falseok.memory import SiteMemory


class V6Fixes(unittest.TestCase):
    def test_s1_per_host(self):
        for bad in (0, -1, True, 1.5, "3", None):
            with self.assertRaisesRegex(ValueError, "per_host must be at least 1"):
                SiteMemory(per_host=bad)
        self.assertEqual(SiteMemory(per_host=1).per_host, 1)

    def test_s2_bad_memory_files(self):
        deep = "[" * 100000
        for text in (deep, '{"per_host": 1e999}', '{"per_host": 2, "hosts": {"a": [{"k": "x"}]}}', "[1]", "nope"):
            with tempfile.TemporaryDirectory() as d:
                path = os.path.join(d, "m.json")
                with open(path, "w") as f:
                    f.write(text)
                with self.assertRaisesRegex(ValueError, "^not a falseok memory file"):
                    SiteMemory.load(path)
                r = subprocess.run([sys.executable, "-m", "falseok", "page", "--help"], capture_output=True)
                self.assertEqual(r.returncode, 0)

    def test_s3_ascii_digits_only(self):
        self.assertEqual(check_page("<html><body>hello</body></html>", status="٤٠٤").reason,
                         check_page("<html><body>hello</body></html>", status="abc").reason)
        r = check_api('{"status": "¹²³", "error": "x"}')
        self.assertIsNotNone(r)
        r = check_api('{"status": "٤٠٤", "error": "x"}')
        self.assertIsNotNone(r)
        r = check_api('{"error": "slow down", "retry_after": "٣٠"}', status=429)
        self.assertIsNone(r.retry_after)

    def test_s4_non_finite_retry(self):
        for v in ("1e999", "1" + "0" * 400, "NaN"):
            r = check_api('{"error": "slow down", "retry_after": %s}' % v, status=429)
            self.assertIsNone(r.retry_after)
            json.dumps(r.to_dict(), allow_nan=False)

    def test_s5_deep_json(self):
        deep = "[" * 100000
        self.assertIsNotNone(check_api(deep))
        self.assertIsNotNone(check_api("cb(" + deep + ")"))
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "deep.json")
            with open(path, "w") as f:
                f.write(deep)
            try:
                load_rows(path)
            except ValueError:
                pass
            for args in (["data", path], ["api", path], ["badge", path], ["report", path]):
                r = subprocess.run([sys.executable, "-m", "falseok", *args], capture_output=True, text=True)
                self.assertNotIn("Traceback", r.stderr, args)
                self.assertIn(r.returncode, (0, 1, 2), args)

    def test_s5_check_page_deep_json(self):
        # Between about 500 and 100,000 levels the answer ("data" or "not valid JSON") depends on the Python version's
        # parser limit (about 1,000 on 3.10/3.11, far more on 3.12+): only 200 and 200,000 levels are asserted.
        for n in (200000, 200):
            body = ('{"x":"<script>","y":' + "[" * n + "]" * n + "}").encode()
            r = check_page(body, status=200, headers={"content-type": "application/json"})
            json.dumps(r.to_dict(), allow_nan=False)
            if n == 200:
                self.assertEqual(r.content_kind if hasattr(r, "content_kind") else "data", "data")

    def test_s5_deep_signatures_file(self):
        from falseok.page import _read_rules
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "s.json")
            with open(path, "w") as f:
                f.write("[" * 100000)
            with self.assertRaisesRegex(ValueError, "not valid JSON"):
                _read_rules(path)

    def test_a_unreadable_address_is_absent(self):
        page = "<html><body>" + "hello world " * 20 + "</body></html>"
        base = check_page(page, status=200, url="https://a.example/x")
        for kw in ({"final_url": "http://[zz]/"}, {"url": "http://[zz]/"}):
            r = check_page(page, status=200, **kw)
            json.dumps(r.to_dict(), allow_nan=False)
        r = check_page(page, status=200, url="https://a.example/x", final_url="http://[zz]/")
        self.assertEqual(r.to_dict(), base.to_dict())

    def test_b_c_retry_after_header(self):
        page = "<html><body>busy</body></html>"
        for value in ("Sat, 05 Dec \u0662\u0660\u0662\u0666 10:00:00 GMT", "garbage", "9" * 400):
            r = check_page(page, status=429, headers={"Retry-After": value})
            self.assertIsNone(r.retry_after, value)
            json.dumps(r.to_dict(), allow_nan=False)
        self.assertEqual(check_page(page, status=429, headers={"Retry-After": "30"}).retry_after, 30.0)

    def test_d_float_status(self):
        from falseok.page import _status
        self.assertEqual(_status(404.0), 404)
        for bad in (404.5, float("nan"), float("inf"), True):
            self.assertIsNone(_status(bad))
        page = "<html><body>hello</body></html>"
        self.assertEqual(check_page(page, status=404.0).to_dict(), check_page(page, status=404).to_dict())

    def test_f2_option_types(self):
        page = "<html><body>hello</body></html>"
        self.assertEqual(check_page(page, min_text="150").to_dict(), check_page(page, min_text=150).to_dict())
        for bad in ("abc", None, [], 1j):
            with self.assertRaisesRegex(TypeError, "^min_text must be a number$"):
                check_page(page, min_text=bad)
        for name in ("disable_ids", "allow_categories"):
            for bad in (5, 5.5, True, object(), ["x", ["y"]], [{"a": 1}], [{"a"}], (x for x in [["y"]])):
                with self.assertRaisesRegex(TypeError, f"^{name} must be a string or a list of strings$"):
                    check_page(page, **{name: bad})
        with self.assertRaisesRegex(TypeError, "^signatures must be a list of rules$"):
            check_page(page, signatures=5)
        # what 0.5 accepted stays accepted: odd numbers, one id as a string, ids that are not strings
        for ok in (0, 150, 150.0, -1, 1.5, True, False, float("nan"), float("inf"), float("-inf"), 10 ** 400, 2 ** 63, 1e308):
            check_page(page, min_text=ok)
        check_page(page, disable_ids="password-form", allow_categories="login_wall")
        check_page(page, disable_ids=("password-form",), allow_categories={"login_wall"})
        check_page(page, disable_ids=frozenset(), allow_categories=[], signatures=[])
        check_page(page, disable_ids=[1, None, 2.5, ("a", "b")])
        with self.assertRaisesRegex(ValueError, "unknown category"):
            check_page(page, allow_categories=["bogus"])

    def test_f2_any_iterable_as_in_05(self):
        page = "<html><body>hello</body></html>"
        want = check_page(page, disable_ids=["too-little-text"]).to_dict()
        self.assertEqual(want["verdict"], "ok")
        for same in ({"too-little-text": 1}.keys(), {"too-little-text": 1}, {1: "too-little-text"}.values(),
                     (x for x in ["too-little-text"]), iter(["too-little-text"]), "too-little-text"):
            self.assertEqual(check_page(page, disable_ids=same).to_dict(), want)
        r = check_page(page, allow_categories=(x for x in ["login_wall"]))
        self.assertEqual(r.to_dict(), check_page(page, allow_categories=["login_wall"]).to_dict())
        check_page(page, allow_categories={"login_wall": 1}.keys())
        # bytes iterate as ints, which are no category (as in 0.5); a number-like min_text and empty rule sets still run
        with self.assertRaisesRegex(ValueError, "unknown category"):
            check_page(page, allow_categories=b"x")
        from decimal import Decimal
        from fractions import Fraction
        for ok in (Decimal(5), Fraction(1, 2)):
            check_page(page, min_text=ok)
        for empty in ({}, (), set(), "", b""):
            self.assertEqual(check_page(page, signatures=empty).to_dict(), check_page(page, signatures=[]).to_dict())
        with self.assertRaisesRegex(TypeError, "^signatures must be a list of rules$"):
            check_page(page, signatures=[1])

    def test_f2_deep_json_api(self):
        r = check_api("[" * 200000 + "]" * 200000)
        self.assertEqual(r.verdict, "invalid_payload")
        self.assertIn("nested too deep", r.reason)


if __name__ == "__main__":
    unittest.main()
