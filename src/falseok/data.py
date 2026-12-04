"""Data check: did today's scrape silently lose rows or fields compared to the last good run?"""
from __future__ import annotations

import csv
import gzip
import io
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable, List, Optional

from .page import load_signatures


@dataclass
class Issue:
    kind: str  # rows_dropped, field_missing, field_emptied, field_constant, type_changed, duplicates, block_text
    field: Optional[str]
    message: str


@dataclass
class DataReport:
    rows: int
    rows_before: Optional[int]
    issues: List[Issue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.issues

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "rows": self.rows,
            "rows_before": self.rows_before,
            "issues": [i.__dict__ for i in self.issues],
        }


def _decode(data: bytes) -> str:
    if data[:2] == b"\x1f\x8b":
        try:
            data = gzip.decompress(data)
        except (OSError, EOFError):
            raise ValueError("looks gzip-compressed but cannot be unpacked") from None
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    if b"\x00" in data[:4096]:
        raise ValueError("binary file, not JSON or CSV")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")  # what Excel on Windows saves


def _row_lists(node, depth=0):
    """Every list of objects inside a JSON document, up to 3 levels down."""
    if isinstance(node, list):
        dicts = sum(1 for x in node if isinstance(x, dict))
        if dicts:
            yield dicts, node
    if isinstance(node, dict) and depth < 3:
        for v in node.values():
            yield from _row_lists(v, depth + 1)


def _from_json(text: str) -> List[dict]:
    data = json.loads(text)
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        found = sorted(_row_lists(data), key=lambda c: -c[0])
        if found:
            return [r for r in found[0][1] if isinstance(r, dict)]
        return [data]
    raise ValueError(f"the JSON holds a single {type(data).__name__}, not rows")


def _from_jsonl(text: str) -> List[dict]:
    rows = []
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError as e:
            raise ValueError(f"line {n} is not valid JSON ({e.msg})") from None
        if isinstance(r, dict):
            rows.append(r)
    return rows


def _from_csv(text: str) -> List[dict]:
    try:
        csv.field_size_limit(2**31 - 1)
    except OverflowError:
        pass
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    try:
        table = list(csv.reader(io.StringIO(text), dialect))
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
    low = path.lower()
    start = text.lstrip()[:1]
    if low.endswith((".csv", ".tsv")) or start not in ("[", "{"):
        if not text.strip():
            return []
        try:
            scalar = json.loads(text)
        except json.JSONDecodeError:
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


def _kind(v) -> str:
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, str):
        s = v.strip().replace(" ", " ").replace(" ", " ")
        if s.lower() in _BOOL_WORDS:
            return "bool"  # CSV keeps booleans as text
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


class _Profile:
    def __init__(self, rows: List[dict]):
        self.n = len(rows)
        self.fields = Counter()  # rows where the key exists
        self.empty = Counter()
        self.kinds = {}
        self.values = {}
        for r in rows:
            for k, v in r.items():
                self.fields[k] += 1
                if _empty(v):
                    self.empty[k] += 1
                    continue
                self.kinds.setdefault(k, Counter())[_kind(v)] += 1
                vals = self.values.setdefault(k, set())
                if len(vals) < 50:
                    vals.add(_dump(v)[:200])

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


def _block_phrases() -> List:
    return [s["_rx"] for s in load_signatures() if s.get("in_data")]


def _check_share(name: str, x: float) -> float:
    if not isinstance(x, (int, float)) or x != x or not 0 <= x <= 1:
        raise ValueError(f"{name} must be a share between 0 and 1 (0.2 = 20%), got {x!r}")
    return x


def compare(
    rows: List[dict],
    before: Optional[List[dict]] = None,
    max_drop: float = 0.2,
    max_empty_jump: float = 0.15,
    max_duplicates: float = 0.05,
) -> DataReport:
    """Check a dataset on its own, and against a previous good run if you pass one."""
    _check_share("max_drop", max_drop)
    _check_share("max_empty_jump", max_empty_jump)
    _check_share("max_duplicates", max_duplicates)
    rows = [r for r in rows if isinstance(r, dict)]
    if before is not None:
        before = [r for r in before if isinstance(r, dict)]
    now = _Profile(rows)
    report = DataReport(rows=now.n, rows_before=len(before) if before is not None else None)
    add = report.issues.append

    if now.n == 0:
        add(Issue("rows_dropped", None, "the dataset is empty"))
        return report

    # Duplicates: whole rows that repeat.
    keys = Counter(_dump(r) for r in rows)
    dupes = sum(c - 1 for c in keys.values() if c > 1)
    if dupes / now.n > max_duplicates:
        add(Issue("duplicates", None, f"{dupes} of {now.n} rows are exact repeats ({_pct(dupes / now.n)})"))

    # Block text that ended up inside the data ("Robot Check" as a product title).
    phrases = _block_phrases()
    hit_rows, example = 0, None
    for r in rows:
        for k, v in r.items():
            if isinstance(v, str) and any(p.search(v) for p in phrases):
                hit_rows += 1
                example = example or (k, v[:60])
                break
    if hit_rows:
        add(Issue("block_text", example[0], f'{hit_rows} {"row contains" if hit_rows == 1 else "rows contain"} block-page text, e.g. {example[0]} = "{example[1]}"'))

    if before is None:
        for k in now.fields:
            rate = now.empty_rate(k)
            if rate == 1.0 and now.n >= 3:
                add(Issue("field_emptied", k, f"{k}: empty in all {now.n} rows"))
        return report

    old = _Profile(before)
    if old.n:
        drop = (old.n - now.n) / old.n
        if drop > max_drop:
            add(Issue("rows_dropped", None, f"{now.n} rows, was {old.n} (-{_pct(drop)})"))

    for k in old.fields:
        if old.empty_rate(k) >= 0.95:
            continue  # was already empty, nothing to lose
        if k not in now.fields:
            add(Issue("field_missing", k, f"{k}: gone (was in {_pct(old.fields[k] / old.n)} of rows)"))
            continue
        e_old, e_now = old.empty_rate(k), now.empty_rate(k)
        if e_now - e_old > max_empty_jump:
            add(Issue("field_emptied", k, f"{k}: {_pct(e_old)} empty before, {_pct(e_now)} now"))
            continue
        k_old, k_now = old.main_kind(k), now.main_kind(k)
        if k_old and k_now and not _same_kind(k_old, k_now):
            add(Issue("type_changed", k, f"{k}: was mostly {k_old}, now mostly {k_now}"))
        if len(old.values.get(k, ())) > 1 and len(now.values.get(k, ())) == 1 and now.n >= 5:
            only = next(iter(now.values[k]))
            add(Issue("field_constant", k, f"{k}: every row now has the same value {only[:40]}"))
    return report


def check_rows(rows: Iterable[dict], **kw) -> DataReport:
    """Check one dataset with no previous run to compare against."""
    return compare(list(rows), None, **kw)
