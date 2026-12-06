"""Site memory: catch a dead deep address that answers 200 with another page of the same site (most often the home page).

One response alone cannot show this: the page is real, only not the one asked for. After seeing other pages of the
site, it can: a deep address whose page is the site's home page, or the very page already seen under two other
paths, is a "not found" in disguise.

What it can and cannot know:
- It only helps on sites it has already seen (a home page, or the same page at other paths); a new site gets the core alone.
- A single-page app that serves its home HTML for every route is flagged on purpose: whoever reads the raw HTML did
  not get the page asked for (a browser step would). Short app shells (little real text) are never flagged.
- Per site it keeps at most per_host records (200), so a check costs at most that many comparisons; past that the
  oldest are forgotten, and in a very large batch a page is compared only with the last per_host pages of its site.
- It lives in one process: check_pages_with_memory runs both passes there (no worker pool); save()/load() share it.
"""
from __future__ import annotations

import json
import re
import zlib
from collections import OrderedDict
from dataclasses import replace
from hashlib import blake2b
from typing import Dict, List, Optional

from .page import _HANDOVER, _HOME_PATH, PageResult, Signal, _Page, _parts, check_page, decode_html

# Thresholds, set on half of ~1,200 real sites (home page vs real deep pages vs made-up addresses answered 200).
# Two pages are "the same" only with the same title, a near simhash and a similar text length. Every natural copy
# of a home page seen was 0 bits apart with the same title; real deep pages flagged at 3 bits were date or author
# archives, and on long pages (huge menus) real pages came 0 bits apart with only the title to tell them apart.
# NEAR: simhash bits that may differ between two fetches of one page (counters, dates, a rotating teaser).
NEAR = 2
# LENGTH: the two visible texts may differ by at most this share of the longer one.
LENGTH = 0.05
# MIN_TEXT, MIN_SHINGLES: enough text that two pages matching by chance is implausible. Below it (an app shell with
# a short static frame on every route) the memory says nothing.
MIN_TEXT = 500
MIN_SHINGLES = 60
# OTHERS: a page identical to this many pages seen under other paths is a catch-all page too.
OTHERS = 2
SURE_BITS = 1  # a copy of the home page this close, title included, is called with high confidence
PER_HOST = 200  # records kept per host, oldest dropped first
_TEXT_CAP = 8_000  # characters of visible text fingerprinted: what the core reads anyway (the whole page's length too)

_WORD = re.compile(r"\w+")
_LANG = re.compile(r"^/[a-z]{2}(?:[-_][a-z]{2,4})?(?=/|$)")
_PAGING = re.compile(r"/(?:page|p|seite|pagina|strona|pag)/?\d+$|/\d{1,3}$")
_INDEX = re.compile(r"/index\.[a-z0-9]+$")


def _host(address: str) -> Optional[str]:
    """The host of an address, lower-cased and without "www."; None when it cannot be read."""
    parts = _parts(address) if address else None
    return parts[0] if parts and parts[0] else None


def _key(path: str) -> str:
    """A path folded so that variants of one page meet: no language prefix, index file, page number or end slash."""
    path = re.sub(r"/{2,}", "/", path.lower())
    path = _INDEX.sub("", _LANG.sub("", path, count=1)).rstrip("/")
    while True:
        shorter = _PAGING.sub("", path).rstrip("/")
        if shorter == path:
            return path
        path = shorter


def _simhash(text: str) -> tuple:
    """(64-bit simhash of the text's distinct lower-case word 3-grams, how many distinct 3-grams there were).
    Only a fixed eighth of the 3-grams (chosen by their crc32, so the same ones on every page) is hashed, for speed;
    all of them when that leaves fewer than 32."""
    words = _WORD.findall(text[:_TEXT_CAP].lower())
    grams = [g.encode() for g in set(map(" ".join, zip(words, words[1:], words[2:])))]
    if not grams:
        return 0, 0
    crc = zlib.crc32
    picked = [g for g in grams if not crc(g) & 7]
    if len(picked) < 32:
        picked = grams
    bits = [format(int.from_bytes(blake2b(g, digest_size=8).digest(), "big"), "064b") for g in picked]
    half = len(bits) / 2
    value = 0
    for column in zip(*bits):  # one column per bit, counted in C
        value = (value << 1) | (column.count("1") > half)
    return value, len(grams)


