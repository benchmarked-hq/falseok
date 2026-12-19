"""Check many pages at once, on every CPU core."""
from __future__ import annotations

import itertools
import multiprocessing
import os
import threading
from concurrent.futures import ProcessPoolExecutor
from typing import List

from .page import PageResult, check_page

_COMMON: dict = {}
# Items of the batches running now, by batch number. Workers started by fork inherit this dict, so they read their
# pages from memory and only item numbers travel to them (pickling every page through a pipe cost more than checking it).
_SHARED: dict = {}
_ITEMS: list = []
_NEXT = itertools.count()
_LOCK = threading.Lock()


def _start(common: dict, batch=None) -> None:
    """Worker start-up: keep the shared keyword arguments (signatures included) once, not once per page; with a batch
    number (fork only), also the batch's items inherited from the parent."""
    _COMMON.clear()
    _COMMON.update(common)
    _ITEMS[:] = _SHARED.get(batch, ()) if batch is not None else ()
    _SHARED.clear()  # the other batches' pages are not this worker's business


def _work_at(index: int) -> PageResult:
    """What a fork-started worker runs for one item, given by its number in the inherited batch."""
    return _one(_ITEMS[index], _COMMON)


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
    jobs: worker processes; None means os.cpu_count(), but at most one per 8 items (fewer than 16 items: no pool);
        0 uses all available cores and 1 runs a plain loop in this process, no pool. With the fork start method (Linux before Python 3.14) the
        workers read the items they inherited and only item numbers are sent to them; otherwise items are pickled.
    common: check_page keyword arguments applied to every page (signatures=, min_text=, status=, ...).
    Each result equals what check_page gives for that page. A result's lazy text length and script count are
    resolved in the worker before it travels back (PageResult.__getstate__ does this when it is pickled).
    """
    items = list(items)
    if type(jobs) is int and jobs == 0:
        jobs = os.cpu_count() or 1
    if jobs is None:  # starting a worker costs about as much as checking a few pages: at least 8 items per worker
        jobs = max(1, min(os.cpu_count() or 1, len(items) // 8))
    if not isinstance(jobs, int) or jobs < 1:
        raise ValueError(f"jobs must be a whole number of 0 or more, got {jobs!r}")
    jobs = min(jobs, len(items))
    if jobs <= 1:
        return [_one(i, common) for i in items]
    chunk = max(1, min(64, len(items) // (jobs * 4)))
    context = multiprocessing.get_context()  # the default one, as before; only its start method is looked at
    if context.get_start_method() != "fork":  # spawn / forkserver: the pages are pickled to the workers
        with ProcessPoolExecutor(max_workers=jobs, initializer=_start, initargs=(common,)) as pool:
            return list(pool.map(_work, items, chunksize=chunk))
    with _LOCK:
        batch = next(_NEXT)
    _SHARED[batch] = items
    try:  # with fork every worker is started at the first submit, from this thread, while the batch is in _SHARED
        with ProcessPoolExecutor(max_workers=jobs, mp_context=context, initializer=_start,
                                 initargs=(common, batch)) as pool:
            return list(pool.map(_work_at, range(len(items)), chunksize=chunk))
    finally:
        _SHARED.pop(batch, None)
