"""Check many pages at once, on every CPU core."""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from typing import List

from .page import PageResult, check_page

_COMMON: dict = {}


def _start(common: dict) -> None:
    """Worker start-up: keep the shared keyword arguments (signatures included) once, not once per page."""
    _COMMON.clear()
    _COMMON.update(common)


def _one(item, common: dict) -> PageResult:
    """Check one item (html, or a dict of check_page arguments that win over the shared ones)."""
    if isinstance(item, dict):
        return check_page(**{**common, **item})
    return check_page(item, **common)


def _work(item) -> PageResult:
    """What a worker process runs for one item; the result is pickled back with its lazy fields already resolved."""
    return _one(item, _COMMON)


def check_pages(items, jobs=None, **common) -> List[PageResult]:
    """Check many pages and return a list of PageResult in the order of `items` (not a generator).

    items: an iterable of html (str or bytes) or of dicts with check_page's keyword arguments (html, status,
        headers, url, final_url, ...); a dict's values win over `common`.
    jobs: worker processes; None means os.cpu_count(); 1 runs a plain loop in this process, no pool.
    common: check_page keyword arguments applied to every page (signatures=, min_text=, status=, ...).
    Each result equals what check_page gives for that page. A result's lazy text length and script count are
    resolved in the worker before it travels back (PageResult.__getstate__ does this when it is pickled).
    """
    items = list(items)
    if jobs is None:
        jobs = os.cpu_count() or 1
    if not isinstance(jobs, int) or jobs < 1:
        raise ValueError(f"jobs must be a whole number of 1 or more, got {jobs!r}")
    jobs = min(jobs, len(items))
    if jobs <= 1:
        return [_one(i, common) for i in items]
    chunk = max(1, min(64, len(items) // (jobs * 4)))
    with ProcessPoolExecutor(max_workers=jobs, initializer=_start, initargs=(common,)) as pool:
        return list(pool.map(_work, items, chunksize=chunk))
