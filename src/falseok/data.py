"""Data check: did today's scrape silently lose rows or fields compared to the last good run?"""
from __future__ import annotations

import csv
import gzip
import io
import json
import re
import zlib
from collections import Counter
from itertools import chain
from dataclasses import dataclass, field
from typing import Iterable, List, Optional

from .page import load_signatures


@dataclass
class Issue:
    kind: str  # rows_dropped, rows_below_min, field_missing, field_emptied, field_below_min, field_constant,
    # type_changed, duplicates, block_text
    field: Optional[str]
    message: str


@dataclass
class DataReport:
    rows: int
    rows_before: Optional[int]
    issues: List[Issue] = field(default_factory=list)
    notes: List[Issue] = field(default_factory=list)  # worth a look, not a break: never part of ok

    @property
    def ok(self) -> bool:
        return not self.issues

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "rows": self.rows,
            "rows_before": self.rows_before,
            "issues": [i.__dict__ for i in self.issues],
            "notes": [i.__dict__ for i in self.notes],
        }


def _decode(data: bytes) -> str:
    if data[:2] == b"\x1f\x8b":
        try:
            data = gzip.decompress(data)
        except (OSError, EOFError, zlib.error):
            raise ValueError("looks gzip-compressed but cannot be unpacked") from None
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    if b"\x00" in data[:4096]:
        raise ValueError("binary file, not JSON or CSV")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")  # what Excel on Windows saves


def _row_lists(node, depth=0, collection=False):
    """Every list of objects inside a JSON document, up to 3 levels down, but for the "errors" of an answer."""
    if isinstance(node, list):
        dicts = sum(1 for x in node if isinstance(x, dict))
        if dicts or (collection and not node):
            yield dicts, node
    if isinstance(node, dict) and depth < 3:
        from .api import _COLLECTION_KEYS
        for key, v in node.items():
            if key == "errors":
                continue
            yield from _row_lists(v, depth + 1, key in _COLLECTION_KEYS or len(node) == 1)


def _loads(text: str):
    """json.loads, with JSON nested too deep for the parser reported as a JSONDecodeError (as unparseable JSON)."""
    try:
        return json.loads(text)
    except RecursionError:
        raise json.JSONDecodeError("nested too deep", text, 0) from None


def _empty_list(node, depth=0) -> Optional[str]:
    """The key of the first empty list inside a JSON object, up to 3 levels down, or None."""
    if isinstance(node, dict) and depth < 3:
        for key, v in node.items():
            name = key if isinstance(v, list) and not v else _empty_list(v, depth + 1)
            if name is not None:
                return name
    return None


def _from_json(text: str) -> List[dict]:
    data = _loads(text)
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        found = sorted(_row_lists(data), key=lambda c: -c[0])
        if found:
            return [r for r in found[0][1] if isinstance(r, dict)]
        if data.get("errors"):
            raise ValueError('no rows in the JSON, only "errors"')
        name = _empty_list(data)
        if name is not None:  # {"hotels": [], "count": 0} is a run that found nothing, not a dataset of one row
            raise ValueError(f'no rows in the JSON: its list "{name}" is empty (save a single record as a list or as JSON Lines)')
        return [data]
    raise ValueError(f"the JSON holds a single {type(data).__name__}, not rows")


def _from_jsonl(text: str) -> List[dict]:
    rows = []
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            r = _loads(line)
        except json.JSONDecodeError as e:
            raise ValueError(f"line {n} is not valid JSON ({e.msg})") from None
        if isinstance(r, dict):
            rows.append(r)
    return rows


def _cells(text: str, delimiter: str) -> List[List[str]]:
    return list(csv.reader(io.StringIO(text), delimiter=delimiter, skipinitialspace=True))


def _delimiter(sample: str) -> str:
    """The separator that splits the header and gives the most lines the header's width; the comma when none does.
    The comma goes last: "Price, EUR;Name" over "1,50;Bread" splits evenly by both. (csv.Sniffer answers differently
    from one Python version to the next.)"""
    best, top = ",", 0.0
    for d in "\t;|,":
        widths = [len(r) for r in _cells(sample, d) if r]
        if widths and widths[0] > 1 and widths.count(widths[0]) / len(widths) > top:
            best, top = d, widths.count(widths[0]) / len(widths)
    return best


