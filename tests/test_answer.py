"""check_answer: the shared cases (js/test/answer.test.js runs the same ones), the place table, --asked/--place, --keep."""
import json
import tempfile
import time
import unittest
from pathlib import Path

import falseok
from falseok.answer import _places, fold, wrong_rows
from falseok.watch import KEEP_EACH, Watch
from test_v1 import cli

ROOT = Path(__file__).resolve().parents[1]
CASES = json.loads((ROOT / "js/test/fixtures/answer.json").read_text(encoding="utf-8"))


class Answer(unittest.TestCase):
    def test_shared_cases(self):
        for c in CASES:
            for body in (c["body"], c["body"].encode()):
                with self.subTest(c["name"], type=type(body).__name__):
                    r = falseok.check_answer(body, **c["options"])
                    self.assertEqual((r.verdict, r.reason, r.confidence, r.action, [s.id for s in r.signals], r.ok),
                                     (c["verdict"], c["reason"], c["confidence"], c["action"], c["signals"], c["verdict"] == "ok"))

    def test_ordinary_addresses(self):
        for country, written in json.loads((ROOT / "js/test/fixtures/addresses.json").read_text(encoding="utf-8")).items():
            for address in written:
                self.assertIsNone(wrong_rows([{"location": address}] * 12, [], country), address)

    def test_bad_values(self):
        for bad in (dict(rows=-1), dict(rows=True), dict(limit=2.5), dict(total=1.5), dict(asked=""), dict(asked=[1]), dict(place=" "), dict(place=["Berlin"])):
            with self.subTest(bad), self.assertRaises(ValueError):
                falseok.check_answer("<p>x</p>", **bad)

    def test_places(self):
        self.assertEqual((ROOT / "src/falseok/places.json").read_bytes(), (ROOT / "js/lib/places.json").read_bytes())
        names, cities, letters, *_ = _places()
        self.assertEqual((names["deutschland"], names["georgia"], cities["wien"][0]), ({"DE"}, {"GE", "US"}, "AT"))
        self.assertTrue(letters["TX"] == {"US"} and {"US", "IT"} <= letters["MI"] and "DE" not in letters["MI"])
        self.assertTrue("日本" in names and "한국" in names)  # their own names, however short
        self.assertTrue(all(fold(n) == n for n in (*names, *cities, *_places()[4])))

    def test_long_runs_stay_fast(self):
        body = json.dumps({"items": [], "note": "\\" * 200_000})
        start = time.perf_counter()
        falseok.check_answer(body, rows=0)
        falseok.check_answer("<p>" + body, rows=[{"location": "x" * 200_000}], place="Germany")
        self.assertLess(time.perf_counter() - start, 5)  # it took minutes when a scan started over at every character

    def test_many_lists_stay_fast(self):
        body = json.dumps({f"k{i}": [] for i in range(6000)})
        start = time.perf_counter()
        falseok.check_answer(body, rows=0)
        self.assertLess(time.perf_counter() - start, 2)  # it took 8 seconds when every list read its whole parent again

    def test_many_words_stay_fast(self):
        text = "<p>Café, 12 €.</p> " * 6000
        asked = [f"zxqv{i}" for i in range(19)]
        start = time.perf_counter()
        r = falseok.check_answer(text, rows=[{"title": text}] * 12, asked=asked)
        self.assertEqual(r.verdict, "wrong_rows")
        self.assertLess(time.perf_counter() - start, 3)  # it took 6 seconds when the rows were read again for every word

    def test_data_command(self):
        rows = [{"title": f"Engineer {i}", "location": "Austin, TX"} for i in range(12)]
        with tempfile.TemporaryDirectory() as d:
            file = Path(d, "rows.json")
            file.write_text(json.dumps(rows))
            for args, code, said in ((["--place", "Texas", "--asked", "engineer"], 0, "ok: 12 rows"),
                                     (["--place", "Deutschland"], 1, "rows_not_asked: 12 of 12 rows are in another country"),
                                     (["--asked", "nurse"], 1, 'rows_not_asked: none of 12 rows holds a word of "nurse"')):
                with self.subTest(args):
                    got = cli("data", file, *args)
                    self.assertEqual(got[0], code)
                    self.assertIn(said, got[1])

    def test_keep(self):
        block = b"<html><title>Just a moment...</title><script src='/cdn-cgi/challenge-platform/x'></script></html>"
        with tempfile.TemporaryDirectory() as d:
            watch = Watch(folder=str(Path(d, "new")))
            for i in range(KEEP_EACH + 2):
                watch.add({"status": 200, "headers": [["Content-Type", "text/html"], ["Set-Cookie", "id=secret"]], "method": "GET",
                           "url": f"https://a.example/{i}", "final_url": None, "client": "requests", "sent": None}, block, 0)
            kept = [json.loads(x) for x in Path(d, "new/kept.jsonl").read_text().splitlines()]
            self.assertEqual(len(kept), KEEP_EACH)
            self.assertEqual(Path(d, "new", kept[0]["file"]).read_bytes(), block)
            self.assertEqual((kept[0]["url"], kept[0]["verdict"], kept[0]["status"]), ("https://a.example/0", "challenge", 200))
            self.assertNotIn("secret", str(kept))
            again = Watch(folder=str(Path(d, "new")))  # a second run in the same second writes over nothing
            again.add({"status": 200, "headers": [], "method": "GET", "url": "https://a.example/again", "final_url": None,
                       "client": "requests", "sent": None}, block + b"<!-- 2 -->", 0)
            self.assertEqual(Path(d, "new", kept[0]["file"]).read_bytes(), block)
            self.assertEqual(len(list(Path(d, "new").glob("*.html"))), KEEP_EACH + 1)


if __name__ == "__main__":
    unittest.main()
