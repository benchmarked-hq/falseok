"""Run brake: count ok and not-ok pages per site while a run goes, and say when too many of the recent ones fail.

It only measures. What to do when a site trips it (pause, look at the pages, stop the run) is the caller's call.
"""
from __future__ import annotations

import numbers
from collections import Counter, OrderedDict, deque
from typing import List, Optional, Tuple

from .page import _parts

MAX_HOSTS = 10_000  # sites followed at once; past that the one not seen for the longest time is dropped
MAX_WINDOW = 1_000_000  # largest window and min_pages accepted


def _whole(value, name: str, least: int) -> int:
    """value as an int when it is a whole number from `least` to MAX_WINDOW (50.0 reads as 50: JavaScript cannot tell
    them apart), else ValueError."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, numbers.Integral) or not least <= value <= MAX_WINDOW:
        raise ValueError(f"{name} must be a whole number from {least} to {MAX_WINDOW:,}")
    return int(value)


def _rate(value) -> float:
    """A fail rate limit: a number (not bool, not NaN), else TypeError."""
    if isinstance(value, bool) or not isinstance(value, numbers.Real) or value != value:
        raise TypeError("max_fail_rate must be a number")
    return value


def _ok(result) -> bool:
    """Whether a result (PageResult, or a dict such as one item of `falseok page --json`) is ok."""
    if isinstance(result, dict):
        return bool(result["ok"]) if "ok" in result else result.get("verdict") == "ok"
    ok = getattr(result, "ok", None)
    return bool(ok) if ok is not None else getattr(result, "verdict", None) == "ok"


def _host_of(result, url) -> Optional[str]:
    """The site of a page: from url, else from the result's own url / final_url when it carries one; None otherwise."""
    for address in (url, *((result.get("final_url"), result.get("url")) if isinstance(result, dict) else
                            (getattr(result, "final_url", None), getattr(result, "url", None)))):
        if address:
            if isinstance(address, (bytes, bytearray)):  # read as probe_url reads bytes (and as JavaScript does)
                address = address.decode("utf-8", "replace")
            parts = _parts(str(address))
            if parts and parts[0]:
                return parts[0]
    return None


class RunStats:
    """Ok / not-ok counts for a run: totals, and per site over the last `window` pages.

    add() costs O(1); memory stays bounded (window entries per site, at most MAX_HOSTS sites).
    """

    def __init__(self, window: int = 50, min_pages: int = 20) -> None:
        """window: recent pages kept per site; min_pages: pages a site needs in its window before tripped() judges it."""
        self.window = _whole(window, "window", 1)
        self.min_pages = _whole(min_pages, "min_pages", 1)
        self.pages = 0
        self.not_ok = self.recovered = self.high_confidence = 0
        self.verdicts, self.kinds = Counter(), Counter()
        self._pending = {}
        self._hosts: "OrderedDict[str, list]" = OrderedDict()  # host -> [deque of 0/1 (1 = not ok), not-ok count]

    def add(self, result, url=None, *, kind=None, request_id=None) -> None:
        """Count a final result, or defer attempts with an explicit ID until finalize()."""
        if request_id is not None:
            previous = self._pending.get(request_id)
            if previous:
                url = url or previous[1]
                kind = kind or previous[2]
            self._pending[request_id] = (result, url, kind, not _ok(result) or bool(previous and previous[3]))
            return
        bad = int(not _ok(result))
        fields = result if isinstance(result, dict) else vars(result) if hasattr(result, "__dict__") else {}
        self.verdicts[fields.get("verdict") or ("error" if bad else "ok")] += 1
        self.high_confidence += fields.get("confidence") == "high"
        self.kinds[kind or fields.get("kind") or "default"] += 1
        self.pages += 1
        self.not_ok += bad
        host = _host_of(result, url)
        if host is None:
            return
        entry = self._hosts.get(host)
        if entry is None:
            entry = self._hosts[host] = [deque(), 0]
            if len(self._hosts) > MAX_HOSTS:
                self._hosts.popitem(last=False)
        else:
            self._hosts.move_to_end(host)
        recent = entry[0]
        if len(recent) == self.window:
            entry[1] -= recent.popleft()
        recent.append(bad)
        entry[1] += bad

    def finalize(self, request_id, result=None):
        """Count one completed request, using the last attempt if no final result was supplied."""
        try:
            last, url, kind, failed = self._pending.pop(request_id)
        except KeyError:
            raise ValueError(f"unknown request ID: {request_id}") from None
        final = last if result is None else result
        self.add(final, url, kind=kind)
        self.recovered += failed and _ok(final)
        return final

    def summary(self):
        return {**self.to_dict(), "recovered": self.recovered, "pending": len(self._pending),
                "verdicts": dict(self.verdicts), "kinds": dict(self.kinds)}

    def eligible(self):
        return any(len(entry[0]) >= self.min_pages for entry in self._hosts.values())

    def rate(self, host: Optional[str] = None) -> float:
        """Share of not-ok pages: of the whole run (host None), or of the site's recent window; 0.0 with no pages."""
        if host is None:
            return self.not_ok / self.pages if self.pages else 0.0
        entry = self._hosts.get(host)
        return entry[1] / len(entry[0]) if entry and entry[0] else 0.0

    def hosts(self) -> List[str]:
        """The sites followed, the least recently seen first."""
        return list(self._hosts)

    def tripped(self, max_fail_rate: float) -> List[Tuple[str, float, int]]:
        """(host, rate, pages in the window) for each site with at least min_pages recent pages whose share of
        not-ok pages is over max_fail_rate (a number; TypeError otherwise); the worst first."""
        max_fail_rate = _rate(max_fail_rate)
        out = [(h, e[1] / len(e[0]), len(e[0])) for h, e in self._hosts.items()
               if len(e[0]) >= self.min_pages and e[1] / len(e[0]) > max_fail_rate]
        return sorted(out, key=lambda x: (-x[1], x[0]))

    def to_dict(self) -> dict:
        """The counts as plain JSON-ready data."""
        return {"window": self.window, "min_pages": self.min_pages, "pages": self.pages, "not_ok": self.not_ok,
                "hosts": {h: {"pages": len(e[0]), "not_ok": e[1]} for h, e in self._hosts.items()}}
