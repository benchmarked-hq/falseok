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

Probe (optional, the caller does the request; falseok never touches the network): probe_url() makes an address of the
site that cannot exist, register_probe() keeps what the site answered to it ("not found" page, honest 404, or where it
sent the visitor); check_page then calls a page that is the same "not found" page soft_404 with high confidence.
Without a registered probe nothing changes.
"""
from __future__ import annotations

import json
import os
import re
import stat
import zlib
from collections import OrderedDict
from dataclasses import replace
from hashlib import blake2b
from typing import Dict, List, Optional
from urllib.parse import urljoin, urlsplit

from .page import _HANDOVER, _HOME_PATH, PageResult, Signal, _Page, _parts, _status, check_page, decode_html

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
PROBES = 3  # probe answers kept per host (fingerprints, targets and addresses each), oldest dropped first
PENDING = 8  # probe_url addresses per host whose anchor is remembered until registered, oldest dropped first
# EMPTY_RUN: different requests in a row that an API endpoint answered with no items, after it had answered with items,
# before check_api calls the next empty answer suspect (api-empty-run). Measured on 7 free public search APIs with real
# empty searches (31% of the answers, in 200 random orders per API): false flags per 1,000 answers 70.9 at 2, 18.7 at
# 3, 4.1 at 4, 1.0 at 5; a quiet block is caught after EMPTY_RUN - 1 lost answers.
# One empty answer alone is never flagged: real searches find nothing.
EMPTY_RUN = 4
ENDPOINTS = 1000  # API endpoints remembered (host + path), the least recently used dropped first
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
    grams = list(map(str.encode, set(map(" ".join, zip(words, words[1:], words[2:])))))
    if not grams:
        return 0, 0
    picked = [g for g, c in zip(grams, map(zlib.crc32, grams)) if not c & 7]
    if len(picked) < 32:
        picked = grams
    n = len(picked)
    # All 64-bit hashes as one string of 64 * n bits; bit column i is every 64th character from i, counted in C.
    bits = format(int.from_bytes(b"".join([blake2b(g, digest_size=8).digest() for g in picked]), "big"), f"0{64 * n}b")
    half = n / 2
    value = 0
    for i in range(64):
        value = (value << 1) | (bits[i::64].count("1") > half)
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


_ALNUM = "abcdefghijklmnopqrstuvwxyz0123456789"
_LOWER, _UPPER, _DIGIT = _ALNUM[:26], _ALNUM[:26].upper(), _ALNUM[26:]


def _draw(seed, url: str):
    """pick(n) -> a number below n: a small fixed generator when seed is given (the same in the JavaScript package),
    the system's random source otherwise."""
    if seed is None:
        import secrets
        return secrets.randbelow
    state = [zlib.crc32(f"{seed}\n{url}".encode("utf-8", "surrogatepass"))]

    def pick(n: int) -> int:
        state[0] = (state[0] * 1103515245 + 12345) & 0xFFFFFFFF
        return (state[0] >> 16) % n
    return pick


def _made_up(segment: str, pick) -> str:
    """A random path segment shaped like `segment`: letters for letters, digits for digits, - and _ kept, the same
    extension; 16 random letters and digits when the name has fewer than 12 of them."""
    dot = segment.rfind(".")
    ext = segment[dot:] if dot > 0 and 1 <= len(segment) - dot - 1 <= 5 and all(
        c in _ALNUM or c in _UPPER for c in segment[dot + 1:]) else ""
    stem = segment[:len(segment) - len(ext)]
    if sum(c in _ALNUM or c in _UPPER for c in stem) < 12:
        return "".join(_ALNUM[pick(36)] for _ in range(16)) + ext
    out = []
    for c in stem[:64]:
        if c in "-_":
            out.append(c)
        elif c in _DIGIT:
            out.append(_DIGIT[pick(10)])
        elif c in _UPPER:
            out.append(_UPPER[pick(26)])
        else:
            out.append(_LOWER[pick(26)])
    return "".join(out) + ext


