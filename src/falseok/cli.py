"""Command line: falseok run ... / page ... / api ... / data ... / report ... / badge ..."""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time

from . import __version__
from .batch import check_pages
from .data import compare, load_rows
from .page import _allowed, check_page, decode_html, load_signatures


def _status(status):
    """The --status value, refused when it is not an HTTP status."""
    if status is not None and not 100 <= status <= 599:
        raise ValueError(f"--status must be between 100 and 599, got {status}")
    return status


def _headers(path):
    """The --headers file: raw "Name: value" lines (kept as text) or a JSON object (read as a dict); None without one."""
    if not path:
        return None
    with open(path, "rb") as f:
        headers = f.read().decode("latin-1")
    if headers.lstrip()[:1] == "{":  # a JSON object instead of raw "Name: value" lines
        try:
            headers = json.loads(headers.encode("latin-1").decode("utf-8"))
        except ValueError as e:
            raise ValueError(f"{path}: starts like JSON but is not valid JSON ({e})") from None
        if not isinstance(headers, dict):
            raise ValueError(f"{path}: expected a JSON object of header names and values")
    return headers


def _urls(path) -> dict:
    """The --urls file as {file name: (url, final url or None)}.

    Two forms: a JSON object {"a.html": "https://...", "b.html": ["https://...", "https://.../final"]}, or text lines
    "a.html<TAB>https://...[<TAB>final url]" (blank lines and lines starting with # are skipped).
    """
    with open(path, encoding="utf-8-sig") as f:
        text = f.read()
    found = {}
    if text.lstrip()[:1] == "{":
        try:
            data = json.loads(text)
        except ValueError as e:
            raise ValueError(f"{path}: starts like JSON but is not valid JSON ({e})") from None
        for name, v in data.items():
            pair = [v] if isinstance(v, str) else v
            if not isinstance(pair, list) or not 1 <= len(pair) <= 2 or not all(isinstance(x, str) for x in pair):
                raise ValueError(f"{path}: {name}: expected an address or [address, final address]")
            found[name] = (pair[0], pair[1] if len(pair) > 1 else None)
        return found
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.rstrip("\r\n").split("\t")
        if len(parts) not in (2, 3) or not parts[0] or not parts[1]:
            raise ValueError(f"{path}, line {n}: expected file name<TAB>address[<TAB>final address]")
        found[parts[0]] = (parts[1], parts[2] if len(parts) > 2 and parts[2] else None)
    return found


def _memory(path):
    """The site memory saved at path, or a new empty one when the file does not exist yet."""
    from .memory import SiteMemory
    if not os.path.exists(path):
        return SiteMemory()
    try:
        return SiteMemory.load(path)
    except (KeyError, TypeError, AttributeError, RecursionError, OverflowError) as e:
        raise ValueError(f"{path}: not a falseok memory file ({type(e).__name__})") from None
    except ValueError as e:
        raise ValueError(f"{path}: {e}") from None


def _say(r) -> str:
    """One result as the plain line `falseok page` prints (without the file name)."""
    who = f" [{r.vendor}]" if r.vendor else ""
    wait = f", retry after {r.retry_after:g} s" if r.retry_after is not None else ""
    return f"{r.verdict}{who}: {r.reason} -> {r.action} ({r.confidence} confidence{wait})"


def _expect(args):
    """expect= from --expect (any of them), --expect-all, --expect-pattern and --expect-keys; None when none given.
    A bad value stops here, before any file is read."""
    parts = {}
    if getattr(args, "expect", None):
        parts["any"] = args.expect
    if getattr(args, "expect_all", None):
        parts["all"] = args.expect_all
    if getattr(args, "expect_pattern", None) is not None:
        parts["pattern"] = args.expect_pattern
    if getattr(args, "expect_keys", None) is not None:
        parts["keys"] = [k.strip() for k in args.expect_keys.split(",") if k.strip()] or args.expect_keys
    if not parts:
        return None
    from .expect import prepare
    try:
        prepare(parts)
    except TypeError as e:
        raise ValueError(str(e)) from None
    return parts


BRAKE = 3  # exit code: --fail-rate tripped (0 ok, 1 a page not ok, 2 an unreadable input or a usage error)


