"""Write js/test/expected.json: what the Python package says about every page in tests/pages, through the API and the CLI.

Run from anywhere: python3 js/test/gen_expected.py (uses the Python sources in src/, nothing installed).
The JS tests replay the same inputs and must match field by field (API) and byte by byte (CLI stdout and exit code).
"""
import contextlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "src"))

from falseok import check_page  # noqa: E402
from falseok.api import check_api  # noqa: E402
from falseok.memory import SiteMemory, check_pages_with_memory  # noqa: E402
from falseok.cli import main  # noqa: E402

PAGES = "tests/pages"
FIX = "js/test/fixtures"
# API cases: JS option names; the Python call uses the same values with snake_case names.
API_CASES = {
    "plain": {},
    "status_429_retry": {"status": 429, "headers": "Retry-After: 120\r\n"},
    "status_503_dict": {"status": 503, "headers": {"Retry-After": "2.5", "Content-Type": "text/html; charset=utf-8"}},
    "urls": {"status": 200, "url": "https://shop.example.com/p/123", "finalUrl": "/login?next=/p/123"},
    "allow_disable": {"allowCategories": ["empty_shell"], "disableIds": ["cf-just-a-moment"]},
}
SNAKE = {"finalUrl": "final_url", "allowCategories": "allow_categories", "disableIds": "disable_ids",
         "emptyIsError": "empty_is_error"}
# CLI cases: arguments after "page <file>".
CLI_CASES = {
    "text": [],
    "json": ["--json"],
    "retry_text": ["--status", "429", "--headers", f"{FIX}/retry.txt"],
    "retry_json": ["--status", "429", "--headers", f"{FIX}/retry.txt", "--json"],
    "headers_json": ["--status=503", "--headers", f"{FIX}/headers.json", "--json"],
    "date_text": ["--status", "503", "--headers", f"{FIX}/retry_date.txt"],
    "urls_json": ["--url", "https://shop.example.com/p/123", "--final-url", "/login", "--json"],
}


def run(argv):
    """Python CLI on argv, from the repo root: [stdout, stderr, exit code]."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(argv)
        except SystemExit as e:
            code = e.code
    return [out.getvalue(), err.getvalue(), code]


def build():
    """Every API and CLI expectation, keyed by page file name and case."""
    os.chdir(ROOT)
    names = sorted(n for n in os.listdir(PAGES) if n.endswith(".html"))
    api, cli = {}, {}
    for name in names:
        with open(os.path.join(PAGES, name), "rb") as f:
            data = f.read()
        api[name] = {case: check_page(data, **{SNAKE.get(k, k): v for k, v in kw.items()}).to_dict()
                     for case, kw in API_CASES.items()}
        cli[name] = {case: run(["page", f"{PAGES}/{name}", *args]) for case, args in CLI_CASES.items()}
    every = [f"{PAGES}/{n}" for n in names]
    multi = {
        "all_text": run(["page", *every]),
        "all_json": run(["page", *every, "--json"]),
        "missing_json": run(["page", every[0], f"{PAGES}/no-such-file.html", "--json"]),
        "missing_text": run(["page", f"{PAGES}/no-such-file.html"]),
        "bad_status": run(["page", every[0], "--status", "42"]),
        "bad_allow": run(["page", every[0], "--allow", "nope"]),
        "allow_disable": run(["page", *every, "--allow", "empty_shell", "--disable", "cf-just-a-moment,datadome"]),
    }
    return {"api_cases": API_CASES, "cli_cases": CLI_CASES, "api": api, "cli": cli, "multi": multi,
            "check_api": build_check_api(names), "memory": build_memory(names), "cli_v05": build_cli_v05(every), "data_check": build_data_check(),
            "report": build_report(multi["all_json"][0])}


# Badge cases: [checked, usable] (None = not given).
BADGE_CASES = [[None, None], [0, None], [1, None], [1, 0], [5, None], [1240, None], [1240, 1203], [100, 100],
               [1000000, 999999], [10 ** 9, 0]]


def synthetic(n):
    """n made-up saved results; the JS test builds the same list (every 5th page a challenge, every 3rd low)."""
    return [{"file": f"p{i}.html", "verdict": "challenge" if i % 5 == 0 else "ok",
             "confidence": "low" if i % 3 == 0 else "high", "reason": "made up", "action": "keep"} for i in range(n)]


def build_report(all_json):
    """report.py on the stored pages' --json output, the hostile fixture and made-up runs; badges and hint lines."""
    from falseok import report
    hostile = report.load_results(f"{FIX}/report_results.json")
    pages = json.loads(all_json)["results"]
    when = "2026-12-06 12:00"
    return {
        "badge_cases": BADGE_CASES,
        "badges": [report.badge_svg(*c) for c in BADGE_CASES],
        "markdown": [report.badge_markdown(*c) for c in BADGE_CASES]
        + [report.badge_markdown(1240, 1203, image="docs/b.svg", link="report.html")],
        "hints": {str(n): report.suggestion_line(n) for n in (0, 99, 100, 1240, 1234567)},
        "pages": report.build_report(pages, title="Stored <pages> & 'quotes'", generated=when),
        "pages_summary": report.summary(pages),
        "hostile": report.build_report(hostile, generated=when),
        "hostile_summary": report.summary(hostile),
        "empty": report.build_report([]),
        "synthetic_1240": report.build_report(synthetic(1240), title="Big run", generated=when),
        "synthetic_3000": report.build_report(synthetic(3000)),
    }


