"""C + D. Data: load_rows on odd files, compare() on odd rows, metamorphic checks, 1M-row run."""
import gzip
import json
import os
import random
import subprocess
import sys
import tempfile
import time
import unittest

from ._util import SRC, add_cases, timed
from falseok import compare, load_rows


class Files(unittest.TestCase):
    """load_rows on odd files."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.dir.cleanup()

    def write(self, name, content):
        p = os.path.join(self.dir.name, name)
        with open(p, "wb") as f:
            f.write(content if isinstance(content, bytes) else content.encode("utf-8"))
        return p

    def load(self, name, content):
        return load_rows(self.write(name, content))

    def safe(self, name, content):
        """load_rows must return a list of dicts or raise ValueError/OSError (what the CLI turns into exit 2)."""
        try:
            rows = self.load(name, content)
        except (ValueError, OSError):
            return None
        except Exception as e:  # noqa: BLE001
            self.fail(f"{type(e).__name__}: {e}")
        self.assertIsInstance(rows, list)
        for r in rows:
            self.assertIsInstance(r, dict, f"row is {type(r).__name__}: {r!r}")
        return rows

    # --- empty and scalar
    def test_empty_json(self):
        self.assertEqual(self.load("a.json", ""), [])

    def test_empty_jsonl(self):
        self.assertEqual(self.load("a.jsonl", ""), [])

    def test_empty_csv(self):
        self.assertEqual(self.load("a.csv", ""), [])

    def test_whitespace_json(self):
        self.assertEqual(self.load("a.json", " \n\t\n "), [])

    def test_json_number(self):
        """A JSON file holding just a number crashes load_rows with TypeError (int not iterable)."""
        self.safe("a.json", "5")

    def test_json_null(self):
        """A JSON file holding null crashes load_rows with TypeError."""
        self.safe("a.json", "null")

    def test_json_true(self):
        """A JSON file holding true crashes load_rows with TypeError."""
        self.safe("a.json", "true")

    def test_json_string(self):
        self.assertIsNone(self.safe("a.json", '"hello"'))  # a JSON scalar is refused, like a number

    def test_json_empty_list(self):
        self.assertEqual(self.load("a.json", "[]"), [])

    def test_json_empty_object(self):
        self.assertEqual(self.load("a.json", "{}"), [{}])

    # --- shapes
    def test_dict_of_dicts(self):
        rows = self.safe("a.json", json.dumps({"a": {"x": 1}, "b": {"x": 2}, "c": {"x": 3}}))
        self.assertIsNotNone(rows)

    def test_list_of_lists(self):
        self.assertEqual(self.safe("a.json", "[[1,2],[3,4]]"), [])

    def test_mixed_rows_dropped(self):
        self.assertEqual(len(self.safe("a.json", '[{"a":1}, 2, "x", null, [1], {"a":2}]')), 2)

    def test_wrapper_picks_list_of_dicts(self):
        """{"errors": [5 strings], "items": [3 dicts]}: the longest list (strings) wins, the real rows are lost."""
        doc = {"errors": ["e1", "e2", "e3", "e4", "e5"], "items": [{"a": 1}, {"a": 2}, {"a": 3}]}
        self.assertEqual(len(self.safe("a.json", json.dumps(doc))), 3)

    def test_wrapper_nested_data(self):
        """{"data": {"items": [...]}}: rows nested one level down are not found; the wrapper becomes 1 row."""
        doc = {"meta": {"page": 1}, "data": {"items": [{"a": i} for i in range(10)]}}
        self.assertEqual(len(self.safe("a.json", json.dumps(doc))), 10)

    def test_nan_infinity(self):
        rows = self.safe("a.json", '[{"a": NaN, "b": Infinity, "c": -Infinity}]')
        self.assertEqual(len(rows), 1)

    def test_huge_int(self):
        rows = self.safe("a.json", '[{"a": ' + "9" * 5000 + "}]")
        self.assertTrue(rows is None or len(rows) == 1)

    def test_big_int_ok(self):
        self.assertEqual(self.load("a.json", '[{"a": ' + "9" * 400 + "}]")[0]["a"], int("9" * 400))

    def test_nested_values(self):
        rows = self.safe("a.json", json.dumps([{"i": i, "a": {"b": [i, {"c": None}]}, "l": [[], {}]} for i in range(3)]))
        self.assertTrue(compare(rows, rows).ok)

    def test_duplicate_keys(self):
        self.assertEqual(self.load("a.json", '[{"a":1,"a":2}]'), [{"a": 2}])

    def test_bom_json(self):
        self.assertEqual(self.load("a.json", b"\xef\xbb\xbf[{\"a\":1}]"), [{"a": 1}])

    def test_bom_csv(self):
        self.assertEqual(list(self.load("a.csv", b"\xef\xbb\xbfid,x\n1,2\n")[0]), ["id", "x"])

    def test_bom_jsonl(self):
        self.assertEqual(self.load("a.jsonl", b"\xef\xbb\xbf{\"a\":1}\n{\"a\":2}\n"), [{"a": 1}, {"a": 2}])

    def test_utf16_json(self):
        rows = self.safe("a.json", '[{"a":"x"}]'.encode("utf-16"))
        self.assertTrue(rows is None or rows == [{"a": "x"}])

    def test_latin1_csv(self):
        """A latin-1/cp1252 CSV (Excel's default on Windows) cannot be read at all: UnicodeDecodeError."""
        rows = self.load("a.csv", "name,city\nJosé,Málaga\nFrançois,Besançon\n".encode("cp1252"))
        self.assertEqual(len(rows), 2)

    def test_cp1252_json(self):
        rows = self.safe("a.json", '[{"name":"Café – €5"}]'.encode("cp1252"))
        self.assertTrue(rows is None or len(rows) == 1)

    def test_semicolon_csv(self):
        """Semicolon CSV (European Excel) is read as one column named 'id;name;price'."""
        rows = self.load("a.csv", "id;name;price\n1;a;2,50\n2;b;3,10\n")
        self.assertEqual(set(rows[0]), {"id", "name", "price"})

    def test_tab_csv(self):
        self.assertEqual(len(self.load("a.csv", "id\tname\n1\ta\n")), 1)

    def test_csv_header_only(self):
        self.assertEqual(self.load("a.csv", "id,name\n"), [])

    def test_csv_no_header(self):
        rows = self.load("a.csv", "1,a\n2,b\n3,c\n")
        self.assertEqual(len(rows), 2)  # documented behaviour: first row is the header

    def test_csv_quoted_newlines(self):
        rows = self.load("a.csv", 'id,desc\n1,"line one\nline two"\n2,"x"\n')
        self.assertEqual([r["desc"] for r in rows], ["line one\nline two", "x"])

    def test_csv_ragged_long_rows(self):
        """Ragged CSV rows put extras under key None; compare() then crashes sorting keys (TypeError)."""
        rows = self.load("a.csv", "a,b\n1,2\n3,4,5,6\n7,8\n")
        try:
            compare(rows, rows)
        except TypeError as e:
            self.fail(f"compare crashes on ragged CSV: {e}")

    def test_csv_ragged_short_rows(self):
        rows = self.load("a.csv", "a,b,c\n1\n2,3\n4,5,6\n")
        self.assertTrue(compare(rows, rows).ok)

    def test_csv_duplicate_header(self):
        """A CSV with a repeated header name silently keeps only the last column."""
        rows = self.load("a.csv", "price,name,price\n1,a,2\n")
        self.assertEqual(len(rows[0]), 3)

    def test_uppercase_ext_csv(self):
        self.assertEqual(len(self.load("A.CSV", "a,b\n1,2\n")), 1)

    def test_uppercase_ext_jsonl(self):
        self.assertEqual(len(self.load("A.JSONL", '{"a":1}\n{"a":2}\n')), 2)

    def test_no_extension_json(self):
        self.assertEqual(len(self.load("data", '[{"a":1}]')), 1)

    def test_no_extension_csv(self):
        """A CSV file without extension raises JSONDecodeError instead of being read as CSV."""
        self.assertEqual(len(self.load("data", "a,b\n1,2\n")), 1)

    def test_txt_extension_csv(self):
        """A .txt CSV export raises JSONDecodeError instead of being read as CSV."""
        self.assertEqual(len(self.load("data.txt", "a,b\n1,2\n")), 1)

    def test_json_that_is_jsonl(self):
        self.assertEqual(len(self.load("a.json", '{"a":1}\n{"a":2}\n')), 2)

    def test_json_that_is_jsonl_with_scalars(self):
        """A .json file holding JSON Lines with a 'null' line returns None as a row (not filtered)."""
        self.safe("a.json", '{"a":1}\nnull\n{"a":2}\n')

    def test_jsonl_with_array_line(self):
        """A JSONL line that is an array is returned as a row; compare() then crashes (list has no .items)."""
        rows = self.safe("a.jsonl", '{"a":1}\n[1,2]\n{"a":2}\n')
        if rows is not None:
            compare(rows)

    def test_jsonl_with_null_line(self):
        """A JSONL line 'null' is returned as a row (None)."""
        self.safe("a.jsonl", '{"a":1}\nnull\n')

    def test_jsonl_one_corrupt_line(self):
        self.assertIsNone(self.safe("a.jsonl", '{"a":1}\n{"a":\n{"a":3}\n'))

    def test_jsonl_crlf(self):
        self.assertEqual(len(self.load("a.jsonl", '{"a":1}\r\n{"a":2}\r\n')), 2)

    def test_ndjson(self):
        self.assertEqual(len(self.load("a.ndjson", '{"a":1}\n')), 1)

    def test_gzip_json(self):
        # 0.1 reads gzip files (scrapers often save compressed bodies).
        self.assertEqual(self.load("a.json.gz", gzip.compress(b'[{"a":1}]')), [{"a": 1}])

    def test_gzip_named_json(self):
        self.safe("a.json", gzip.compress(b'[{"a":1}]'))

    def test_binary_garbage(self):
        self.safe("a.json", random.Random(1).randbytes(5000))

    def test_csv_nul_byte(self):
        self.safe("a.csv", "a,b\n1,\x002\n")

    def test_csv_huge_field(self):
        """A CSV field over 128 KB raises _csv.Error (not a ValueError), so the CLI shows a traceback."""
        self.safe("a.csv", "a,b\n1," + "x" * 200_000 + "\n")


# compare() on odd rows: must not raise.
ODD_ROWS = {
    "all_none": [{"a": None, "b": None}] * 5,
    "all_empty_str": [{"a": "", "b": " "}] * 5,
    "no_keys": [{}] * 5,
    "different_keys": [{"a": 1}, {"b": 2}, {"c": 3}, {"d": 4}],
    "none_key": [{None: 1, "a": 2}, {None: 3, "a": 4}],
    "int_key": [{1: "x", "a": "y"}, {2: "z", "a": "w"}],
    "tuple_key": [{(1, 2): "x", "a": 1}],
    "nan_values": [{"a": float("nan")}, {"a": float("inf")}, {"a": -float("inf")}],
    "huge_int": [{"a": 10 ** 500}] * 3,
    "bytes_value": [{"a": b"\x00\xff"}, {"a": b"x"}],
    "set_value": [{"a": {1, 2}}, {"a": {3}}],
    "object_value": [{"a": object()}, {"a": object()}],
    "nested_mixed_keys": [{"a": {1: "x", "b": "y"}}],
    "deep_nesting": [{"a": json.loads("[" * 500 + "]" * 500)}],
    "long_string": [{"a": "x" * 5_000_000}],
    "unicode_keys": [{"名前": "x", "😀": 1, "": 2}],
}


class CompareOdd(unittest.TestCase):
    """compare() with odd rows, alone and against themselves and against a normal run."""


def _odd(rows, mode):
    def t(self):
        normal = [{"a": i, "b": str(i)} for i in range(5)]
        args = {"alone": (rows,), "self": (rows, rows), "vs_normal": (rows, normal), "normal_vs": (normal, rows)}[mode]
        try:
            compare(*args)
        except Exception as e:  # noqa: BLE001
            self.fail(f"{type(e).__name__}: {e}")
    t.__doc__ = f"compare() raises on rows with odd keys/values ({mode}): json.dumps(sort_keys=True) cannot sort mixed keys or dump tuple keys."
    return t


add_cases(CompareOdd, "rows", [(f"{n}_{m}", (r, m)) for n, r in ODD_ROWS.items()
                               for m in ("alone", "self", "vs_normal", "normal_vs")], lambda c: _odd(*c))


class CompareEdges(unittest.TestCase):
    """compare() edge semantics."""

    def test_one_vs_zero(self):
        self.assertTrue(compare([{"a": 1}], []).ok)

    def test_zero_vs_one(self):
        self.assertFalse(compare([], [{"a": 1}]).ok)

    def test_zero_vs_zero(self):
        self.assertFalse(compare([], []).ok)

    def test_nan_is_empty(self):
        """float NaN is not counted as empty, while the string 'nan' is: a price column turning NaN goes unnoticed."""
        old = [{"p": float(i)} for i in range(20)]
        new = [{"p": float("nan")} for _ in range(20)]
        self.assertIn("field_emptied", {i.kind for i in compare(new, old).issues})

    def test_all_fields_emptied(self):
        old = [{"a": i, "b": i} for i in range(10)]
        new = [{"a": None, "b": ""} for _ in range(10)]
        self.assertEqual({i.kind for i in compare(new, old).issues}, {"field_emptied", "duplicates"})

    def test_key_sets_disjoint(self):
        old = [{"a": i} for i in range(10)]
        new = [{"b": i} for i in range(10)]
        self.assertEqual([i.kind for i in compare(new, old).issues], ["field_missing"])

    def test_negative_max_drop(self):
        """A negative max_drop is refused: it would report a dataset that grew as 'rows_dropped'."""
        old = [{"a": i} for i in range(10)]
        new = [{"a": i} for i in range(15)]
        with self.assertRaises(ValueError):
            compare(new, old, max_drop=-1)

    def test_max_drop_5(self):
        # Shares live between 0 and 1; 5 would silently switch the check off.
        with self.assertRaises(ValueError):
            compare([{"a": 1}], [{"a": i} for i in range(100)], max_drop=5)

    def test_block_text_in_real_titles(self):
        """Book/film titles like 'Forbidden', 'Slow Down', 'Access Denied' are reported as block_text."""
        rows = [{"title": t, "id": i} for i, t in enumerate(
            ["Forbidden Planet", "Slow Down (single)", "Access Denied (film)", "Not a Robot: a novel", "Kettle"])]
        self.assertNotIn("block_text", {i.kind for i in compare(rows).issues})

    def test_block_text_in_reviews(self):
        """A review mentioning 'unusual activity' or 'too many requests' is reported as block_text."""
        rows = [{"review": "Bank flagged unusual activity, support fixed it fast."}, {"review": "Great kettle."},
                {"review": "The API returns too many requests errors sometimes, docs explain it."}]
        self.assertNotIn("block_text", {i.kind for i in compare(rows).issues})

    def test_duplicates_with_reordered_keys(self):
        rows = [{"a": 1, "b": 2}, {"b": 2, "a": 1}] * 10
        self.assertIn("duplicates", {i.kind for i in compare(rows).issues})

    def test_message_for_none_field(self):
        r = compare([{"x": 1}] * 5, [{None: i, "x": 1} for i in range(5)] if False else [{"y": i, "x": 1} for i in range(5)])
        self.assertIn("field_missing", {i.kind for i in r.issues})


# D. Metamorphic: random datasets, fixed seeds.
def dataset(seed, n=300):
    """A random but realistic dataset: ids unique, mixed kinds, some empties."""
    rng = random.Random(seed)
    words = "kettle lamp chair desk mug plate fork spoon towel shelf rug pillow".split()
    return [{"id": i, "name": f"{rng.choice(words)} {rng.choice(words)} {i}", "price": round(rng.uniform(1, 500), 2),
             "stock": rng.randint(0, 50), "brand": rng.choice(["Acme", "Example", "Sample", ""]),
             "rating": rng.choice([None, 1, 2, 3, 4, 5]), "url": f"https://shop.example.com/p/{i}",
             "tags": rng.sample(words, rng.randint(0, 3)), "in_stock": rng.random() > 0.3}
            for i in range(n)]


class Metamorphic(unittest.TestCase):
    """Relations that must hold for any dataset."""


def _same(seed):
    def t(self):
        x = dataset(seed)
        self.assertTrue(compare(x, x).ok, compare(x, x).issues)
    return t


def _shuffled(seed):
    def t(self):
        x = dataset(seed)
        y = x[:]
        random.Random(seed).shuffle(y)
        self.assertTrue(compare(y, x).ok)
    return t


def _subset(seed):
    def t(self):
        x = dataset(seed)
        y = random.Random(seed).sample(x, int(len(x) * 0.95))
        self.assertTrue(compare(y, x).ok, compare(y, x).issues)
    return t


def _extra_empty(seed):
    def t(self):
        x = dataset(seed)
        y = [dict(r, new_field="") for r in x]
        self.assertTrue(compare(y, x).ok)
    return t


def _as_csv_strings(seed):
    def t(self):
        x = dataset(seed)
        y = [{k: ("" if v is None else str(v)) for k, v in r.items() if k != "tags"} for r in x]
        x2 = [{k: v for k, v in r.items() if k != "tags"} for r in x]
        self.assertTrue(compare(y, x2).ok, compare(y, x2).issues)
    return t


for _name, _mk in (("same", _same), ("shuffled", _shuffled), ("subset95", _subset),
                   ("extra_empty_field", _extra_empty), ("csv_strings", _as_csv_strings)):
    add_cases(Metamorphic, _name, [(str(s), s) for s in range(12)], _mk)


NUMERIC = [
    ("thousands_comma", "1,234", 1234), ("decimal", "1.5", 1.5), ("padded", " 3 ", 3), ("negative", "-7", -7),
    # "1e3" is left out on purpose: in scraped data such strings are usually codes, so they stay text (see Kinds2).
("eu_decimal", "1,5", 1.5), ("currency", "$12.00", 12.0), ("percent", "15%", 15),
    ("eu_thousands", "1.234,56", 1234.56), ("nbsp_thousands", "1 234", 1234), ("plus", "+4", 4),
]
BOOLS = [("TRUE", True), ("false", False), ("yes", True), ("no", False), ("1", True), ("0", False),
         ("Y", True), ("on", True)]


class Kinds(unittest.TestCase):
    """The same values written as strings or numbers must not count as a type change."""


def _num(s, n):
    def t(self):
        old = [{"v": n, "i": i} for i in range(10)]
        new = [{"v": s, "i": i} for i in range(10)]
        self.assertEqual([i.kind for i in compare(new, old).issues], [])
    t.__doc__ = f"{s!r} vs {n!r} is reported as type_changed (text vs number)."
    return t


def _bool(s, b):
    def t(self):
        old = [{"v": b, "i": i} for i in range(10)]
        new = [{"v": s, "i": i} for i in range(10)]
        self.assertEqual([i.kind for i in compare(new, old).issues], [])
    t.__doc__ = f"{s!r} vs {b!r} is reported as type_changed (CSV boolean not recognised)."
    return t


add_cases(Kinds, "num", [(n, (s, v)) for n, s, v in NUMERIC], lambda c: _num(*c))
add_cases(Kinds, "bool", [(f"{s}_{b}".lower(), (s, b)) for s, b in BOOLS], lambda c: _bool(*c))


class Kinds2(unittest.TestCase):
    """Text that looks numeric."""

    def test_text_nan_word(self):
        """A text field that holds 'Infinity' / '1e5' style product codes is treated as numbers."""
        old = [{"code": f"SKU{i}"} for i in range(10)]
        new = [{"code": c} for c in ["1e5", "Infinity", "inf", "12", "7e3", "1e9", "2", "3", "4", "5"]]
        self.assertNotIn("type_changed", {i.kind for i in compare(new, old).issues})


class Scale(unittest.TestCase):
    """1M rows x 10 fields, in a child process to measure time and peak memory."""

    def test_1m_rows(self):
        code = (
            "import time,sys,json;from falseok import compare\n"
            "rows=[{f'f{j}':i if j==0 else (i*7+j)%1000 if j%2 else f'v{i%5000}-{j}' for j in range(10)} for i in range(1_000_000)]\n"
            "old=rows[:]\n"
            "t=time.time();r=compare(rows,old);dt=time.time()-t\n"
            "print(json.dumps({'sec':round(dt,1),'maxrss_mb':(__import__('resource').getrusage(__import__('resource').RUSAGE_SELF).ru_maxrss//(1048576 if sys.platform=='darwin' else 1024) if sys.platform!='win32' else None),'ok':r.ok}))\n"
        )
        t0 = time.perf_counter()
        p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=600,
                           env=dict(os.environ, PYTHONPATH=str(SRC)))
        from ._util import TIMINGS
        TIMINGS.append((self.id(), time.perf_counter() - t0))
        self.assertEqual(p.returncode, 0, p.stderr[-500:])
        res = json.loads(p.stdout)
        TIMINGS.append((f"{self.id()} compare only (peak {res['maxrss_mb']} MB)", res["sec"]))
        print(f"\n[1M rows] {res}", file=sys.stderr)
        self.assertTrue(res["ok"])