def _brake_limits(args):
    """(limit, min pages) from --fail-rate / --fail-rate-min, or None without --fail-rate. A bad value stops here."""
    if args.fail_rate is None:
        if args.fail_rate_min is not None:
            raise ValueError("--fail-rate-min needs --fail-rate")
        return None
    if not 0 <= args.fail_rate <= 1:
        raise ValueError(f"--fail-rate must be between 0 and 1, got {args.fail_rate:g}")
    least = 20 if args.fail_rate_min is None else args.fail_rate_min
    if least < 1:
        raise ValueError(f"--fail-rate-min must be 1 or more, got {least}")
    return args.fail_rate, least


def _brake(stats, limit: float) -> list:
    """The lines to print when the run is over the limit: one per site over it, else one for the whole run."""
    lines = [f"falseok: fail rate over {limit:g} for {h}: {round(r * n)} of the last {n} pages not ok"
             for h, r, n in stats.tripped(limit)]
    if not stats.eligible() and stats.pages >= stats.min_pages and stats.rate() > limit:
        lines.append(f"falseok: fail rate over {limit:g} for all pages: {stats.not_ok} of {stats.pages} not ok")
    return lines


def _json(entries, **more) -> str:
    results = [r for r in entries if "error" not in r]
    errors = [r for r in entries if "error" in r]
    verdicts = {}
    for r in results:
        if "verdict" in r:
            key = r["verdict"]
            verdicts[key] = verdicts.get(key, 0) + 1
    summary = {"checked": len(results), "not_ok": sum(not r["ok"] for r in results),
               "errors": len(errors), "verdicts": verdicts}
    return json.dumps({"schema_version": 1, "falseok_version": __version__, "results": results,
                       "errors": errors, "summary": summary, **more}, indent=2, ensure_ascii=False, default=str)


def _names(values):
    """The names of a repeatable comma-list option as a set, or None."""
    return {n.strip() for v in values or () for n in v.split(",") if n.strip()} or None


def _page(args) -> int:
    off = _names(args.disable)
    brake = _brake_limits(args)
    stats = None
    if brake is not None:
        from .run import RunStats
        stats = RunStats(min_pages=brake[1])
    allow = _names(args.allow)
    if allow:
        _allowed(allow)  # a bad name stops here, before any file is read
    sigs = None if args.cmd == "api" else load_signatures(args.signatures, extra_signatures=args.extra_signatures, disable_ids=off)
    status = _status(args.status)
    headers = _headers(args.headers)
    if args.header:
        if not isinstance(headers, str):
            headers = list((headers or {}).items())
        for h in args.header:
            name, sep, value = h.partition(":")
            if not name or not sep:
                raise ValueError(f"--header must look like 'Name: value', got '{h}'")
            if isinstance(headers, str):
                headers += "\r\n" + h
            else:
                headers.append((name, value))
    urls = _urls(args.urls) if args.urls else None
    if args.memory and not (args.url or urls):
        raise ValueError("--memory needs the pages' addresses: give --url or --urls")
    memory = _memory(args.memory) if args.memory else None

    def where(path) -> dict:
        """The address pair --urls gives this file (by the path as typed, then by its file name), or nothing."""
        if urls is None:
            return {}
        pair = urls.get(path) or urls.get(os.path.basename(path))
        return {"url": pair[0], "final_url": pair[1]} if pair else {}

    worst, out, stdin = 0, [], None
    many = len(args.files) > 1
    jobs = args.jobs
    if jobs < 0:
        raise ValueError(f"--jobs must be 0 (all cores) or more, got {jobs}")
    jobs = (os.cpu_count() or 1) if jobs == 0 else jobs
    kw = dict(status=status, signatures=sigs, headers=headers,  # bytes: the headers may name the charset
              url=args.url, final_url=args.final_url, disable_ids=off, allow_categories=allow)
    check = check_page
    if args.cmd == "api":
        from .api import check_api
        check = check_api
        kw = dict(status=status, headers=headers, url=args.url, final_url=args.final_url,
                  empty_is_error=args.empty_is_error, expect_more=args.expect_more)
    else:
        kw["min_text"] = args.min_text
    expect = _expect(args)
    if expect is not None:
        kw["expect"] = expect

    def report(path, r):
        """Count one result toward the exit code and print it (or keep it for --json)."""
        nonlocal worst
        if not r.ok:
            worst = max(worst, 1)
        if stats is not None:
            stats.add(r, where(path).get("url") or args.url)
        if args.json:
            out.append({"file": path, **r.to_dict()})
        else:
            print(f"{path + ': ' if many else ''}{_say(r)}", flush=True)

    # With --jobs or --memory: (path, data, error entry) read first, checked together, reported in the same order.
    pending = []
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
                if jobs == 1 and memory is None:
                    out.append(entry)
                else:
                    pending.append((path, None, entry))  # keeps its place among the results
            continue
        if jobs == 1 and memory is None:
            report(path, check(data, **{**kw, **where(path)}))
        else:
            pending.append((path, data, None))
    if pending:
        items = [{"html": d, **where(p)} if urls else d for p, d, e in pending if e is None]
        if memory is not None:  # one process, two passes: every page is judged against all the others
            from .memory import check_pages_with_memory
            results = iter(check_pages_with_memory(items, memory=memory, **kw))
        else:
            results = iter(check_pages(items, jobs=jobs, **kw))
        for path, _, entry in pending:
            if entry is None:
                report(path, next(results))
            else:
                out.append(entry)
    if memory is not None:
        memory.save(args.memory)
    if args.json:
        print(_json(out))
    elif len(args.files) >= 100 and sys.stderr.isatty():
        from .report import suggestion_line
        hint = suggestion_line(len(args.files))
        if hint:
            print(hint, file=sys.stderr)
    if stats is not None:
        lines = _brake(stats, brake[0])
        for line in lines:
            print(line, file=sys.stderr)
        if lines and worst != 2:
            return BRAKE
    return worst


