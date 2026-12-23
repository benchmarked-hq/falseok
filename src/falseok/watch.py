"""`falseok run`: start a scraper as it is, judge every response it gets, and tie its rows to the pages that were not real.

The command runs with a small hook in each of its Python and Node processes (hooks/): the hook copies every response to
a file, this process reads and judges the files while the command runs.
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import tempfile
import time
from collections import Counter
from typing import List, Optional

from .adapters import json_error
from .data import _empty, load_rows
from .page import _parts, _squash, check_page

HOOKS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hooks")
SHOWN = 5  # addresses and rows printed; the file written with -o has them all
KEEP_EACH, KEEP_BYTES = 5, 1_000_000  # --keep: pages per site and verdict, bytes per page


def _place(address) -> Optional[str]:
    """An address as rows and responses are matched: without scheme, "www.", fragment and closing slash."""
    if not isinstance(address, str) or not address[:8].lower().startswith(("http://", "https://")):
        return None
    parts = _parts(address.strip())
    return parts[0] + parts[4].rstrip("/") + ("?" + parts[3] if parts[3] else "") if parts and parts[0] else None


def _who(verdict: str, vendor: Optional[str]) -> str:
    return verdict + (f" [{vendor}]" if vendor else "")


def _strings(value, depth=0):
    """Every text in a row, nested ones included."""
    if isinstance(value, str):
        yield value
    elif depth < 4 and isinstance(value, (dict, list)):
        for v in value.values() if isinstance(value, dict) else value:
            yield from _strings(v, depth + 1)


class Watch:
    """The responses of one run, judged as they come."""

    def __init__(self, signatures=None, disable_ids=None, allow_categories=None, keep: bool = False,
                 folder: Optional[str] = None) -> None:
        self.options = dict(signatures=signatures, disable_ids=disable_ids, allow_categories=allow_categories)
        self.checked = self.unread = 0
        self.sites = {}  # host -> its counts; "false": not the page although the status said success
        self.last = {}  # request -> its last answer: a page that came back good on a second try is good
        self.titles = set()  # titles of the good pages
        self.entries = [] if keep else None
        self.start = time.time()
        self.folder, self.kept = folder, Counter()
        if folder:
            os.makedirs(folder, exist_ok=True)

    def read(self, box: str) -> None:
        """Judge the files that are ready in box, oldest first, and delete them."""
        for name in sorted(n for n in os.listdir(box) if n.endswith(".rsp")):
            path = os.path.join(box, name)
            with open(path, "rb") as f:
                head, body = f.readline(), f.read()
            os.unlink(path)
            meta = json.loads(head)
            if "unread" in meta:
                self.unread += meta["unread"]
                continue
            try:
                self.add(meta, body, int(name.split("-")[0]) / 1000)
            except Exception:  # one body that cannot be judged must not cost the scraper its run
                self.unread += 1

    def add(self, meta: dict, body: bytes, at: float) -> None:
        kw = {k: meta[k] for k in ("status", "headers", "url", "final_url")}
        kw["headers"] = [tuple(h) for h in kw["headers"]]
        kw.update({k: v for k, v in self.options.items() if v is not None})
        kind = next((v for k, v in kw["headers"] if k.lower() == "content-type"), "html").lower()
        if meta["method"] != "GET" or "html" not in kind:
            kw["min_text"] = 0  # a robots.txt, a token or the reply to a POST may be short: only pages must hold text
        if meta["client"] == "playwright":  # the document as sent: an app page is still empty before its scripts run
            kw["allow_categories"] = {*(kw.get("allow_categories") or ()), "empty_shell"}
        r = json_error(check_page(body, **kw), body, kw)
        false = not r.ok and meta["status"] < 400
        self.checked += 1
        host = (_parts(meta["url"]) or [""])[0]
        site = self.sites.setdefault(host, {"responses": 0, "errors": 0, "false": 0, "kinds": Counter(), "first": None})
        site["responses"] += 1
        site["errors"] += not r.ok and not false
        if false:
            site["false"] += 1
            site["kinds"][_who(r.verdict, r.vendor)] += 1
            site["first"] = site["first"] or {"response": site["responses"],
                                              "seconds": round(max(0.0, at - self.start), 1)}
        if r.ok:
            self.titles.add(r.title)
        elif self.folder and body:
            self.save(meta, body, r, host, at)
        same = meta["method"], meta["url"], meta["sent"] if meta["method"] != "GET" else None
        if meta["method"] != "GET" and meta["sent"] is None:
            same += (self.checked,)  # nothing tells two such requests apart: neither is a second try
        self.last.pop(same, None)
        self.last[same] = {"url": meta["url"], "final_url": meta["final_url"], "status": meta["status"], "ok": r.ok,
                           "verdict": r.verdict, "vendor": r.vendor, "reason": r.reason, "title": r.title}
        if self.entries is not None:
            self.entries.append({"file": meta["url"], "url": meta["url"], "final_url": meta["final_url"],
                                 "method": meta["method"], "status": meta["status"], "client": meta["client"],
                                 **r.to_dict()})

    def save(self, meta: dict, body: bytes, r, host: str, at: float) -> None:
        """Keep a page that was not real as it came, and one line in kept.jsonl that says why. No headers: they may
        hold cookies."""
        if self.kept[host, r.verdict] >= KEEP_EACH:
            return
        self.kept[host, r.verdict] += 1
        name = f"{time.strftime('%Y%m%d-%H%M%S', time.localtime(at))}-{self.checked:05}-{r.verdict}-"
        name += re.sub(r"[^\w.-]", "_", host)[:60]
        for n in range(1, 1000):  # another run may be writing to the same folder
            file = name + (f"-{n}" if n > 1 else "") + ".html"
            try:
                with open(os.path.join(self.folder, file), "xb") as f:
                    f.write(body[:KEEP_BYTES])
                break
            except FileExistsError:
                pass
        with open(os.path.join(self.folder, "kept.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"file": file, "url": meta["url"], "final_url": meta["final_url"],
                                "status": meta["status"], "verdict": r.verdict, "vendor": r.vendor, "reason": r.reason,
                                "confidence": r.confidence}, ensure_ascii=False) + "\n")

    def lost(self) -> List[dict]:
        """The addresses whose last answer was not the page although its status said success."""
        return [p for p in self.last.values() if not p["ok"] and p["status"] < 400]

    def rows(self, rows: List[dict]) -> List[dict]:
        """The rows that came from a page that was not real: they carry its address, or its title as a value."""
        pages, titles = {}, {}
        for p in self.last.values():
            if not p["ok"]:
                for address in (p["url"], p["final_url"]):
                    pages.setdefault(_place(address), p)
                if p["title"] and p["title"] not in self.titles:
                    titles.setdefault(p["title"], p)
        for p in self.last.values():  # an address that also gave a real page accuses nobody
            if p["ok"]:
                for address in (p["url"], p["final_url"]):
                    pages.pop(_place(address), None)
        pages.pop(None, None)
        out = []
        for n, row in enumerate(rows, 1):
            texts = list(_strings(row))
            page, by = next((pages[a] for a in map(_place, texts) if a in pages), None), "address"
            if page is None:
                page, by = next((titles[t] for t in map(_squash, texts) if t in titles), None), "title"
            if page is not None:
                out.append({"row": n, "by": by, "url": page["url"], "verdict": page["verdict"],
                            "vendor": page["vendor"], "status": page["status"]})
        hit = {r["row"] for r in out}
        clean = [r for n, r in enumerate(rows, 1) if n not in hit]
        filled = Counter(k for r in clean for k, v in r.items() if not _empty(v))
        for r in out:  # what the rest of the rows have and this one lacks
            r["empty"] = [k for k, n in filled.items() if n >= 0.8 * len(clean) and _empty(rows[r["row"] - 1].get(k))]
        return out


def start(command: List[str], box: str) -> subprocess.Popen:
    """The command with the hooks in its environment; everything else (input, output, folder) is the caller's."""
    env = dict(os.environ, FALSEOK_RUN_DIR=box)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [HOOKS, env.get("PYTHONPATH")]))
    node = os.path.join(HOOKS, "node.cjs").replace("\\", "\\\\").replace('"', '\\"')
    env["NODE_OPTIONS"] = f'{env.get("NODE_OPTIONS", "")} --require "{node}"'.strip()
    from shutil import which
    return subprocess.Popen([which(command[0]) or command[0], *command[1:]], env=env)