# check_api cases: the JSON fixtures and every stored page, with a few option sets (JS option names).
API_BODIES = ["api_rate.json", "api_empty.json", "api_cut.json", "api_ok.json"]
CHECK_API_CASES = {
    "plain": {},
    "status_429": {"status": 429, "headers": {"Retry-After": "12"}},
    "empty_is_error": {"emptyIsError": True, "headers": "Content-Type: application/json\r\n"},
    "status_404_url": {"status": 404, "url": "https://api.example.com/v1/items/9"},
}
# Text bodies given as strings (JS strings), covering the wrappers and the number forms JSON.parse reads differently.
API_TEXTS = ["", "OK", ")]}'\n{\"error\": \"captcha required\"}", "cb({\"success\": false, \"message\": \"forbidden\"});",
             "{\"status\": NaN, \"error\": \"x\"}", "{\"code\": 404.0}", "{\"error\": 123456789012345678901234567890}",
             "{\"error\": \"a\", \"error\": false, \"ok\": false, \"msg\": \"login required\"}", "{\"2\": 1, \"1\": [], \"data\": []}",
             "﻿{\"retry_after\": \"7\", \"error\": \"quota\"}", "{\"items\": [1, 2"]


def build_check_api(names):
    """check_api results for the fixture bodies, the stored pages and the text bodies."""
    out = {"cases": CHECK_API_CASES, "bodies": {}, "texts": API_TEXTS, "text_results": []}
    for name in API_BODIES + names:
        path = os.path.join(FIX if name in API_BODIES else PAGES, name)
        with open(path, "rb") as f:
            data = f.read()
        out["bodies"][path] = {case: check_api(data, **{SNAKE.get(k, k): v for k, v in kw.items()}).to_dict()
                               for case, kw in CHECK_API_CASES.items()}
    out["text_results"] = [check_api(t).to_dict() for t in API_TEXTS]
    return out


def build_memory(names):
    """SiteMemory page by page over the stored pages on one made-up site (each page at its home, then at a deep
    address), its saved text, and check_pages_with_memory over the same items."""
    items = []
    for i, name in enumerate(names):
        with open(os.path.join(PAGES, name), "rb") as f:
            data = f.read()
        items.append({"file": f"{PAGES}/{name}", "url": f"https://site{i % 3}.example.com/"})
        items.append({"file": f"{PAGES}/{name}", "url": f"https://site{i % 3}.example.com/x/{i}", "final_url": None})
    mem = SiteMemory()
    one = []
    for it in items:
        with open(it["file"], "rb") as f:
            one.append(mem.check_page(f.read(), url=it["url"], final_url=it.get("final_url")).to_dict())
    saved = json.dumps(mem.to_dict(), separators=(",", ":"))
    batch_items = []
    for it in items:
        with open(it["file"], "rb") as f:
            batch_items.append({"html": f.read(), "url": it["url"], "final_url": it.get("final_url")})
    batch = [r.to_dict() for r in check_pages_with_memory(batch_items, memory=SiteMemory(per_host=1))]
    return {"items": items, "one_by_one": one, "saved": saved, "batch_per_host_1": batch}


def build_cli_v05(every):
    """The 0.5 commands: page --urls/--memory (run twice: a new memory, then the saved one) and api."""
    import tempfile
    tmp = tempfile.mkdtemp()
    mem = os.path.join(tmp, "memory.json")
    pair = ["page", f"{PAGES}/ok_product.html", f"./{PAGES}/ok_product.html"]
    out = {}
    out["memory_new"] = run([*pair, "--urls", f"{FIX}/urls.txt", "--memory", mem]) + [open(mem).read()]
    out["memory_again_json"] = run([*pair, f"{PAGES}/ok_short_contact.html", "--urls", f"{FIX}/urls.json", "--memory", mem,
                                    "--json"]) + [open(mem).read()]
    out["urls_only"] = run([*pair, "--urls", f"{FIX}/urls.json"])
    out["urls_bad"] = run([*pair, "--urls", f"{FIX}/urls_bad.txt"])
    out["memory_no_address"] = run([*pair, "--memory", mem])
    out["memory_not_json"] = run([*pair, "--url", "https://a.example.com/", "--memory", f"{FIX}/urls.txt"])
    for name in API_BODIES:
        out[f"api {name}"] = run(["api", f"{FIX}/{name}"])
        out[f"api {name} json"] = run(["api", f"{FIX}/{name}", "--status", "200", "--json", "--empty-is-error"])
    out["api html"] = run(["api", every[0], "--headers", f"{FIX}/headers.json", "--json"])
    out["api retry"] = run(["api", f"{FIX}/api_cut.json", "--status", "503", "--headers", f"{FIX}/retry.txt"])
    out["api missing"] = run(["api", f"{FIX}/no-such.json", "--json"])
    out["api bad status"] = run(["api", f"{FIX}/api_ok.json", "--status", "42"])
    return out


def build_data_check():
    """`falseok data` on the cases of fixtures/data-check.json: {name: [stdout, exit code]}."""
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from test_v1 import CASES, data
    return {case["name"]: list(data(case)[1::-1]) for case in CASES}


if __name__ == "__main__":
    path = os.path.join(ROOT, "js", "test", "expected.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(build(), f, indent=1, ensure_ascii=False, sort_keys=True)
        f.write("\n")
    print(f"wrote {path}")