def _results(path) -> list:
    """The output of `falseok page --json` read from a file, or from stdin for "-"."""
    from .report import load_results
    if path != "-":
        return load_results(path)
    data = json.loads(sys.stdin.read())
    if isinstance(data, dict):
        return data.get("results", [data])
    if not isinstance(data, list):
        raise ValueError("-: expected a JSON list of page results or one result object")
    return data


def _report(args) -> int:
    from .report import write_report
    s = write_report(_results(args.results), args.output, title=args.title, show_query=args.show_query,
                     generated=time.strftime("%Y-%m-%d %H:%M"))
    print(f"{args.output}: {s['checked']} page{'' if s['checked'] == 1 else 's'}, "
          f"{s['usable']} usable ({s['usable_percent']}%)")
    return 0


def _badge(args) -> int:
    from .report import badge_markdown, badge_svg, summary
    checked = usable = None
    if args.results:
        s = summary(_results(args.results))
        checked, usable = s["checked"], s["usable"]
    svg = badge_svg(checked, usable)
    with open(args.output, "w", encoding="utf-8") as f:
        f.write(svg)
    print(badge_markdown(checked, usable, image=args.output))
    return 0


def _require(values) -> dict:
    """--require price --require salary:0.9 as {"price": 1.0, "salary": 0.9}; the higher share of a repeated field."""
    wanted = {}
    for part in (p.strip() for value in values or () for p in value.split(",")):
        name, sep, share = part.rpartition(":")
        if not (sep and re.fullmatch(r"[+-]?[0-9]*\.?[0-9]+", share)):
            name, share = part, 1
        if not name:
            raise ValueError("--require needs a field name")
        wanted[name] = max(float(share), wanted.get(name, float(share)))
    return wanted


def _data(args) -> int:
    rows = load_rows(args.file)
    before = load_rows(args.vs) if args.vs else None
    r = compare(rows, before, max_drop=args.max_drop, group=args.group, min_rows=args.min_rows,
                require=_require(args.require), asked=args.asked, place=args.place,
                max_empty_jump=args.max_empty_jump, max_duplicates=args.max_duplicates)
    if args.json:
        print(_json([{"file": args.file, **r.to_dict()}]))
    else:
        head = f"{r.rows} rows" + (f" (before: {r.rows_before})" if r.rows_before is not None else "")
        print(("ok: " if r.ok else "PROBLEM: ") + head)
        for i in r.issues:
            print(f"  - {i.kind}: {i.message}")
        for i in r.notes:
            print(f"  note: {i.kind}: {i.message}")
    return 0 if r.ok else 1