def follow(command: List[str], watch: Watch) -> int:
    """Run the command to its end, judging as it goes; its exit code (128 + the signal when one ended it)."""
    with tempfile.TemporaryDirectory(prefix="falseok-", ignore_cleanup_errors=True) as box:
        child = start(command, box)
        if hasattr(os, "nice"):
            os.nice(10)  # on a busy machine the scraper goes first
        # Ctrl+C reaches the command by itself; a polite kill is passed on. Either way the report is still written.
        before = {signal.SIGINT: signal.signal(signal.SIGINT, lambda *_: None),
                  signal.SIGTERM: signal.signal(signal.SIGTERM, lambda *_: child.terminate())}
        try:
            code = None
            while code is None:
                try:
                    code = child.wait(0.2)
                except subprocess.TimeoutExpired:
                    pass
                watch.read(box)
        finally:
            for which, handler in before.items():
                signal.signal(which, handler)
    return 128 - code if code < 0 else code


def written_rows(path: str, since: float) -> List[dict]:
    """The rows of the file (or folder of JSON files) the command wrote; ValueError when it is older than the run."""
    if not os.path.exists(path):
        raise ValueError(f"{path}: the command did not write it")
    folder = os.path.isdir(path)  # one JSON file per row, as crawlers that keep a dataset folder write them
    files = [os.path.join(path, n) for n in sorted(os.listdir(path)) if n.endswith(".json") and n[0].isalnum()] \
        if folder else [path]
    if not files or max(map(os.path.getmtime, files)) < since - 2:  # 2 s: some disks round the time
        raise ValueError(f"{path}: not written by this run")
    if not folder:
        return load_rows(path)
    rows = []
    for name in files:
        with open(name, "rb") as f:
            row = json.load(f)
        rows += [r for r in (row if isinstance(row, list) else [row]) if isinstance(r, dict)]
    return rows