def _core(html, url, final_url, options: dict) -> tuple:
    """(check_page's result, the page reader it used or None): the core hands its reader over, so the page is not
    decoded and read a second time. Only this thread's next call is affected; the result is exactly check_page's."""
    _HANDOVER.on, _HANDOVER.reader = True, None
    try:
        return check_page(html, url=url, final_url=final_url, **options), _HANDOVER.reader
    finally:
        _HANDOVER.on, _HANDOVER.reader = False, None


def _title_hash(title: str) -> int:
    """A short, stable hash of the page title."""
    return zlib.crc32(" ".join(title.lower().split()).encode())


def _same(a: dict, b: dict) -> int:
    """Simhash bits apart when two records look like the same page (same title, near hash, similar length), else -1."""
    longer = max(a["n"], b["n"])
    if a["t"] != b["t"] or longer == 0 or abs(a["n"] - b["n"]) > LENGTH * longer:
        return -1
    apart = bin(a["h"] ^ b["h"]).count("1")
    return apart if apart <= NEAR else -1


class SiteMemory:
    """Pages already judged "ok", per site; check_page here also asks whether a deep address shows one of them."""

    def __init__(self, per_host: int = PER_HOST) -> None:
        """per_host: how many page records to keep for each site (the oldest go first); a whole number of at least 1,
        otherwise ValueError."""
        if isinstance(per_host, bool) or not isinstance(per_host, int) or per_host < 1:
            raise ValueError("per_host must be at least 1")
        self.per_host = per_host
        self.hosts: Dict[str, "OrderedDict[str, dict]"] = {}

    def __len__(self) -> int:
        return sum(len(v) for v in self.hosts.values())

    def _record(self, html, result: PageResult, url, final_url, headers, reader=None) -> Optional[tuple]:
        """(host, record, 3-grams, deep) for a page the core called "ok", or None without a usable address.
        reader: the core's own page reader (its text already read); without it the page is decoded and read here."""
        page = final_url or url
        at, asked = (_parts(str(page)) if page else None), (_parts(str(url)) if url else None)
        if at is None or not at[0]:
            return None
        if reader is None:
            if isinstance(html, (bytes, bytearray)):
                sent = {str(k).lower(): str(v) for k, v in (headers or {}).items()} if isinstance(headers, dict) else {}
                html = decode_html(bytes(html), sent.get("content-type"))
            reader = _Page(html or "", _TEXT_CAP)
        text = reader._text[:_TEXT_CAP]  # what the core read (all of a short page, at least _TEXT_CAP of a long one)
        value, grams = _simhash(text)
        root = bool(_HOME_PATH.match(at[1]) or (asked and _HOME_PATH.match(asked[1])) or _key(at[1]) == "")
        deep = not root and not (asked and _key(asked[1]) == "")
        # The whole text's length (on a long page the core measures the rest now; to_dict() would read it anyway):
        # pages with one huge menu share their first _TEXT_CAP characters, their lengths still differ.
        record = {"k": _key(at[1]), "r": root, "n": result.text_length, "h": value, "t": _title_hash(result.title)}
        return at[0], record, grams, deep

    def _match(self, host: str, record: dict, grams: int) -> Optional[Signal]:
        """The signal for a deep page that repeats the site's home page or a page seen under OTHERS other paths."""
        if record["n"] < MIN_TEXT or grams < MIN_SHINGLES:
            return None
        seen = self.hosts.get(host)
        if not seen:
            return None
        others = set()
        for rec in seen.values():
            if rec["k"] == record["k"]:
                continue  # the same page again (query, slash, language or paging variant)
            apart = _same(rec, record)
            if apart < 0:
                continue
            if rec["r"]:
                return Signal("same-as-home", "soft_404", f"the page is the site's home page ({apart} of 64 bits apart)")
            others.add(rec["k"])
        if len(others) >= OTHERS:
            shown = ", ".join(sorted("/" + k.lstrip("/") for k in others)[:3])
            return Signal("same-as-other-pages", "soft_404", f"the page already seen at {len(others)} other paths: {shown}")
        return None

    def learn(self, host: str, record: dict) -> None:
        """Keep a record for the site (replacing an older one for the same path), dropping the oldest past per_host."""
        seen = self.hosts.setdefault(host, OrderedDict())
        seen.pop(record["k"], None)
        seen[record["k"]] = record
        while len(seen) > self.per_host:
            seen.popitem(last=False)

    def _judge(self, result: PageResult, signal: Optional[Signal], record: dict, host: str) -> PageResult:
        """The core result turned into the core's "not found" verdict when the memory found a match."""
        if signal is None:
            return result
        return replace(result, verdict="soft_404", action="drop", reason=f"{signal.id} ({signal.detail})",
                       signals=[*result.signals, signal], vendor=None, confidence=self._confidence(signal, record, host))

    def _confidence(self, signal: Signal, record: dict, host: str) -> str:
        """High for a near-exact copy of the home page with its title, medium otherwise."""
        if signal.id != "same-as-home":
            return "medium"
        homes = [r for r in self.hosts.get(host, {}).values() if r["r"] and r["t"] == record["t"]]
        exact = any(bin(r["h"] ^ record["h"]).count("1") <= SURE_BITS for r in homes)
        return "high" if exact else "medium"

    def check_page(self, html, *, url=None, final_url=None, learn: bool = True, **options) -> PageResult:
        """check_page with the site's memory: same arguments; a deep address showing a page already seen elsewhere on
        the site becomes "soft_404" (signal same-as-home or same-as-other-pages). Pages left "ok" are remembered."""
        result, reader = _core(html, url, final_url, options)
        if result.verdict != "ok":
            return result
        made = self._record(html, result, url, final_url, options.get("headers"), reader)
        if made is None:
            return result
        host, record, grams, deep = made
        signal = self._match(host, record, grams) if deep else None
        if signal is None and learn:
            self.learn(host, record)
        return self._judge(result, signal, record, host)

    def to_dict(self) -> dict:
        """The memory as plain JSON-ready data."""
        return {"version": 1, "per_host": self.per_host,
                "hosts": {h: list(s.values()) for h, s in sorted(self.hosts.items())}}

    def save(self, path) -> None:
        """Write the memory to a JSON file."""
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, separators=(",", ":"))

    @classmethod
    def from_dict(cls, data: dict) -> "SiteMemory":
        """A memory rebuilt from to_dict's data (unknown fields ignored)."""
        try:
            mem = cls(int(data.get("per_host", PER_HOST)))
            for host, records in data.get("hosts", {}).items():
                for r in records:
                    mem.learn(host, {"k": str(r["k"]), "r": bool(r["r"]), "n": int(r["n"]), "h": int(r["h"]),
                                     "t": int(r["t"])})
        except (ValueError, RecursionError, OverflowError, KeyError, TypeError, AttributeError) as e:
            raise ValueError(f"not a falseok memory file ({type(e).__name__}: {str(e)[:60]})") from None
        return mem

    @classmethod
    def load(cls, path) -> "SiteMemory":
        """Read a memory written by save(); ValueError ("not a falseok memory file ...") for anything else."""
        with open(path, encoding="utf-8") as f:
            try:
                data = json.load(f)
            except (ValueError, RecursionError) as e:
                raise ValueError(f"not a falseok memory file ({type(e).__name__})") from None
        return cls.from_dict(data)


def check_pages_with_memory(items, memory: Optional[SiteMemory] = None, **common) -> List[PageResult]:
    """Check many pages so that their order does not matter: the first pass runs the core and remembers every "ok"
    page, the second judges each deep page against all the others. items: dicts of check_page arguments (html, url,
    final_url, status, headers, ...) or plain html; common: arguments for every page. memory: an existing one to add to.
    """
    mem = memory if memory is not None else SiteMemory()
    done = []
    for item in items:
        kw = {**common, **item} if isinstance(item, dict) else {**common, "html": item}
        html, url, final_url = kw.pop("html"), kw.pop("url", None), kw.pop("final_url", None)
        result, reader = _core(html, url, final_url, kw)
        made = mem._record(html, result, url, final_url, kw.get("headers"), reader) if result.verdict == "ok" else None
        if made is not None:
            mem.learn(made[0], made[1])
        done.append((result, made))
    out = []
    for result, made in done:
        if made is None:
            out.append(result)
            continue
        host, record, grams, deep = made
        out.append(mem._judge(result, mem._match(host, record, grams) if deep else None, record, host))
    return out