def _from_csv(text: str) -> List[dict]:
    try:
        csv.field_size_limit(2**31 - 1)
    except OverflowError:
        pass
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\n")
    told = re.match(r'"?sep=(.)"?\n\n*', text, re.I)  # Excel's own first line
    if told:
        text = text[told.end():]
    sample = text[:8192]
    if len(text) > len(sample):
        sample = sample[:sample.rfind("\n") + 1] or sample  # no half line at the end
    try:
        table = _cells(text, told.group(1) if told else _delimiter(sample))
    except csv.Error as e:
        raise ValueError(f"cannot read the CSV ({e})") from None
    if not table:
        return []
    header, seen = [], Counter()
    for i, name in enumerate(table[0]):
        name = name.strip() or f"column_{i + 1}"
        seen[name] += 1
        header.append(name if seen[name] == 1 else f"{name}_{seen[name]}")
    rows = []
    for cells in table[1:]:
        if not any(c.strip() for c in cells):
            continue
        row = {h: (cells[i] if i < len(cells) else None) for i, h in enumerate(header)}
        for i in range(len(header), len(cells)):
            row[f"column_{i + 1}"] = cells[i]  # a ragged row: extra cells get their own columns
        rows.append(row)
    return rows


def load_rows(path: str) -> List[dict]:
    """Read JSON (a list, or an object holding one), JSON Lines or CSV, guessing from the content.

    Raises ValueError when the file holds no rows we can read.
    """
    with open(path, "rb") as f:
        text = _decode(f.read())
    low = str(path).lower().removesuffix(".gz")
    at = len(text) - len(text.lstrip())
    while text.startswith("<!--", at):
        end = text.find("-->", at)
        at = len(text) if end < 0 else end + 3
        while text[at:at + 1].isspace():
            at += 1
    if re.match(r"<(?:!doctype\s+html|html|head|body|title|h1|div|p)\b", text[at:at + 200], re.I):
        raise ValueError("HTML page where rows were expected")
    start = text.lstrip()[:1]
    if low.endswith((".csv", ".tsv")) or start not in ("[", "{"):
        if not text.strip():
            return []
        try:
            scalar = _loads(text)
        except json.JSONDecodeError:
            if low.endswith((".json", ".jsonl", ".ndjson")):
                raise ValueError("invalid JSON") from None
            return _from_csv(text)
        raise ValueError(f"the file holds a single JSON {type(scalar).__name__}, not rows")
    if low.endswith((".jsonl", ".ndjson")):
        return _from_jsonl(text)
    try:
        return _from_json(text)
    except json.JSONDecodeError:
        return _from_jsonl(text)


_EMPTY_WORDS = {"null", "none", "n/a", "na", "nan", "undefined", "-"}


def _empty(v) -> bool:
    if v is None:
        return True
    if isinstance(v, float) and v != v:  # NaN
        return True
    if isinstance(v, str):
        s = v.strip()
        return not s or s.lower() in _EMPTY_WORDS
    if isinstance(v, (list, dict, tuple, set)):
        return not v
    return False


_BOOL_WORDS = {"true", "false", "yes", "no", "y", "n", "on", "off"}
_NUMBER = re.compile(r"^[+-]?(\d[\d,. ']*)?\d$|^[+-]?\d*[.,]\d+$")
_MONEY = re.compile(r"^[\s$€£¥₹₽₺₩¢%]+|[\s$€£¥₹₽₺₩¢%]+$|^(usd|eur|gbp|ron|lei|chf|cad|aud)\s*|\s*(usd|eur|gbp|ron|lei|chf|cad|aud)$", re.I)
# A character no number can hold, even after the currency is taken off (re.I also folds ſ, İ and ı into s and i).
_NOT_NUMBER = re.compile(r"[^\d\s+\-.,'$€£¥₹₽₺₩¢%usdeiorgbpnlchfaUSDEIORGBPNLCHFAſİı]")


def _kind(v) -> str:
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, str):
        s = v.strip().replace(" ", " ").replace(" ", " ")
        if s.lower() in _BOOL_WORDS:
            return "bool"  # CSV keeps booleans as text
        if _NOT_NUMBER.search(s):
            return "text"  # most text stops here, before the two slower patterns
        if _NUMBER.match(_MONEY.sub("", s)):
            return "number"
        return "text"
    if isinstance(v, (list, tuple)):
        return "list"
    if isinstance(v, dict):
        return "object"
    return type(v).__name__


def _same_kind(a: str, b: str) -> bool:
    # 0/1 and true/false are the same column in different clothes.
    return a == b or {a, b} == {"bool", "number"}


