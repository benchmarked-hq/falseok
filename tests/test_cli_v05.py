import io
import json
import os
import random
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from falseok import __version__, check_page
from falseok.cli import main

HERE = Path(__file__).parent
PAGES = HERE / "pages"
OK = str(PAGES / "ok_product.html")
BLOCK = str(PAGES / "block_datadome.html")


class _Tty(io.StringIO):
    """A captured stream that says it is a terminal."""

    def isatty(self):
        return True


def run(*args, stdin=None, err=None):
    """Run the command line in this process: (exit code, stdout, stderr)."""
    out, err = io.StringIO(), err if err is not None else io.StringIO()
    with redirect_stdout(out), redirect_stderr(err), mock.patch("sys.stdin", stdin or io.StringIO()):
        code = main(list(args))
    return code, out.getvalue(), err.getvalue()


def _site_page(seed=1):
    """A made-up home page with enough varied text for the site memory to compare."""
    rng = random.Random(seed)
    words = ("river stone garden lamp window copper bread violet harbor summer ladder pocket silver orchard cable "
             "meadow pillow ticket marble engine candle forest basket mirror canvas rocket").split()
    paras = "".join("<p>%s.</p>" % " ".join(rng.choice(words) for _ in range(30)) for _ in range(12))
    return "<html><head><title>Corner Shop</title></head><body><main><h1>Corner Shop</h1>%s</main></body></html>" % paras


class PageUnchangedTests(unittest.TestCase):
    # Without the new flags `falseok page` prints exactly what check_page says, as before.
    def test_plain_line(self):
        r = check_page(Path(OK).read_bytes())
        code, out, err = run("page", OK)
        self.assertEqual((code, err), (0, ""))
        who = f" [{r.vendor}]" if r.vendor else ""
        self.assertEqual(out, f"{r.verdict}{who}: {r.reason} -> {r.action} ({r.confidence} confidence)\n")

    def test_json(self):
        code, out, _ = run("page", BLOCK, "--json")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["results"][0], {"file": BLOCK, **check_page(Path(BLOCK).read_bytes()).to_dict()})

    def test_version(self):
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit):
            main(["--version"])
        self.assertEqual(out.getvalue().strip(), f"falseok {__version__}")
        self.assertEqual(__version__, "1.0.0")


class UrlsFileTests(unittest.TestCase):
    def test_json_and_tab_forms_agree_with_url(self):
        with tempfile.TemporaryDirectory() as d:
            as_json, as_tab = os.path.join(d, "u.json"), os.path.join(d, "u.txt")
            Path(as_json).write_text(json.dumps({"ok_product.html": ["https://x.ro/item/123", "/login?next=1"]}))
            Path(as_tab).write_text("# file\taddress\n\nok_product.html\thttps://x.ro/item/123\t/login?next=1\n")
            want = run("page", OK, "--url", "https://x.ro/item/123", "--final-url", "/login?next=1")
            self.assertEqual(want[0], 1)
            self.assertEqual(run("page", OK, "--urls", as_json), want)
            self.assertEqual(run("page", OK, "--urls", as_tab), want)

    def test_unlisted_file_keeps_url(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "u.json")
            Path(path).write_text(json.dumps({"other.html": "https://x.ro/"}))
            self.assertEqual(run("page", OK, "--urls", path), run("page", OK))

    def test_bad_files(self):
        with tempfile.TemporaryDirectory() as d:
            for text in ('{"a.html": 3}', "{not json", "a.html only-one-column\n"):
                path = os.path.join(d, "u")
                Path(path).write_text(text)
                self.assertEqual(run("page", OK, "--urls", path)[0], 2, text)


class MemoryTests(unittest.TestCase):
    def test_round_trip(self):
        home = _site_page()
        with tempfile.TemporaryDirectory() as d:
            files = {n: os.path.join(d, n) for n in ("deep.html", "home.html")}
            for p in files.values():
                Path(p).write_text(home)
            urls = os.path.join(d, "urls.json")
            Path(urls).write_text(json.dumps({"home.html": "https://shop.example/",
                                              "deep.html": "https://shop.example/item/9981-blue-lamp"}))
            mem = os.path.join(d, "site.json")
            # Without --memory both are ok; with it the deep copy of the home page is a soft_404, whatever the order.
            self.assertEqual(run("page", files["deep.html"], files["home.html"], "--urls", urls)[0], 0)
            code, out, err = run("page", files["deep.html"], files["home.html"], "--urls", urls, "--memory", mem,
                                 "--json")
            self.assertEqual((code, err), (1, ""))
            self.assertEqual([x["verdict"] for x in json.loads(out)["results"]], ["soft_404", "ok"])
            self.assertTrue(os.path.exists(mem))
            # A later run with only the deep page still knows the site from the saved file.
            code, out, _ = run("page", files["deep.html"], "--urls", urls, "--memory", mem, "--json")
            self.assertEqual((code, json.loads(out)["results"][0]["verdict"]), (1, "soft_404"))
            self.assertEqual(run("page", files["deep.html"], "--urls", urls)[0], 0)

    def test_needs_addresses(self):
        with tempfile.TemporaryDirectory() as d:
            code, _, err = run("page", OK, "--memory", os.path.join(d, "m.json"))
            self.assertEqual(code, 2)
            self.assertIn("--memory needs", err)
            self.assertFalse(os.path.exists(os.path.join(d, "m.json")))

    def test_bad_memory_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "m.json")
            Path(path).write_text('{"hosts": {"x.ro": [{"k": "a"}]}}')
            self.assertEqual(run("page", OK, "--url", "https://x.ro/a", "--memory", path)[0], 2)

    def test_same_as_check_page_when_nothing_matches(self):
        with tempfile.TemporaryDirectory() as d:
            mem = os.path.join(d, "m.json")
            self.assertEqual(run("page", OK, BLOCK, "--url", "https://x.ro/item/123", "--memory", mem),
                             run("page", OK, BLOCK, "--url", "https://x.ro/item/123"))