def _count(n: int, one: str, many: Optional[str] = None) -> str:
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def _more(n: int) -> List[str]:
    return [f"    ... and {n - SHOWN:,} more (-o FILE has them all)"] if n > SHOWN else []


def lines(watch: Watch, rows: Optional[List[dict]] = None, total: int = 0, data: Optional[str] = None) -> List[str]:
    """The report `falseok run` prints when the command has ended."""
    unread = [f"  {_count(watch.unread, 'more response')} could not be checked (not read to the end by the scraper)"] \
        if watch.unread else []
    if not watch.checked:
        return ["falseok run: no response seen. It follows the HTTP clients of Python and Node and Playwright, not other "
                "languages or a container"] + unread
    lost = watch.lost()
    false = sum(s["false"] for s in watch.sites.values())
    out = [f"falseok run: {_count(watch.checked, 'response')} from {_count(len(watch.sites), 'site')}, "
           + (f"{false:,} not the page although the status said OK" if false else "none a false OK")]
    order = sorted(watch.sites.items(), key=lambda x: (-x[1]["false"], -x[1]["errors"], -x[1]["responses"], x[0]))
    for host, s in order[:SHOWN]:
        said = []
        if s["false"]:
            kinds = ", ".join(f"{n:,} {k}" for k, n in s["kinds"].most_common(4))
            said.append(f"{s['false']:,} false OK ({kinds}), the first at response "
                        f"{s['first']['response']:,}, {s['first']['seconds']:.1f} s into the run")
        if s["errors"]:
            said.append(f"{s['errors']:,} with an error status")
        out.append(f"  {host}: {_count(s['responses'], 'response')}, {'; '.join(said) or 'all real'}")
    out += _more(len(order)) + unread
    if watch.kept:
        out.append(f"  {_count(sum(watch.kept.values()), 'page')} kept in {watch.folder} (kept.jsonl says why)")
    if lost:
        out.append(f"  {_count(len(lost), 'address', 'addresses')} never gave the page:")
        out += [f"    {p['url']}  {_who(p['verdict'], p['vendor'])}" for p in lost[:SHOWN]] + _more(len(lost))
    if rows is not None:
        out.append(f"{data}: {len(rows):,} of {_count(total, 'row')} came from a page that was not real")
        for r in rows[:SHOWN]:
            empty = f"; empty here: {', '.join(r['empty'][:6])}" if r["empty"] else ""
            how = "" if r["by"] == "address" else " (its title is in the row)"
            out.append(f"    row {r['row']}: {r['url']}  {_who(r['verdict'], r['vendor'])}{how}{empty}")
        out += _more(len(rows))
    return out