def _dump(v, depth: int = 0) -> str:
    """A stable text form of any value, also for dicts with odd keys."""
    if depth > 40:
        return "..."  # deeper than any real record; stops runaway recursion
    if isinstance(v, dict):
        items = sorted(((str(k), _dump(x, depth + 1)) for k, x in v.items()))
        return "{" + ",".join(f"{k}:{x}" for k, x in items) + "}"
    if isinstance(v, (list, tuple)):
        return "[" + ",".join(_dump(x, depth + 1) for x in v) + "]"
    try:
        return json.dumps(v)
    except (TypeError, ValueError):
        return repr(v)


def _row_key(r: dict) -> str:
    """A row as text, to spot exact repeats. The C JSON encoder does it about 10 times faster than _dump; rows it
    cannot encode (odd keys or values, deep nesting) fall back to _dump, marked so the two forms never mix."""
    try:
        return json.dumps(r, sort_keys=True)
    except (TypeError, ValueError, RecursionError):
        return "\x00" + _dump(r)


def _repeat_candidates(rows: List[dict], prof) -> List[dict]:
    """The rows that could be exact repeats. Rows equal as JSON are equal as sets of (key, value) pairs, so a row whose
    pairs appear once cannot repeat and skips the slow JSON encoding. Odd data (NaN, non-text keys, lists) keeps all rows."""
    if prof.nan or prof.slow or not all(type(k) is str for k in prof.fields):
        return rows
    try:
        sets = [frozenset(r.items()) for r in rows]
    except TypeError:
        return rows
    seen = Counter(sets)
    return [r for r, f in zip(rows, sets) if seen[f] > 1]


_PLAIN_TYPES = (str, int, float, bool, type(None))


class _Profile:
    def __init__(self, rows: List[dict], judged: Optional[dict] = None):
        self.n = len(rows)
        self.fields = Counter(chain.from_iterable(rows))  # rows where the key exists, in first-seen order
        self.empty = Counter()
        self.kinds = {}
        self.values = {}
        self.slow = False
        self.nan = False  # a NaN anywhere: equal rows may then not compare equal as Python values
        # Column by column. Real columns repeat their values ("Diesel" 2,000 times): equal values are counted in one
        # C-level pass, then each distinct value is judged once (and once for both runs: pass the same judged dict).
        # Keyed by (type, value), since 1, 1.0 and True are equal in Python but not the same value here.
        judged = {} if judged is None else judged
        for k, have in self.fields.items():
            col = [r[k] for r in rows] if have == self.n else [r[k] for r in rows if k in r]
            try:
                counts = Counter(zip(map(type, col), col))
                exact = (float, 0.0) not in counts  # 0.0 and -0.0 would merge; they print differently
            except TypeError:  # a list or dict in the column
                exact = False
            if not exact:
                self._slow(k, col)
                continue
            kinds, vals = Counter(), set()
            for key, n in counts.items():
                j = judged.get(key)
                if j is None:
                    e = _empty(key[1])
                    if key[0] is float and key[1] != key[1]:
                        self.nan = True
                    j = judged[key] = [e, None if e else _kind(key[1]), None]
                if j[0]:
                    self.empty[k] += n
                    continue
                kinds[j[1]] += n
                if len(vals) < 50:
                    if j[2] is None:
                        j[2] = _dump(key[1])
                    vals.add(j[2])
            if kinds:
                self.kinds[k] = kinds
                self.values[k] = vals

    def _slow(self, k, col) -> None:
        """Value by value, for a column holding lists or dicts (or a 0.0 next to a -0.0)."""
        self.slow = True
        for v in col:
            if _empty(v):
                self.empty[k] += 1
                continue
            self.kinds.setdefault(k, Counter())[_kind(v)] += 1
            vals = self.values.setdefault(k, set())
            if len(vals) < 50:
                vals.add(_dump(v))

    def empty_rate(self, k) -> float:
        # A missing key counts as empty.
        return (self.empty[k] + self.n - self.fields[k]) / self.n if self.n else 0.0

    def main_kind(self, k) -> Optional[str]:
        c = self.kinds.get(k)
        if not c:
            return None
        # Ties: text wins (the general kind), then by name; never by row order.
        return sorted(c.items(), key=lambda kv: (-kv[1], kv[0] != "text", kv[0]))[0][0]


def _pct(x: float) -> str:
    return f"{x * 100:.0f}%"


_PHRASES = None


