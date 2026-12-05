"""Command line: falseok page ... / falseok data ..."""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys

from . import __version__
from .batch import check_pages
from .data import compare, load_rows
from .page import _allowed, check_page, decode_html, load_signatures


def _page(args) -> int:
    off = {i.strip() for v in args.disable or () for i in v.split(",") if i.strip()} or None
    allow = {c.strip() for v in args.allow or () for c in v.split(",") if c.strip()} or None
    if allow:
        _allowed(allow)  # a bad name stops here, before any file is read
    sigs = load_signatures(args.signatures, extra_signatures=args.extra_signatures, disable_ids=off)
    status = args.status
    if status is not None and not 100 <= status <= 599:
        raise ValueError(f"--status must be between 100 and 599, got {status}")
    headers = None
    if args.headers:
        with open(args.headers, "rb") as f:
            headers = f.read().decode("latin-1")
        if headers.lstrip()[:1] == "{":  # a JSON object instead of raw "Name: value" lines
            try:
                headers = json.loads(headers.encode("latin-1").decode("utf-8"))
            except ValueError as e:
                raise ValueError(f"{args.headers}: starts like JSON but is not valid JSON ({e})") from None
            if not isinstance(headers, dict):
                raise ValueError(f"{args.headers}: expected a JSON object of header names and values")
    worst, out, stdin = 0, [], None
    many = len(args.files) > 1
    jobs = args.jobs
    if jobs < 0:
        raise ValueError(f"--jobs must be 0 (all cores) or more, got {jobs}")
    jobs = (os.cpu_count() or 1) if jobs == 0 else jobs
    kw = dict(status=status, signatures=sigs, headers=headers,  # bytes: the headers may name the charset
              url=args.url, final_url=args.final_url, disable_ids=off, allow_categories=allow)

    def report(path, r):
        """Count one result toward the exit code and print it (or keep it for --json)."""
        nonlocal worst
        if not r.ok:
            worst = max(worst, 1)
        if args.json:
            out.append({"file": path, **r.to_dict()})
        else:
            who = f" [{r.vendor}]" if r.vendor else ""
            wait = f", retry after {r.retry_after:g} s" if r.retry_after is not None else ""
            print(f"{path + ': ' if many else ''}{r.verdict}{who}: {r.reason} -> {r.action} "
                  f"({r.confidence} confidence{wait})", flush=True)

    pending = []  # with --jobs: (path, data, error entry) read first, checked together, reported in the same order
    for path in args.files:
        try:
            if path == "-":
                if stdin is None:
                    stdin = sys.stdin.buffer.read()
                data = stdin
            else:
                with open(path, "rb") as f:
                    data = f.read()
        except OSError as e:
            print(f"falseok: {path}: {e.strerror or e}", file=sys.stderr)
            worst = 2
            if args.json:
                entry = {"file": path, "verdict": None, "error": e.strerror or str(e)}
                if jobs == 1:
                    out.append(entry)
                else:
                    pending.append((path, None, entry))  # keeps its place among the results
            continue
        if jobs == 1:
            report(path, check_page(data, **kw))
        else:
            pending.append((path, data, None))
    if pending:
        results = iter(check_pages([d for _, d, e in pending if e is None], jobs=jobs, **kw))
        for path, _, entry in pending:
            if entry is None:
                report(path, next(results))
            else:
                out.append(entry)
    if args.json:
        print(json.dumps(out if many else out[0], indent=2, ensure_ascii=False))
    return worst


def _data(args) -> int:
    rows = load_rows(args.file)
    before = load_rows(args.vs) if args.vs else None
    r = compare(rows, before, max_drop=args.max_drop)
    if args.json:
        print(json.dumps(r.to_dict(), indent=2, ensure_ascii=False, default=str))
    else:
        head = f"{r.rows} rows" + (f" (before: {r.rows_before})" if r.rows_before is not None else "")
        print(("ok: " if r.ok else "PROBLEM: ") + head)
        for i in r.issues:
            print(f"  - {i.kind}: {i.message}")
    return 0 if r.ok else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="falseok", description="Catch the 200 OK that isn't."
    )
    p.add_argument("--version", action="version", version=f"falseok {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    pg = sub.add_parser("page", help="is this HTML page real content or a block page?")
    pg.add_argument("files", nargs="+", help="HTML files, or - for stdin")
    pg.add_argument("--status", type=int, help="the HTTP status you got")
    pg.add_argument("--headers", metavar="FILE", help="the response headers you got: a file of 'Name: value' lines "
                    "(what `curl -D FILE` saves) or a JSON object")
    pg.add_argument("--url", help="the address you asked for (applies to every file given)")
    pg.add_argument("--final-url", metavar="URL", help="the address you ended up at after redirects; may be relative "
                    "to --url (applies to every file given)")
    pg.add_argument("--signatures", help="use your own signatures JSON file")
    pg.add_argument("--extra-signatures", metavar="FILE", help="more rules on top of the signatures, same JSON format; "
                    "a rule with the id of an existing one replaces it")
    pg.add_argument("--disable", metavar="ID[,ID...]", action="append", help="ignore these signal ids (repeatable)")
    pg.add_argument("--allow", metavar="CATEGORY[,CATEGORY...]", action="append",
                    help="accept these categories, e.g. login_wall when you scrape behind a login (repeatable)")
    pg.add_argument("--jobs", type=int, default=1, metavar="N",
                    help="check this many files at once (default 1; 0 = every CPU core); the results are the same")
    pg.add_argument("--json", action="store_true")
    pg.set_defaults(fn=_page)

    dt = sub.add_parser("data", help="did this dataset silently break?")
    dt.add_argument("file", help="today's data: .json, .jsonl or .csv")
    dt.add_argument("--vs", help="the last good run, to compare against")
    dt.add_argument("--max-drop", type=float, default=0.2, help="allowed row loss (default 0.2 = 20%%)")
    dt.add_argument("--json", action="store_true")
    dt.set_defaults(fn=_data)

    args = p.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        # A Windows console cannot print every character a page title may hold: replace, never crash.
        try:
            stream.reconfigure(errors="backslashreplace")
        except (AttributeError, ValueError):
            pass
    try:
        return args.fn(args)
    except BrokenPipeError:
        # The reader went away (`falseok ... | head -1`): stop quietly, as other command-line tools do.
        try:
            sys.stdout = open(os.devnull, "w")
        except OSError:
            pass
        return 0
    except (OSError, ValueError, csv.Error) as e:
        print(f"falseok: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