class SiteMemory:
    """Pages already judged "ok", per site; check_page here also asks whether a deep address shows one of them."""

    def __init__(self, per_host: int = PER_HOST) -> None:
        """per_host: how many page records to keep for each site (the oldest go first); a whole number of at least 1,
        otherwise ValueError."""
        if isinstance(per_host, bool) or not isinstance(per_host, int) or per_host < 1:
            raise ValueError("per_host must be at least 1")
        self.per_host = per_host
        self.hosts: Dict[str, "OrderedDict[str, dict]"] = {}
        # host -> {"honest": bool, "p": [probe paths, lower-case], "f": [records], "to": [[host, key] redirect targets]}
        self.probes: Dict[str, dict] = {}
        # host -> {probe path: anchor key}: which page each probe_url address was made next to (not saved)
        self.pending: Dict[str, "OrderedDict[str, str]"] = {}
        # "host path" -> {"full": answered with items once, "run": request keys of the empty answers since} (not saved)
        self.endpoints: "OrderedDict[str, dict]" = OrderedDict()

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
        """High for a probe match or a near-exact copy of the home page with its title, medium otherwise."""
        if signal.id == "probe-not-found":
            return "high"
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
            signal = self._probe_signal(url, final_url, None) if self.probes else None
            return result if signal is None else self._judge(result, signal, None, None)
        host, record, grams, deep = made
        if self.probes:
            self._void(url, final_url, made)
        signal = self._probe_signal(url, final_url, made) if self.probes else None
        if signal is None and deep:
            signal = self._match(host, record, grams)
        if signal is None and learn and not (self.probes and self._is_probe(url)):
            self.learn(host, record)
        return self._judge(result, signal, record, host)

    # --- probe: the site's own answer to an address that cannot exist ---

    def probe_url(self, url, seed=None) -> str:
        """A made-up sibling of url: same scheme, host and directory, the last path segment replaced by a random one
        of similar shape (same extension), no query. seed (a number or text): the same address every time (tests);
        without it a random one. ValueError when url cannot be read as an address with a scheme and a host."""
        url = url.decode("utf-8", "replace") if isinstance(url, (bytes, bytearray)) else url  # bytes read as JS does
        parts = _parts(str(url)) if url else None
        split = urlsplit(str(url)) if parts else None
        if not parts or not parts[0] or not split.scheme or not split.netloc:
            raise ValueError(f"not an address with a scheme and a host: {(str(url) if url else '')[:80]!r}")
        path = split.path or "/"
        cut = path.rfind("/") + 1
        made = f"{split.scheme}://{split.netloc}{path[:cut]}{_made_up(path[cut:], _draw(seed, str(url)))}"
        probe = _parts(made)
        if probe is not None and probe[0] == parts[0]:  # remembered so register_probe knows the anchor page
            waiting = self.pending.setdefault(parts[0], OrderedDict())
            waiting.pop(probe[1].rstrip("/"), None)
            waiting[probe[1].rstrip("/")] = parts[1].rstrip("/")  # the anchor's own path, not folded with siblings
            while len(waiting) > PENDING:
                waiting.popitem(last=False)
        return made

    def register_probe(self, url, status=None, body=None, headers=None, final_url=None, anchor=None) -> dict:
        """Remember what the site answered to a made-up address (from probe_url): {"host", "kind"} with kind
        "honest" (404/410), "redirect" (ended on another address: that target is kept), "soft" (2xx with a page: its
        fingerprint is kept), "same-as-page" (2xx with the very page the address was made next to, already checked
        here: nothing kept, that site cannot be probed there) or "unknown" (anything else, or too little text to tell).
        ValueError for an unreadable url. anchor: the address the probe was made next to (default: the one given to
        probe_url on this memory); a soft fingerprint is dropped later when that page turns out to be the same.
        The probe address is never learned as a page; at most PROBES answers of each sort are kept per host.
        status is read as check_page reads it ("404", 404.0; out of range or unreadable = no status)."""
        url, final_url, anchor = (v.decode("utf-8", "replace") if isinstance(v, (bytes, bytearray)) else v
                                  for v in (url, final_url, anchor))
        status = _status(status)
        asked = _parts(str(url)) if url else None
        if not asked or not asked[0]:
            raise ValueError(f"not an address with a host: {(str(url) if url else '')[:80]!r}")
        host, key = asked[0], _key(asked[1])
        entry = self.probes.setdefault(host, {"honest": False, "p": [], "f": [], "to": []})
        _keep(entry["p"], asked[1].rstrip("/"))  # as written (lower-case): a folded key could be the home page's
        near = self.pending.get(host, {}).pop(asked[1].rstrip("/"), None)
        given = _parts(str(anchor)) if anchor else None
        if given is not None:
            near = given[1].rstrip("/") if given[0] == host else None
        kind = "unknown"
        at = _joined(url, final_url) if final_url else None
        if status in (404, 410):
            kind = "honest"
            entry["honest"] = True
        elif at is not None and at[0] and (at[0], _key(at[1])) != (host, key):
            kind = "redirect"
            _keep(entry["to"], [at[0], _key(at[1])])
        elif body is not None and (status is None or 200 <= status <= 299):
            result, reader = _core(body, str(url), None, {"status": status, "headers": headers})
            made = self._record(body, result, str(url), None, headers, reader)
            if made is not None and made[1]["n"] >= MIN_TEXT and made[2] >= MIN_SHINGLES:
                # A record is the anchor's only when folding its path merges it with no sibling (no page number etc.).
                page = self.hosts.get(host, {}).get(near) if near is not None and _key(near) == near else None
                if page is not None and _same(page, made[1]) >= 0:
                    kind = "same-as-page"  # the site ignored the made-up segment: its answer is a real page
                else:
                    kind = "soft"
                    _keep(entry["f"], made[1] if near is None else {**made[1], "a": near})
        return {"host": host, "kind": kind}

    def _void(self, url, final_url, made) -> None:
        """Drop the stored "not found" fingerprints made next to this page that this page matches: the site answered
        the made-up address with this real page, so that fingerprint is never used again."""
        entry = self.probes.get(made[0])
        if not entry or not any("a" in p for p in entry["f"]):
            return
        keys = set()
        for address in (url, final_url):
            at = _parts(str(address)) if address else None
            if at is not None and at[0] == made[0]:
                keys.add(at[1].rstrip("/"))
        entry["f"] = [p for p in entry["f"] if not (p.get("a") in keys and _same(p, made[1]) >= 0)]

    def _is_probe(self, url) -> bool:
        """Whether url is an address registered as a probe."""
        asked = _parts(str(url)) if url else None
        entry = self.probes.get(asked[0]) if asked else None
        return bool(entry) and asked[1].rstrip("/") in entry["p"]

    def _probe_signal(self, url, final_url, made) -> Optional[Signal]:
        """probe-not-found when the page is the site's stored "not found" page, or ended on the address the probe was
        sent to while another one was asked; None otherwise."""
        asked = _parts(str(url)) if url else None
        entry = self.probes.get(asked[0] if asked and asked[0] else (made[0] if made else ""))
        if not entry:
            return None
        # Never for the page asked for at a stored target (by url, or by final_url when no url says otherwise): that
        # address is the page's own, only another address ending there is the site's "not found" answer.
        owner = asked if asked and asked[0] else (_parts(str(final_url)) if final_url and not url else None)
        if owner is not None and owner[0] and entry["to"] and [owner[0], _key(owner[1])] in entry["to"]:
            return None
        # Never for a home address: a site that sends every address (its home page too) to one place has moved or
        # sits behind a gate; that place is not its "not found" answer.
        if asked and final_url and entry["to"] and not (_HOME_PATH.match(asked[1]) or _key(asked[1]) == ""):
            at = _joined(url, final_url)
            if at is not None and at[0]:
                target = [at[0], _key(at[1])]
                if target != [asked[0], _key(asked[1])] and target in entry["to"]:
                    return Signal("probe-not-found", "soft_404", f"ended on {_where(target, asked[0])}, where the "
                                  "site sends an address that cannot exist")
        if made is None or not made[3] or not entry["f"]:
            return None
        _, record, grams, _ = made
        if record["n"] < MIN_TEXT or grams < MIN_SHINGLES:
            return None
        for probe in reversed(entry["f"]):
            apart = _same(probe, record)
            if apart >= 0:
                return Signal("probe-not-found", "soft_404", f"the page is the site's answer to the made-up address "
                              f"/{probe['k'].lstrip('/')} ({apart} of 64 bits apart)")
        return None

    def check_response(self, resp, body=None, **options) -> PageResult:
        """check_page with the site's memory for an HTTP client's response: the same reading as
        falseok.check_response (body, status, headers, url, final_url), the same options (learn= included)."""
        from .adapters import json_error, response_values
        html, kw = response_values(resp, body, **options)
        kw = {k: list(v) if hasattr(v, "__next__") else v for k, v in kw.items()}
        return json_error(self.check_page(html, **kw), html, kw)

    def check_api(self, body, *, url=None, request=None, **options) -> PageResult:
        """falseok.check_api with the endpoint's memory: same arguments (url is needed for the memory), plus request,
        what tells this request apart from others at the same address (a POST or GraphQL body, as text; default: the
        url's path and query). After the endpoint (host + path) answered with items, EMPTY_RUN different requests in a
        row answered with no items make that answer, and every next empty one, empty_shell with low confidence,
        action "retry", signal api-empty-run. Answers with an error verdict are judged as usual and not counted."""
        from .api import _checked, _collection_state, _quiet_empty
        seen = {}
        result = _checked(body, seen, url=url, **options)
        url, request = (v.decode("utf-8", "replace") if isinstance(v, (bytes, bytearray)) else v for v in (url, request))
        at = _parts(str(url)) if url else None
        if (at is None or not at[0] or "data" not in seen or result.content_kind != "data"
                or result.verdict not in ("ok", "empty_shell", "missing_content")):
            return result
        path = at[1].rstrip("/") or "/"
        name = f"{at[0]} {path}"
        point = self.endpoints.pop(name, None) or {"full": False, "run": []}
        self.endpoints[name] = point
        while len(self.endpoints) > ENDPOINTS:
            self.endpoints.popitem(last=False)
        state = _collection_state(seen["data"])
        if state != "empty":
            point["full"] |= state == "populated"
            point["run"] = []
            return result
        if isinstance(request, (dict, list)):
            try:
                request = json.dumps(request, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            except (TypeError, ValueError, RecursionError):
                request = str(request)  # retain support for non-JSON request descriptors
        key = str(request) if request is not None else at[4] + (f"?{at[3]}" if at[3] else "")
        if len(key) > 256:  # a big POST body is kept as a hash, so 1,000 endpoints stay small
            key = blake2b(key.encode("utf-8", "surrogatepass"), digest_size=16).hexdigest()
        if key not in point["run"]:
            point["run"].append(key)
            del point["run"][:-EMPTY_RUN]
        if not point["full"] or len(point["run"]) < EMPTY_RUN:
            return result
        return _quiet_empty(result, Signal("api-empty-run", "empty_shell", f"{EMPTY_RUN}+ different requests in a row "
                                           f"came back empty from {path}, which answered with items before"))

    def to_dict(self) -> dict:
        """The memory as plain JSON-ready data."""
        out = {"version": 1, "per_host": self.per_host,
               "hosts": {h: list(s.values()) for h, s in sorted(self.hosts.items())}}
        if self.probes:  # only when used: a memory without probes is saved exactly as by 0.5
            out["probes"] = {h: {"honest": e["honest"], "p": list(e["p"]), "f": list(e["f"]), "to": list(e["to"])}
                             for h, e in sorted(self.probes.items())}
        return out

    def save(self, path) -> None:
        """Write the memory to a JSON file."""
        import secrets
        try:
            mode = stat.S_IMODE(os.stat(path).st_mode)
        except FileNotFoundError:
            mode = None
        tmp = os.path.join(os.path.dirname(os.path.abspath(path)), ".falseok-" + secrets.token_hex(12))
        # For a new file let the OS apply the umask. Keep replacements private until complete.
        fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666 if mode is None else 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.to_dict(), f, separators=(",", ":"))
            if mode is not None:
                os.chmod(tmp, mode)
            os.replace(tmp, path)
        except BaseException:
            os.unlink(tmp)
            raise

    @classmethod
    def from_dict(cls, data: dict) -> "SiteMemory":
        """A memory rebuilt from to_dict's data (unknown fields ignored)."""
        try:
            if type(data.get("version")) is not int or data["version"] != 1:
                raise ValueError("expected version 1")
            mem = cls(data["per_host"])
            for host, records in data["hosts"].items():
                if not isinstance(records, list):
                    raise ValueError("expected record list")
                for r in records:
                    if not (isinstance(r["k"], str) and isinstance(r["r"], bool)
                            and all(type(r[k]) is int for k in "nht")):
                        raise ValueError("invalid record")
                    mem.learn(host, {k: r[k] for k in "krnht"})
            if data.get("probes") is not None:
                mem.probes = _probes_from(data["probes"])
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


