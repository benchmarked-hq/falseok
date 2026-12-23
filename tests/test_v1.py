"""1.0: the promise in docs/stability.md, the dataset requirements and the fixes made with them."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

import falseok as f
from falseok.cli import main
from falseok.page import ACTIONS

FIX = Path(__file__).resolve().parents[1] / "js/test/fixtures"
CONTRACT = json.loads((FIX / "contract.json").read_text(encoding="utf-8"))
CASES = json.loads((FIX / "data-check.json").read_text(encoding="utf-8"))


class Response:
    status_code = 200
    headers = {}

    def __init__(self, body):
        self.content = body


def cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main([str(a) for a in args])
    return code, out.getvalue(), err.getvalue()


def data(case):
    """`falseok data` on one case, run from the folder that holds its files."""
    here = os.getcwd()
    with tempfile.TemporaryDirectory() as d:
        os.chdir(d)
        try:
            Path(case["file"]).write_bytes(case["today"].encode())
            args = ["data", case["file"], *case["args"]]
            if case["before"] is not None:
                Path("before.json").write_bytes(case["before"].encode())
                args += ["--vs", "before.json"]
            return cli(*args)
        finally:
            os.chdir(here)


class Promise(unittest.TestCase):
    def test_names(self):
        self.assertEqual(sorted(f.VERDICTS), sorted(CONTRACT["verdicts"]))
        self.assertEqual(sorted(ACTIONS), sorted(CONTRACT["actions"]))
        self.assertEqual(sorted(f.__all__), CONTRACT["python"])

    def test_results(self):
        r = f.check_page("<title>Just a moment...</title>").to_dict()
        self.assertEqual(list(r), CONTRACT["page_result"])
        self.assertEqual(list(r["signals"][0]), CONTRACT["signal"])
        r = f.compare([], []).to_dict()
        self.assertEqual(list(r), CONTRACT["data_result"])
        self.assertEqual(list(r["issues"][0]), CONTRACT["issue"])
        self.assertEqual(f.SiteMemory().to_dict()["version"], CONTRACT["memory_version"])

    def test_command_line(self):
        codes = CONTRACT["exit_codes"]
        with tempfile.TemporaryDirectory() as d:
            good, bad = Path(d, "good.html"), Path(d, "bad.html")
            good.write_text("word " * 100)
            bad.write_text("")
            code, out, _ = cli("page", good, "--json")
            self.assertEqual(code, codes["passed"])
            self.assertEqual(list(json.loads(out)), CONTRACT["json_output"])
            self.assertEqual(json.loads(out)["schema_version"], CONTRACT["schema_version"])
            self.assertEqual(cli("page", bad)[0], codes["failed"])
            self.assertEqual(cli("page", good, Path(d, "none.html"))[0], codes["bad_input"])
            self.assertEqual(cli("page", bad, "--fail-rate", "0", "--fail-rate-min", "1")[0], codes["brake"])


class DataCheck(unittest.TestCase):
    def test_cases(self):
        """What each case must say; js/test/data.test.js replays the same outputs (js/test/expected.json)."""
        want = {
            "healthy": (0, "ok: 4 rows"), "against a baseline": (1, "price: 0% empty before, 25% now"),
            "min rows": (1, "rows_below_min: 4 rows, at least 5 required"), "min rows met": (0, "ok"),
            "min rows refused": (2, ""), "required in every row": (1, "price: filled in 3 of 4 rows, at least 100% required"),
            "required share met": (0, "ok"), "required field missing": (1, "seller: filled in 0 of 4 rows, at least 50%"),
            "required share refused": (2, ""), "required, never a note": (0, "ok: 3 rows\n"),
            "an unknown empty list": (2, "its list \\\"hotels\\\" is empty"), "a nested empty list": (2, ""),
            "a known empty list": (1, "the dataset is empty"), "one record": (0, "ok: 1 rows"),
            "quotes appear late": (0, "ok: 901 rows"), "semicolons and decimal commas": (0, "ok: 2 rows"),
            "old Mac line ends": (0, "ok: 2 rows"), "spaces after the comma": (0, "ok: 1 rows"),
            "a block page as a row": (1, "block_text"), "group": (0, "ok"), "constant": (1, "field_constant: h"),
            "type": (1, "was mostly number, now mostly text"), "broken JSON": (2, ""), "HTML": (2, "HTML page"),
            "comments before a CSV": (1, "PROBLEM: 29 rows"), "comments before a page": (2, ""),
            "errors are not rows": (1, "the dataset is empty"), "only errors": (2, ""),
            "a group that is an object": (1, "field_constant: price"), "a blank line first": (1, "the dataset is empty"),
            "Excel's separator line": (0, "ok: 1 rows"), "a higher share is kept": (1, "at least 100% required"),
            "a repeated wrong share": (2, ""), "a negative share": (2, ""), "no field name": (2, ""),
            "a comma in the header": (0, "ok: 2 rows"), "a comma in a TSV header": (0, "ok: 2 rows"),
        }
        self.assertEqual(set(want), {c["name"] for c in CASES})
        for case in CASES:
            with self.subTest(case["name"]):
                code, out, _ = data(case)
                self.assertEqual(code, want[case["name"]][0], out)
                self.assertIn(want[case["name"]][1], out)

    def test_quoted_cell_after_the_sample(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "a.csv")
            p.write_text("name,maker\n" + "plain,x\n" * 2000 + '"Chicken ""wings"", hot",y\n')
            self.assertEqual(f.load_rows(p)[-1], {"name": 'Chicken "wings", hot', "maker": "y"})

    def test_require_forms(self):
        rows = [{"a": 1}, {"a": None}]
        for want, ok in (("a", False), (["a"], False), ({"a": 0.5}, True), ({"a": 0.51}, False), (None, True)):
            with self.subTest(want=want):
                self.assertEqual(f.compare(rows, require=want).ok, ok)


class Answers(unittest.TestCase):
    def test_json_error_through_check_response(self):
        for check in (f.check_response, f.SiteMemory().check_response):
            self.assertEqual(check(Response(b'{"error": "quota"}')).verdict, "rate_limited")
            for fine in (b'{"items": [1], "error": null}', b"[]", b"<?xml version='1.0'?><a>text</a>"):
                self.assertTrue(check(Response(fine)).ok, fine)
        body = Response(b'{"error": "quota"}')
        self.assertTrue(f.check_response(body, allow_categories=iter(["rate_limited"])).ok)
        self.assertTrue(f.check_response(body, disable_ids=iter(["api-error-field"])).ok)
        self.assertIs(f.check_response(body, expect="quota").expected, True)

    def test_a_product_code_is_no_error(self):
        product = {"sku": "A1", "title": "Desk", "code": 403, "price": 20, "stock": 9}
        self.assertTrue(f.check_api(product).ok)
        self.assertTrue(f.check_api({"success": True, "message": "found", "code": 403, "item": {"id": 1}}).ok)
        self.assertEqual(f.check_api({"title": "Forbidden", "code": 403}).verdict, "soft_block")
        self.assertEqual(f.check_api({**product, "message": "no access"}).verdict, "soft_block")

    def test_a_declared_problem(self):
        body = {"type": "about:blank", "title": "Request throttled", "detail": "quota exceeded"}
        r = f.check_api(body, headers={"Content-Type": "application/problem+json; charset=utf-8"})
        self.assertEqual((r.verdict, r.signals[0].id), ("rate_limited", "api-problem-details"))
        self.assertTrue(f.check_api(body).ok)

    def test_empty_202_is_not_ready(self):
        for body in ("", "<html><body></body></html>"):
            self.assertEqual(f.check_page(body, status=202).action, "retry")
            self.assertEqual(f.check_page(body, status=200).action, "drop")


if __name__ == "__main__":
    unittest.main()