class ApiTests(unittest.TestCase):
    def test_error_field(self):
        code, out, _ = run("api", "-", stdin=io.TextIOWrapper(io.BytesIO(b'{"error": "rate limit exceeded"}')))
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith("rate_limited"), out)

    def test_data_and_json(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "a.json")
            Path(path).write_text(json.dumps({"data": [{"id": 1, "name": "lamp"}]}))
            code, out, _ = run("api", path, "--status", "200", "--json")
            self.assertEqual((code, json.loads(out)["results"][0]["verdict"], json.loads(out)["results"][0]["file"]), (0, "ok", path))

    def test_empty_is_error(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "a.json")
            Path(path).write_text('{"data": []}')
            self.assertEqual(run("api", path)[0], 0)
            code, out, _ = run("api", path, "--empty-is-error")
            self.assertEqual(code, 1)
            self.assertTrue(out.startswith("empty_shell"), out)

    def test_errors(self):
        self.assertEqual(run("api", "/nonexistent/a.json")[0], 2)
        self.assertEqual(run("api", OK, "--status", "42")[0], 2)
        code, out, _ = run("api", "/nonexistent/a.json", "--json")
        self.assertEqual((code, json.loads(out)["errors"][0]["verdict"]), (2, None))


class ReportBadgeTests(unittest.TestCase):
    def test_report_and_badge(self):
        with tempfile.TemporaryDirectory() as d:
            res, html, svg = (os.path.join(d, n) for n in ("r.json", "r.html", "b.svg"))
            Path(res).write_text(run("page", OK, BLOCK, "--json")[1])
            code, out, _ = run("report", res, "-o", html, "--title", "Shop crawl")
            self.assertEqual((code, out), (0, f"{html}: 2 pages, 1 usable (50%)\n"))
            page = Path(html).read_text("utf-8")
            self.assertIn("Shop crawl", page)
            self.assertIn(" on 20", page)  # the time the command ran
            code, out, _ = run("badge", res, "-o", svg)
            self.assertEqual(code, 0)
            self.assertIn("2 pages · 50% usable", Path(svg).read_text("utf-8"))
            self.assertEqual(out.strip(), f"[![checked with falseok: 2 pages · 50% usable]({svg})]"
                                          "(https://github.com/benchmarked-hq/falseok)")

    def test_stdin_and_plain_badge(self):
        with tempfile.TemporaryDirectory() as d:
            html, svg = os.path.join(d, "r.html"), os.path.join(d, "b.svg")
            one = run("page", OK, "--json")[1]
            self.assertEqual(run("report", "-", "-o", html, stdin=io.StringIO(one))[1], f"{html}: 1 page, 1 usable (100%)\n")
            self.assertEqual(run("badge", "-o", svg)[0], 0)
            self.assertIn(">checked<", Path(svg).read_text("utf-8"))

    def test_bad_results(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "r.json")
            Path(path).write_text('"just text"')
            self.assertEqual(run("report", path, "-o", os.path.join(d, "r.html"))[0], 2)
            self.assertEqual(run("report", "/nonexistent/r.json")[0], 2)
            self.assertEqual(run("badge", "-", stdin=io.StringIO("{oops"))[0], 2)


class SuggestionLineTests(unittest.TestCase):
    # The hint goes to a terminal's stderr after 100+ files, never to stdout or --json, and FALSEOK_QUIET hides it.
    def setUp(self):
        self.files = [OK] * 100

    def hint(self, *extra, files=None, tty=True, env=None):
        err = _Tty() if tty else io.StringIO()
        with mock.patch.dict(os.environ, env or {}, clear=False):
            if env is None:
                os.environ.pop("FALSEOK_QUIET", None)
            code, out, _ = run("page", *(files or self.files), *extra, err=err)
        self.assertEqual(code, 0)
        self.assertNotIn("falseok report", out)
        return err.getvalue()

    def test_shown_on_terminal(self):
        self.assertIn("100 pages checked", self.hint())

    def test_not_for_small_runs(self):
        self.assertEqual(self.hint(files=self.files[:99]), "")

    def test_not_when_piped(self):
        self.assertEqual(self.hint(tty=False), "")

    def test_not_with_json(self):
        self.assertEqual(self.hint("--json"), "")

    def test_quiet(self):
        self.assertEqual(self.hint(env={"FALSEOK_QUIET": "1"}), "")


if __name__ == "__main__":
    unittest.main()