def _keep(items: list, item) -> None:
    """Add item to a bounded list (moved to the end when already there), dropping the oldest past PROBES."""
    if item in items:
        items.remove(item)
    items.append(item)
    del items[:-PROBES]


def _joined(url, final_url) -> Optional[tuple]:
    """_parts of final_url read against url, or None when it cannot be read."""
    try:
        return _parts(urljoin(str(url), str(final_url)))
    except ValueError:
        return None


def _where(target: list, host: str) -> str:
    """A stored [host, key] address as a reason shows it: the path, with the host when it is another one."""
    return (f"//{target[0]}" if target[0] != host else "") + "/" + target[1].lstrip("/")


def _probes_from(data) -> dict:
    """The "probes" part of a saved memory, checked strictly (it was written by falseok); ValueError otherwise."""
    def whole(v):
        return isinstance(v, int) and not isinstance(v, bool)

    def bad():
        return ValueError("bad probes")
    if not isinstance(data, dict):
        raise bad()
    found = {}
    for host, e in data.items():
        if not isinstance(e, dict) or not isinstance(e.get("honest", False), bool):
            raise bad()
        p, f, to = e.get("p", []), e.get("f", []), e.get("to", [])
        if not (isinstance(p, list) and isinstance(f, list) and isinstance(to, list)):
            raise bad()
        if not all(isinstance(k, str) for k in p):
            raise bad()
        if not all(isinstance(t, list) and len(t) == 2 and all(isinstance(x, str) for x in t) for t in to):
            raise bad()
        records = []
        for r in f:
            if not (isinstance(r, dict) and isinstance(r.get("k"), str) and isinstance(r.get("r"), bool)
                    and all(whole(r.get(x)) for x in "nht")):
                raise bad()
            if "a" in r and not isinstance(r["a"], str):
                raise bad()
            records.append({"k": r["k"], "r": r["r"], "n": r["n"], "h": r["h"], "t": r["t"],
                            **({"a": r["a"]} if "a" in r else {})})
        found[host] = {"honest": e.get("honest", False), "p": p[-PROBES:], "f": records[-PROBES:], "to": to[-PROBES:]}
    return found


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
        if made is not None and mem.probes:
            mem._void(url, final_url, made)
        if made is not None and not (mem.probes and mem._is_probe(url)):
            mem.learn(made[0], made[1])
        done.append((result, made, url, final_url))
    out = []
    for result, made, url, final_url in done:
        signal = mem._probe_signal(url, final_url, made) if mem.probes and result.verdict == "ok" else None
        if made is None:
            out.append(result if signal is None else mem._judge(result, signal, None, None))
            continue
        host, record, grams, deep = made
        if signal is None and deep:
            signal = mem._match(host, record, grams)
        out.append(mem._judge(result, signal, record, host))
    return out
