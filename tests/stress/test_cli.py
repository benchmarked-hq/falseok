"""E. Command line: bad arguments, odd files, stdin, --json shapes, broken pipe, python -m."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from ._util import PAGES, SRC

ENV = dict(os.environ, PYTHONPATH=str(SRC), PYTHONIOENCODING="utf-8")
OK = str(PAGES / "ok_product.html")
BLOCK = str(PAGES / "block_datadome.html")


def cli(*args, stdin=None, **kw):
    """Run python -m falseok with args; return the CompletedProcess."""
    return subprocess.run([sys.executable, "-m", "falseok", *args], input=stdin, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=ENV, timeout=60, **kw)


class Cli(unittest.TestCase):
    """Exit codes: 0 ok, 1 problem, 2 bad input; never a traceback."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()

    @classmethod
    def tearDownClass(cls):
        for root, dirs, _ in os.walk(cls.dir):
            for d in dirs:
                os.chmod(os.path.join(root, d), 0o755)
        shutil.rmtree(cls.dir, ignore_errors=True)

    def f(self, name, content):
        p = os.path.join(self.dir, name)
        with open(p, "wb") as fh:
            fh.write(content if isinstance(content, bytes) else content.encode())
        return p

    def code(self, p, want):
        self.assertEqual(p.returncode, want, p.stderr[-400:])
        self.assertNotIn("Traceback", p.stderr)

    def test_no_args(self):
        self.code(cli(), 2)

    def test_unknown_subcommand(self):
        self.code(cli("pages", OK), 2)

    def test_page_no_files(self):
        self.code(cli("page"), 2)

    def test_version(self):
        self.code(cli("--version"), 0)

    def test_help(self):
        self.code(cli("--help"), 0)

    def test_nonexistent_page(self):
        self.code(cli("page", "/nonexistent/x.html"), 2)

    def test_nonexistent_data(self):
        self.code(cli("data", "/nonexistent/x.json"), 2)

    def test_nonexistent_vs(self):
        self.code(cli("data", str(PAGES.parent / "data" / "jobs_yesterday.json"), "--vs", "/nonexistent.json"), 2)

    def test_directory_page(self):
        self.code(cli("page", self.dir), 2)

    def test_directory_data(self):
        self.code(cli("data", self.dir), 2)

    def test_empty_stdin(self):
        p = cli("page", "-", stdin="")
        self.code(p, 1)
        self.assertIn("empty_shell", p.stdout)

    def test_stdin_block(self):
        self.code(cli("page", "-", stdin="<title>Just a moment...</title>"), 1)

    def test_stdin_twice(self):
        """'falseok page - -' reads stdin once; the second '-' is silently judged as an empty page."""
        p = cli("page", "-", "-", "--json", stdin="<title>Just a moment...</title>")
        out = json.loads(p.stdout)["results"]
        self.assertEqual(out[0]["verdict"], out[1]["verdict"])

    def test_json_one_file_is_object(self):
        self.assertIsInstance(json.loads(cli("page", OK, "--json").stdout)["results"][0], dict)

    def test_json_many_files_is_list(self):
        self.assertIsInstance(json.loads(cli("page", OK, BLOCK, "--json").stdout)["results"], list)

    def test_json_same_file_twice(self):
        self.assertEqual(len(json.loads(cli("page", OK, OK, "--json").stdout)["results"]), 2)

    def test_one_missing_file_loses_all(self):
        """One missing file among many aborts with exit 2 and prints no verdict for the readable ones (--json)."""
        p = cli("page", OK, BLOCK, "/nonexistent.html", "--json")
        self.assertTrue(p.stdout.strip(), "no output at all")

    def test_unicode_filename(self):
        self.code(cli("page", self.f("pagină ü 日本.html", "<title>Robot Check</title>")), 1)

    def test_space_filename(self):
        self.code(cli("page", self.f("my page.html", "<title>Robot Check</title>")), 1)

    def test_dash_filename(self):
        self.code(cli("page", "--", self.f("-x.html", "<title>Robot Check</title>")), 1)

    def test_unreadable_file(self):
        p = self.f("secret.html", "<p>x</p>")
        os.chmod(p, 0)
        try:
            if os.access(p, os.R_OK):
                self.skipTest("running as root")  # pragma: no cover
            self.code(cli("page", p), 2)
            self.code(cli("data", p), 2)
        finally:
            os.chmod(p, 0o644)

    def test_binary_page(self):
        """A binary file (an image saved as .html) gets verdict ok, exit 0: replacement chars count as real text."""
        self.code(cli("page", self.f("bin.html", bytes(range(256)) * 100)), 1)

    def test_binary_data(self):
        self.code(cli("data", self.f("bin.json", bytes(range(256)) * 100)), 2)

    def test_status_abc(self):
        self.code(cli("page", OK, "--status", "abc"), 2)

    def test_status_429(self):
        self.code(cli("page", OK, "--status", "429"), 1)

    def test_status_negative(self):
        # Same rule as --status 99999: a status outside 100-599 is bad input.
        self.code(cli("page", OK, "--status", "-5"), 2)

    def test_status_huge(self):
        """--status 99999 is accepted silently and reported as an HTTP error instead of rejected as bad input."""
        self.code(cli("page", OK, "--status", "99999"), 2)

    def test_max_drop_negative(self):
        """--max-drop -1 is accepted; a dataset that grew is then reported as 'rows_dropped'."""
        a = self.f("a.json", json.dumps([{"a": i} for i in range(15)]))
        b = self.f("b.json", json.dumps([{"a": i} for i in range(10)]))
        self.code(cli("data", a, "--vs", b, "--max-drop", "-1"), 2)

    def test_max_drop_5(self):
        a = self.f("a5.json", json.dumps([{"a": i} for i in range(5)]))
        b = self.f("b5.json", json.dumps([{"a": i} for i in range(10)]))
        self.code(cli("data", a, "--vs", b, "--max-drop", "5"), 2)  # a share above 1 is bad input

    def test_max_drop_nan(self):
        """--max-drop nan must not silently disable the row check: it is refused."""
        a = self.f("an.json", json.dumps([{"a": i} for i in range(1)]))
        b = self.f("bn.json", json.dumps([{"a": i} for i in range(10)]))
        self.code(cli("data", a, "--vs", b, "--max-drop", "nan"), 2)

    def test_data_json_scalar(self):
        """'falseok data' on a JSON file holding a number prints a traceback (TypeError) and exits 1, not 2."""
        self.code(cli("data", self.f("n.json", "42")), 2)

    def test_data_ragged_csv(self):
        """'falseok data' on a ragged CSV prints a traceback (TypeError in compare) instead of a verdict."""
        p = cli("data", self.f("r.csv", "a,b\n1,2\n3,4,5\n"))
        self.assertNotIn("Traceback", p.stderr)
        self.assertIn(p.returncode, (0, 1))

    def test_data_jsonl_null_line(self):
        """'falseok data' on JSONL with a 'null' line prints a traceback (AttributeError) and exits 1."""
        self.code(cli("data", self.f("n.jsonl", '{"a":1}\nnull\n')), 0)  # the null line is skipped

    def test_data_csv_huge_field(self):
        """A CSV field over 128 KB gives a _csv.Error traceback instead of exit 2."""
        self.code(cli("data", self.f("big.csv", "a\n" + "x" * 200_000 + "\n")), 0)  # big cells are read

    def test_data_latin1_csv(self):
        self.code(cli("data", self.f("l.csv", "a\nJosé\n".encode("latin-1"))), 0)  # Excel-on-Windows CSV is read

    def test_data_gzip(self):
        import gzip
        self.code(cli("data", self.f("g.json.gz", gzip.compress(b"[]"))), 1)  # unpacked: an empty dataset

    def test_data_empty_file(self):
        self.code(cli("data", self.f("e.json", "")), 1)

    def test_signatures_bad_regex(self):
        """--signatures with an invalid regex prints a re.error traceback instead of exit 2."""
        s = self.f("sig.json", json.dumps([{"id": "x", "category": "captcha", "pattern": "(", "regex": True}]))
        self.code(cli("page", OK, "--signatures", s), 2)

    def test_signatures_missing_pattern(self):
        """--signatures with an entry lacking 'pattern' prints a KeyError traceback instead of exit 2."""
        s = self.f("sig2.json", json.dumps([{"id": "x", "category": "captcha"}]))
        self.code(cli("page", OK, "--signatures", s), 2)

    def test_signatures_unknown_category(self):
        """--signatures with an unknown category crashes with StopIteration when it fires."""
        s = self.f("sig3.json", json.dumps([{"id": "x", "category": "weird", "pattern": "Kettle", "in": "title"}]))
        p = cli("page", self.f("k.html", "<title>Kettle</title>"), "--signatures", s)
        self.assertNotIn("Traceback", p.stderr)

    def test_signatures_not_json(self):
        self.code(cli("page", OK, "--signatures", self.f("sig4.json", "nope")), 2)

    @unittest.skipIf(os.name == "nt", "needs bash and head")
    def test_broken_pipe(self):
        """Output piped to 'head -1' ends with 'Broken pipe' noise on stderr / exit 2 instead of a quiet stop."""
        files = [p.name for p in sorted(PAGES.glob("*.html"))] * 150
        p = subprocess.run(f"{sys.executable} -m falseok page {' '.join(files)} | head -1; exit ${{PIPESTATUS[0]}}",
                           shell=True, executable="/bin/bash", capture_output=True, text=True, env=ENV, timeout=120,
                           cwd=str(PAGES))
        self.assertEqual(p.stdout.count("\n"), 1)
        self.assertEqual(p.stderr.strip(), "", p.stderr[-300:])

    def test_python_m(self):
        self.code(cli("page", OK), 0)

    def test_python_m_data_ok(self):
        d = str(PAGES.parent / "data" / "jobs_good.csv")
        self.code(cli("data", d, "--vs", str(PAGES.parent / "data" / "jobs_yesterday.json")), 0)
