"""0.6: the run brake (RunStats) and `falseok page --fail-rate`."""
import contextlib
import io
import os
import tempfile
import unittest

from falseok import RunStats, check_page
from falseok.cli import BRAKE, main
from falseok.run import MAX_HOSTS

BAD = check_page("<html><title>Access denied</title><body>Access denied</body></html>")
GOOD = check_page("<html><title>Shop</title><body><p>" + "A real product page with words. " * 40 + "</p></body></html>")


class RunStatsTests(unittest.TestCase):
    def test_window_and_totals(self):
        s = RunStats(window=4, min_pages=2)
        for r in (BAD, BAD, GOOD, GOOD, GOOD, GOOD):
            s.add(r, "https://www.a.example/x")
        self.assertEqual((s.pages, s.not_ok), (6, 2))
        self.assertAlmostEqual(s.rate(), 2 / 6)
        self.assertEqual(s.rate("a.example"), 0.0)  # the two failures left the window
        self.assertEqual(s.tripped(0.1), [])
        self.assertEqual(s.to_dict(), {"window": 4, "min_pages": 2, "pages": 6, "not_ok": 2,
                                       "hosts": {"a.example": {"pages": 4, "not_ok": 0}}})

    def test_tripped_order_and_min_pages(self):
        s = RunStats(window=10, min_pages=3)
        for i in range(5):
            s.add(BAD, "https://b.example/p")
            s.add(GOOD if i else BAD, "https://a.example/p")
        s.add(BAD, "https://c.example/p")
        self.assertEqual(s.tripped(0.5), [("b.example", 1.0, 5)])
        self.assertEqual(s.tripped(0.1), [("b.example", 1.0, 5), ("a.example", 0.2, 5)])
        self.assertEqual(s.hosts(), ["b.example", "a.example", "c.example"])

    def test_host_from_result_and_dicts(self):
        s = RunStats()
        s.add({"verdict": "ok", "url": "https://d.example/1"})
        s.add({"ok": False, "final_url": "https://e.example/2"})
        s.add(BAD)  # no address: counted in the totals only
        self.assertEqual(s.hosts(), ["d.example", "e.example"])
        self.assertEqual((s.pages, s.not_ok), (3, 2))

    def test_bounded_hosts_and_validation(self):
        s = RunStats(window=1, min_pages=1)
        for i in range(MAX_HOSTS + 5):
            s.add(GOOD, f"https://h{i}.example/")
        self.assertEqual(len(s.hosts()), MAX_HOSTS)
        self.assertEqual(s.hosts()[0], "h5.example")
        for bad in ({"window": 0}, {"min_pages": 0}, {"window": 1.5}, {"window": True}):
            with self.assertRaises(ValueError):
                RunStats(**bad)

    def test_limits_one_rule(self):
        """window / min_pages: whole numbers from 1 to 1,000,000 (50.0 = 50); tripped(): a number or TypeError."""
        for bad in ({"window": 1_000_001}, {"window": 2 ** 53}, {"min_pages": "20"}, {"window": None},
                    {"window": float("nan")}, {"window": float("inf")}):
            with self.assertRaisesRegex(ValueError, "from 1 to 1,000,000"):
                RunStats(**bad)
        s = RunStats(window=50.0, min_pages=1_000_000)
        self.assertEqual((s.window, type(s.window)), (50, int))
        s = RunStats(window=10, min_pages=1)
        s.add(BAD, "https://a.example/")
        for bad in (None, "0.3", True, float("nan"), [0.3]):
            with self.assertRaisesRegex(TypeError, "max_fail_rate must be a number"):
                s.tripped(bad)
        self.assertEqual(s.tripped(0), [("a.example", 1.0, 1)])
        self.assertEqual(s.tripped(float("inf")), [])

    def test_odd_hosts(self):
        """Bytes addresses are read as UTF-8 text; a host named __proto__ is a host like any other."""
        s = RunStats(min_pages=1)
        s.add(BAD, b"https://a.example/x")
        s.add(GOOD, "http://__proto__/a")
        self.assertEqual(s.hosts(), ["a.example", "__proto__"])
        self.assertEqual(s.to_dict()["hosts"]["__proto__"], {"pages": 1, "not_ok": 0})


class CliTests(unittest.TestCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(list(argv))
        return code, err.getvalue()

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        d = self.dir.name
        self.files, lines = [], []
        for i in range(25):
            path = os.path.join(d, f"p{i}.html")
            with open(path, "w") as f:
                f.write("<html><title>Access denied</title><body>Access denied</body></html>" if i % 2 else
                        "<html><title>Shop</title><body><p>" + "A real product page with words. " * 40 + "</p></body></html>")
            self.files.append(path)
            lines.append(f"p{i}.html\thttps://{'a' if i < 12 else 'b'}.example/item/{i}")
        self.urls = os.path.join(d, "urls.txt")
        with open(self.urls, "w") as f:
            f.write("\n".join(lines))

    def tearDown(self):
        self.dir.cleanup()

    def test_new_exit_code(self):
        self.assertEqual(BRAKE, 3)
        self.assertEqual(self.run_cli("page", *self.files)[0], 1)  # without the flag: as before
        code, err = self.run_cli("page", *self.files, "--fail-rate", "0.3")
        self.assertEqual(code, BRAKE)
        self.assertIn("for all pages: 12 of 25 not ok", err)
        self.assertEqual(self.run_cli("page", *self.files, "--fail-rate", "0.5")[0], 1)
        self.assertEqual(self.run_cli("page", *self.files, "--fail-rate", "0.3", "--fail-rate-min", "30")[0], 1)

    def test_per_host(self):
        code, err = self.run_cli("page", *self.files, "--urls", self.urls, "--fail-rate", "0.3", "--fail-rate-min", "10")
        self.assertEqual(code, BRAKE)
        self.assertEqual(sorted(err.splitlines()), [
            "falseok: fail rate over 0.3 for a.example: 6 of the last 12 pages not ok",
            "falseok: fail rate over 0.3 for b.example: 6 of the last 13 pages not ok"])

    def test_bad_values(self):
        for argv in (("--fail-rate", "2"), ("--fail-rate", "-0.1"), ("--fail-rate-min", "5"),
                     ("--fail-rate", "0.3", "--fail-rate-min", "0")):
            self.assertEqual(self.run_cli("page", self.files[0], *argv)[0], 2, argv)


if __name__ == "__main__":
    unittest.main()
