import json
import subprocess
import sys
import unittest
from pathlib import Path

from falseok import check_page, compare, load_rows

HERE = Path(__file__).parent
PAGES = HERE / "pages"
DATA = HERE / "data"


def verdict(name, **kw):
    return check_page((PAGES / name).read_text(encoding="utf-8"), **kw)


class PageTests(unittest.TestCase):
    # Rebuilt from block pages our scrapers really received with HTTP 200 (identifiers removed).
    expected = {
        "block_datadome.html": ("challenge", "DataDome"),
        "block_cloudflare_moment.html": ("challenge", "Cloudflare"),
        "block_security_check.html": ("challenge", None),
        "block_akamai_refresh.html": ("challenge", "Akamai"),
        "block_pardon.html": ("challenge", None),
        "block_captcha_form.html": ("captcha", None),
        "block_continue_shopping.html": ("soft_block", None),
        "block_access_denied.html": ("soft_block", None),
        "block_search_trouble.html": ("soft_block", None),
        "block_image_grid.html": ("captcha", None),
        "block_geo.html": ("soft_block", None),
        "block_search_trouble_ro.html": ("soft_block", None),
        "soft404_german.html": ("soft_404", None),
        "shell_redirect.html": ("empty_shell", None),
        "shell_js_app.html": ("empty_shell", None),
        "shell_empty.html": ("empty_shell", None),
    }

    def test_block_pages(self):
        for name, (want, vendor) in self.expected.items():
            with self.subTest(name):
                r = verdict(name)
                self.assertEqual(r.verdict, want, r.reason)
                self.assertEqual(r.vendor, vendor)

    def test_real_pages_stay_ok(self):
        # Each carries something that once caused a false alarm on a real page:
        # bot-vendor settings, a captcha script, the Cloudflare jsd script, "/sorry/index" in JS,
        # a cookie banner, a "Sign in" link, "not found" and "robot" in the footer.
        for name in ("ok_product.html", "ok_short_contact.html"):
            with self.subTest(name):
                r = verdict(name)
                self.assertTrue(r.ok, f"{r.verdict}: {r.reason}")

    def test_status(self):
        self.assertEqual(verdict("ok_product.html", status=429).verdict, "rate_limited")
        self.assertEqual(verdict("ok_product.html", status=500).verdict, "http_error")
        self.assertTrue(verdict("ok_product.html", status=200).ok)

    def test_login_wall(self):
        html = "<title>Welcome</title><form><input type=email><input type=password></form><p>Members only.</p>"
        self.assertEqual(check_page(html).verdict, "login_wall")

    def test_broken_html_does_not_crash(self):
        self.assertEqual(check_page("<html><body><div <<< >>> &&&").verdict, "empty_shell")


class DataTests(unittest.TestCase):
    def setUp(self):
        self.old = load_rows(str(DATA / "jobs_yesterday.json"))
        self.new = load_rows(str(DATA / "jobs_today.jsonl"))

    def test_loaders(self):
        self.assertEqual(len(self.old), 200)
        self.assertEqual(len(self.new), 131)
        self.assertEqual(len(load_rows(str(DATA / "jobs_good.csv"))), 195)

    def test_broken_day(self):
        r = compare(self.new, self.old)
        kinds = {i.kind for i in r.issues}
        self.assertFalse(r.ok)
        self.assertEqual(kinds, {"rows_dropped", "field_emptied", "duplicates", "block_text"})
        emptied = [i for i in r.issues if i.kind == "field_emptied"]
        self.assertEqual([i.field for i in emptied], ["salary"])

    def test_good_day(self):
        # CSV gives strings, JSON gives numbers and booleans: still the same kind of data.
        good = load_rows(str(DATA / "jobs_good.csv"))
        r = compare(good, self.old)
        self.assertTrue(r.ok, r.issues)

    def test_field_gone_and_constant(self):
        old = [{"a": i, "price": i * 2} for i in range(20)]
        new = [{"a": 0} for _ in range(20)]
        kinds = {(i.kind, i.field) for i in compare(new, old).issues}
        self.assertIn(("field_missing", "price"), kinds)
        self.assertIn(("field_constant", "a"), kinds)

    def test_empty_dataset(self):
        self.assertEqual(compare([], self.old).issues[0].kind, "rows_dropped")


class DocsTests(unittest.TestCase):
    def test_signature_docs_up_to_date(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("mk", HERE.parent / "scripts" / "make_signature_docs.py")
        mk = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mk)
        on_disk = (HERE.parent / "docs" / "signatures.md").read_text("utf-8")
        self.assertEqual(on_disk, mk.render(), "run: python scripts/make_signature_docs.py")

    def test_every_rule_documented_fields(self):
        from falseok import load_signatures

        for s in load_signatures():
            with self.subTest(s["id"]):
                self.assertTrue(s["id"] and s["category"] and s["pattern"])


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "falseok", *args], capture_output=True, text=True, encoding="utf-8")

    def test_page_exit_codes(self):
        self.assertEqual(self.run_cli("page", str(PAGES / "ok_product.html")).returncode, 0)
        bad = self.run_cli("page", str(PAGES / "block_datadome.html"), "--json")
        self.assertEqual(bad.returncode, 1)
        self.assertEqual(json.loads(bad.stdout)["verdict"], "challenge")

    def test_data_exit_codes(self):
        out = self.run_cli("data", str(DATA / "jobs_today.jsonl"), "--vs", str(DATA / "jobs_yesterday.json"))
        self.assertEqual(out.returncode, 1)
        self.assertIn("salary", out.stdout)
        self.assertEqual(self.run_cli("data", "missing.json").returncode, 2)


if __name__ == "__main__":
    unittest.main()