def _run(args) -> int:
    from .run import RunStats
    from .watch import Watch, follow, lines, written_rows
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        raise ValueError("run needs the command that starts your scraper: falseok run python scraper.py")
    off, allow, brake = _names(args.disable), _names(args.allow), _brake_limits(args)
    if allow:
        _allowed(allow)
    watch = Watch(load_signatures(disable_ids=off) if off else None, off, allow, keep=bool(args.output), folder=args.keep)
    try:
        code = follow(command, watch)
    except OSError as e:
        raise ValueError(f"cannot start {command[0]}: {e.strerror or e}") from None
    rows, total, wrong = None, 0, []
    if args.data:
        try:
            found = written_rows(args.data, watch.start)
            rows, total = watch.rows(found), len(found)
        except (OSError, ValueError) as e:
            wrong.append({"file": args.data, "verdict": None, "error": str(e)})
    report = lines(watch, rows, total, args.data) + [f"falseok run: {e['error']}" for e in wrong]
    tripped = []
    if brake is not None:
        stats = RunStats(min_pages=brake[1])
        for page in watch.last.values():
            stats.add(page, page["url"])
        tripped = _brake(stats, brake[0])
    if args.output:
        more = {"command": command, "exit_code": code, "unread": watch.unread, "sites": watch.sites}
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(_json(watch.entries + wrong, run=more, **({} if rows is None else {"rows": rows})) + "\n")
    sys.stdout.flush()
    print("\n" + "\n".join(report + tripped), file=sys.stderr)
    return code or (2 if wrong else BRAKE if tripped else 0)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="falseok", description="Catch the 200 OK that isn't."
    )
    p.add_argument("--version", action="version", version=f"falseok {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    rn = sub.add_parser("run", help="start your scraper as it is and check every response it gets",
                        usage="falseok run [options] command ...")
    rn.add_argument("command", nargs=argparse.REMAINDER, help="what you type to start the scraper: python scraper.py, "
                    "scrapy crawl shop, node scraper.js")
    rn.add_argument("--data", metavar="FILE", help="the rows the scraper writes (.json, .jsonl, .csv, or a folder of "
                    "JSON files): list the ones that came from pages that are not real")
    rn.add_argument("-o", "--output", metavar="FILE", help="write every result to FILE as JSON; `falseok report FILE` "
                    "turns it into a page")
    rn.add_argument("--keep", metavar="DIR", help="save the pages that were not real, with the reason, in DIR "
                    "(at most 5 per site and verdict)")
    rn.add_argument("--disable", metavar="ID[,ID...]", action="append", help="ignore these signal ids (repeatable)")
    rn.add_argument("--allow", metavar="CATEGORY[,CATEGORY...]", action="append",
                    help="accept these categories, e.g. login_wall (repeatable)")
    rn.add_argument("--fail-rate", type=float, metavar="RATE", help="exit with code 3 when more than this share of a "
                    "site's last 50 addresses (0 to 1) never gave the page; without it the exit code is the command's")
    rn.add_argument("--fail-rate-min", type=int, metavar="N",
                    help="addresses a site needs before --fail-rate judges it (default 20)")
    rn.set_defaults(fn=_run)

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
    pg.add_argument("--min-text", type=int, default=150)
    pg.add_argument("--expect-keys", metavar="PATH[,PATH...]")
    pg.add_argument("--jobs", type=int, default=1, metavar="N",
                    help="check this many files at once (default 1; 0 = every CPU core); the results are the same")
    pg.add_argument("--urls", metavar="FILE", help="the address of each file: a JSON object {\"a.html\": \"https://...\"} "
                    "(or [address, final address]), or lines 'a.html<TAB>address[<TAB>final address]'; a file is "
                    "found by the name you typed or by its file name")
    pg.add_argument("--memory", metavar="FILE", help="remember the site's pages in FILE (made if missing, saved after): "
                    "a deep address that shows the home page or a page seen at other paths becomes soft_404; "
                    "needs --url or --urls, checks in one process")
    pg.add_argument("--expect", metavar="TEXT", action="append",
                    help="a good page contains this text (repeatable: any of them); without it an ok page is "
                         "missing_content")
    pg.add_argument("--expect-all", metavar="TEXT", action="append", help="a good page contains this text too "
                    "(repeatable: all of them)")
    pg.add_argument("--expect-pattern", metavar="REGEX", help="a good page matches this regular expression")
    pg.add_argument("--fail-rate", "--brake-rate", type=float, metavar="RATE",
                    help="after the run, exit with code 3 and one line per site on stderr when more than this share of "
                         "the pages (0 to 1) were not ok: per site over its last 50 pages when --url or --urls give "
                         "addresses, else over the whole run")
    pg.add_argument("--fail-rate-min", type=int, metavar="N",
                    help="pages a site (or the run) needs before --fail-rate judges it (default 20)")
    pg.add_argument("--json", action="store_true")
    pg.set_defaults(fn=_page)

    ap = sub.add_parser("api", help="is this JSON answer the data, or an error dressed as 200 OK?")
    ap.add_argument("files", nargs="+", help="the response body, or - for stdin")
    ap.add_argument("--status", type=int, help="the HTTP status you got")
    ap.add_argument("--headers", metavar="FILE", help="the response headers you got: a file of 'Name: value' lines "
                    "(what `curl -D FILE` saves) or a JSON object")
    ap.add_argument("--url", help="the address you asked for")
    ap.add_argument("--empty-is-error", action="store_true",
                    help="treat an empty answer ([], {}, {\"data\": []} ...) as empty_shell instead of ok")
    ap.add_argument("--expect", metavar="TEXT", action="append", help="a good answer contains this text "
                    "(repeatable: any of them)")
    ap.add_argument("--expect-keys", metavar="PATH[,PATH...]", help="dotted paths that must exist and not be null "
                    "in the JSON (data.items, items.0.id)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--final-url")
    ap.add_argument("--expect-more", action="store_true")
    ap.add_argument("--expect-all", action="append")
    ap.add_argument("--expect-pattern")
    ap.set_defaults(fn=_page, jobs=1, disable=None, allow=None, memory=None, urls=None,
                    signatures=None, extra_signatures=None, fail_rate=None, fail_rate_min=None)
    for command in (pg, ap):
        command.add_argument("--header", action="append", metavar="NAME: VALUE", help="repeatable response header")

    rp = sub.add_parser("report", help="turn `falseok page --json` results into one HTML page you can share")
    rp.add_argument("results", help="the saved output of `falseok page ... --json`, or - for stdin")
    rp.add_argument("-o", "--output", default="report.html", metavar="FILE", help="where to write it (default report.html)")
    rp.add_argument("--title", help="the page's title (default: the headline numbers)")
    rp.add_argument("--show-query", action="store_true", help="include URL query values in the report")
    rp.set_defaults(fn=_report)

    bg = sub.add_parser("badge", help="write a README badge (SVG) and print the markdown line for it")
    bg.add_argument("results", nargs="?", help="the saved output of `falseok page ... --json`, or - for stdin; "
                    "without it the badge just says 'checked'")
    bg.add_argument("-o", "--output", default="falseok-badge.svg", metavar="FILE",
                    help="where to write the SVG (default falseok-badge.svg)")
    bg.set_defaults(fn=_badge)

    dt = sub.add_parser("data", help="did this dataset silently break?")
    dt.add_argument("file", help="today's data: .json, .jsonl or .csv")
    dt.add_argument("--vs", help="the last good run, to compare against")
    dt.add_argument("--max-drop", type=float, default=0.2, help="allowed row loss (default 0.2 = 20%%)")
    dt.add_argument("--max-empty-jump", type=float, default=0.15)
    dt.add_argument("--max-duplicates", type=float, default=0.05)
    dt.add_argument("--group", help="the field that says which input a row came from (hotel, search); a value equal "
                    "on all rows of one input is then not called constant")
    dt.add_argument("--min-rows", type=int, metavar="N", help="fewer rows than this is a problem")
    dt.add_argument("--require", action="append", metavar="FIELD[:SHARE]", help="a field that must be filled in every "
                    "row, or in at least this share of them (price:0.9); repeatable, or a comma list")
    dt.add_argument("--asked", action="append", metavar="TEXT", help="the search these rows answer: not one of them "
                    "holding a word of it is a problem (repeatable)")
    dt.add_argument("--place", metavar="PLACE", help="where the rows must be, in any language: rows from elsewhere are "
                    "a problem")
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
    except (OSError, ValueError, csv.Error, RecursionError, OverflowError) as e:
        if isinstance(e, RecursionError):
            e = "the file's JSON is nested too deep"
        if getattr(args, "json", False):
            print(_json([{"file": getattr(args, "file", None), "verdict": None, "error": str(e)}]))
        print(f"falseok: {e}".splitlines()[0], file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