def _block_phrases():
    """One search for every block phrase at once, built once (one pass per value instead of one per phrase)."""
    global _PHRASES
    if _PHRASES is None:
        parts = [f"(?:{s['_rx'].pattern})" for s in load_signatures() if s.get("in_data")]
        _PHRASES = re.compile("|".join(parts), re.I) if parts else re.compile(r"(?!)")
    return _PHRASES


_LONG_TEXT = 400  # from this length a value is free text (description, review), not a block page
_HEAD = 200  # a block phrase in long free text only counts when it opens the text


def _block_hit(v: str, phrases) -> bool:
    """True when the value reads as block-page text; a phrase deep inside a long description or review is content."""
    m = phrases.search(v)
    if m is None:
        return False
    if len(v) <= _LONG_TEXT or m.start() < _HEAD or v.lstrip()[:1] == "<":
        return True  # short value, phrase at the start, or markup (a stored page keeps its phrase deeper)
    return False


# Fields that echo the input of a search or a page (the hotel, the query, the start address) back on every row.
_GROUP_FIELDS = ("search", "searchQuery", "search_query", "query", "keywords", "keyword", "input", "inputUrl",
                 "startUrl", "searchUrl", "url")


def _group_field(rows: List[dict], group: Optional[str]) -> Optional[str]:
    """The field that says which input a row came from: the one asked for, else the first usual input-echo field that is
    on every row and repeats (a field with a different value on every row, like a plain url, is no grouping)."""
    if group is not None:
        if not any(group in r for r in rows):
            raise ValueError(f"group field {group!r} is not in the data")
        return group
    for k in _GROUP_FIELDS:
        vals = [r.get(k) for r in rows]
        if any(v is None or isinstance(v, (dict, list)) or _empty(v) for v in vals):
            continue
        if 1 < len(set(map(str, vals))) < len(vals):
            return k
    return None


def _group_count(rows: List[dict], key: str) -> int:
    """How many different inputs the rows came from."""
    return len({_dump(r[key]) if isinstance(r[key], (dict, list)) else str(r[key])
                for r in rows if key in r and not _empty(r[key])})


def _check_share(name: str, x: float) -> float:
    if not isinstance(x, (int, float)) or x != x or not 0 <= x <= 1:
        raise ValueError(f"{name} must be a share between 0 and 1 (0.2 = 20%), got {x!r}")
    return x


def _required(require) -> dict:
    """{field: the least share of rows where it must be filled}; plain names mean every row."""
    if require is None:
        return {}
    if isinstance(require, str):
        require = [require]
    wanted = dict(require) if isinstance(require, dict) else {name: 1.0 for name in require}
    for name, share in wanted.items():
        _check_share(f"require {name!r}", share)
    return wanted


def compare(
    rows: List[dict],
    before: Optional[List[dict]] = None,
    max_drop: float = 0.2,
    max_empty_jump: float = 0.15,
    max_duplicates: float = 0.05,
    group: Optional[str] = None,
    min_rows: Optional[int] = None,
    require=None,
    asked=None,
    place: Optional[str] = None,
) -> DataReport:
    """Check a dataset on its own, and against a previous good run if you pass one.

    group: the field that tells which input a row came from (a hotel, a search). A field that is the same on every row
    of a run that read one input is normal and is not reported as constant; with no group, the usual input-echo fields
    (search, query, keywords, input, startUrl ...) are tried.
    min_rows: fewer rows than this is an issue (rows_below_min), with or without a previous run.
    require: fields that must be filled: names (in every row) or {"price": 0.9} (in at least 90% of rows); an issue
    (field_below_min) otherwise, with or without a previous run.
    asked, place: what these rows answer (one search): rows that hold no word of it, or that are elsewhere, are an issue
    (rows_not_asked); docs/answer.md."""
    _check_share("max_drop", max_drop)
    _check_share("max_empty_jump", max_empty_jump)
    _check_share("max_duplicates", max_duplicates)
    if min_rows is not None and (isinstance(min_rows, bool) or not isinstance(min_rows, int) or min_rows < 1):
        raise ValueError(f"min_rows must be a whole number of 1 or more, got {min_rows!r}")
    wanted = _required(require)
    if asked is not None or place is not None:
        from .answer import _check_place, _strings, wrong_rows
        asked = _strings(asked, "asked")
        _check_place(place)
    rows = [r for r in rows if isinstance(r, dict)]
    if rows and group is not None:
        _group_field(rows, group)  # fails now, not only when a constant turns up
    if before is not None:
        before = [r for r in before if isinstance(r, dict)]
    judged: dict = {}  # shared by both runs: most values come back from one day to the next
    now = _Profile(rows, judged)
    report = DataReport(rows=now.n, rows_before=len(before) if before is not None else None)
    add = report.issues.append

    if now.n == 0:
        add(Issue("rows_dropped", None, "the dataset is empty"))
        return report

    if min_rows is not None and now.n < min_rows:
        add(Issue("rows_below_min", None, f"{now.n} rows, at least {min_rows} required"))

    if asked or place:
        off = wrong_rows(rows, asked or [], place)
        if off:
            add(Issue("rows_not_asked", None, off.detail))

    # Duplicates: whole rows that repeat.
    keys = Counter(_row_key(r) for r in _repeat_candidates(rows, now))
    dupes = sum(c - 1 for c in keys.values() if c > 1)
    if dupes / now.n > max_duplicates:
        add(Issue("duplicates", None, f"{dupes} of {now.n} rows are exact repeats ({_pct(dupes / now.n)})"))

    # Block text that ended up inside the data ("Robot Check" as a product title).
    phrases = _block_phrases()
    hit_rows, example = 0, None
    # Each distinct text is searched once; rows are walked only when some text matched.
    hits = {v for v in {v for r in rows for v in r.values() if isinstance(v, str)} if _block_hit(v, phrases)}
    for r in rows if hits else ():
        for k, v in r.items():
            if isinstance(v, str) and v in hits:
                hit_rows += 1
                example = example or (k, v[:60])
                break
    if hit_rows:
        add(Issue("block_text", example[0], f'{hit_rows} {"row contains" if hit_rows == 1 else "rows contain"} block-page text, e.g. {example[0]} = "{example[1]}"'))

    for k, share in wanted.items():
        filled = now.fields[k] - now.empty[k]
        if filled / now.n < share:
            add(Issue("field_below_min", k, f"{k}: filled in {filled} of {now.n} rows, at least {_pct(share)} required"))

    if before is None:
        for k in now.fields:
            rate = now.empty_rate(k)
            if rate == 1.0 and now.n >= 3 and k not in wanted:
                report.notes.append(Issue("field_emptied", k, f"{k}: empty in all {now.n} rows (no earlier run to compare: "
                                                              "maybe never filled for this kind of search)"))
        return report

    old = _Profile(before, judged)
    if old.n:
        drop = (old.n - now.n) / old.n
        if drop > max_drop:
            add(Issue("rows_dropped", None, f"{now.n} rows, was {old.n} (-{_pct(drop)})"))

    gkey = None  # the grouping field, found the first time a constant needs it ("" = none)
    for k in old.fields:
        if old.empty_rate(k) >= 0.95:
            continue  # was already empty, nothing to lose
        if k not in now.fields:
            add(Issue("field_missing", k, f"{k}: gone (was in {_pct(old.fields[k] / old.n)} of rows)"))
            continue
        e_old, e_now = old.empty_rate(k), now.empty_rate(k)
        # Subtract exact counts first so a 3/20 increase compares equal to 0.15.
        new_empty = now.empty[k] + now.n - now.fields[k]
        old_empty = old.empty[k] + old.n - old.fields[k]
        if (new_empty * old.n - old_empty * now.n) / (now.n * old.n) > max_empty_jump:
            add(Issue("field_emptied", k, f"{k}: {_pct(e_old)} empty before, {_pct(e_now)} now"))
            continue
        k_old, k_now = old.main_kind(k), now.main_kind(k)
        if k_old and k_now and not _same_kind(k_old, k_now):
            add(Issue("type_changed", k, f"{k}: was mostly {k_old}, now mostly {k_now}"))
        if len(old.values.get(k, ())) > 1 and len(now.values.get(k, ())) == 1 and now.n >= 5:
            if gkey is None:
                gkey = _group_field(rows + before, group) or ""  # both runs: this one may hold a single input
            if gkey and _group_count(rows, gkey) < 2:
                continue  # one input in this run: a value equal on all its rows is that input's own
            only = next(iter(now.values[k]))
            add(Issue("field_constant", k, f"{k}: every row now has the same value {only[:40]}"))
    return report


def check_rows(rows: Iterable[dict], **kw) -> DataReport:
    """Check one dataset with no previous run to compare against."""
    return compare(list(rows), None, **kw)
