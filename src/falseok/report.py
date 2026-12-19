"""Shareable results: a self-contained HTML report, a README badge and one optional hint line.

Everything here is written next to the user's data, never into it: the report and the badge are separate files the
user chooses to make and to share. The report loads nothing from the network (no fonts, images, scripts or tracking);
its only links are the footer's links to the falseok repository.
"""
import html
import json
import os
import re
from collections import Counter
from .run import RunStats
from typing import Iterable, List, Optional

from . import __version__

REPO = "https://github.com/benchmarked-hq/falseok"
MAX_ROWS = 500  # rows of the not-ok table; the rest is counted in one "...and N more" line
SUGGEST_MIN = 100  # runs smaller than this never print the hint line
SHOW_ROWS = 50  # not-ok rows shown open; the rest (up to MAX_ROWS) sit in one folded <details>

# The ghost logo (64x64 grid), drawn with currentColor so it follows light and dark.
_GHOST = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="40" height="40" aria-hidden="true">'
          '<path fill-rule="evenodd" fill="currentColor" d="M14 15 Q14 8 21 8 H40 L50 18 V50 A4.5 4.5 0 0 1 41 50 '
          'A4.5 4.5 0 0 1 32 50 A4.5 4.5 0 0 1 23 50 A4.5 4.5 0 0 1 14 50 Z M22.5 30 a3 4.5 0 1 0 6 0 a3 4.5 0 1 0 -6 0 '
          'Z M35.5 30 a3 4.5 0 1 0 6 0 a3 4.5 0 1 0 -6 0 Z"/><path fill="#E8590C" d="M40 8 V18 H50 Z"/></svg>')

# Text/background pairs used by the page; each must reach WCAG 4.5:1 (asserted in tests/test_report_contrast.py).
# "okb" is the bar of usable pages (a shape, not text).
PALETTE = {"light": {"fg": "#15181C", "bg": "#FAFAF7", "mu": "#565B63", "hd": "#F0F0EA", "card": "#FFFFFF",
                     "rule": "#DADAD2", "acc": "#C2410C", "trk": "#E4E4DE", "okb": "#15181C"},
           "dark": {"fg": "#FAFAF7", "bg": "#15181C", "mu": "#A3A8B0", "hd": "#22262D", "card": "#1C2026",
                    "rule": "#2A2F36", "acc": "#FF8A4C", "trk": "#2A2F36", "okb": "#D9D7CF"}}

# Static rules after the colour variables; system fonts only. The tile is a dark split-flap card in both themes.
_STATIC_CSS = """
:root{--sans:system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;
--mono:ui-monospace,"SF Mono",Menlo,Consolas,"DejaVu Sans Mono",monospace}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 var(--sans);overflow-wrap:anywhere}
main{max-width:64rem;margin:0 auto;padding:2rem 1.25rem 3rem}
code{font-family:var(--mono);font-size:.92em}
a{color:var(--acc);text-underline-offset:2px}
.wm{display:flex;align-items:center;gap:.6rem;color:var(--fg)}
.wm svg{flex:none;display:block}
.wmt{font:700 1.7rem/1 var(--sans);letter-spacing:-.04em}.wmt span{color:var(--acc)}
.kick{margin:1.6rem 0 0;font:600 .78rem/1.3 var(--mono);letter-spacing:.08em;text-transform:uppercase;color:var(--mu)}
h1{font-size:clamp(1.6rem,3.2vw,2.4rem);line-height:1.1;letter-spacing:-.03em;margin:1.4rem 0 .5rem;text-wrap:balance}
.kick+h1{margin-top:.4rem}
.sub{margin:0;color:var(--mu);font-size:.9rem}
h2{font:600 .78rem/1 var(--mono);letter-spacing:.08em;text-transform:uppercase;color:var(--mu);margin:2.6rem 0 .9rem;
padding-top:1rem;border-top:1px solid var(--rule)}
.card{background:var(--card);border:1px solid var(--rule);border-radius:12px;padding:1.1rem;min-width:0}
.top{display:flex;flex-wrap:wrap;gap:1rem;margin-top:2rem}
.hero{flex:2 1 24rem;display:flex;gap:1.1rem;align-items:center}
.hero b{display:block;font:700 1.15rem/1.3 var(--sans)}.hero .sub{margin-top:.2rem}
.tile{flex:none;min-width:5.6rem;height:5.6rem;padding:0 .7rem;border-radius:10px;
background:linear-gradient(#22262D 0 49%,#0E1013 49% 51%,#1C2026 51%);box-shadow:inset 0 0 0 1px #2A2F36;
display:flex;align-items:center;justify-content:center;font:700 2.6rem/1 var(--mono);color:#FAFAF7}
.tile small{font-size:.45em;color:#A3A8B0;margin-left:.08em}
.stats{flex:1 1 18rem;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1rem}
.stat b{display:block;font:700 1.6rem/1.1 var(--mono);letter-spacing:-.02em}
.stat span{font-size:.82rem;color:var(--mu)}.stat.bad b{color:var(--acc)}
.m{margin:.7rem 0}.m:first-child{margin-top:0}.m:last-child{margin-bottom:0}
.ml{display:flex;justify-content:space-between;align-items:baseline;gap:1rem;font-size:.85rem}
.ml code{min-width:0}.ml b{font:600 .82rem var(--mono);white-space:nowrap;color:var(--mu)}
.tr{height:.5rem;border-radius:99px;background:var(--trk);overflow:hidden;margin-top:.3rem}
.tr i{display:block;height:100%;border-radius:99px;background:var(--okb)}.tr i.bad{background:var(--acc)}
.tbl{background:var(--card);border:1px solid var(--rule);border-radius:12px;overflow-x:auto;-webkit-overflow-scrolling:touch}
table{width:100%;min-width:44rem;border-collapse:collapse;table-layout:fixed;font-size:.85rem}
th,td{text-align:left;padding:.55rem .75rem;border-bottom:1px solid var(--rule);vertical-align:top}
tbody tr:last-child td{border-bottom:0}
th{font:600 .7rem/1.2 var(--mono);letter-spacing:.06em;text-transform:uppercase;color:var(--mu);background:var(--hd)}
.c-page{width:33%}.c-v{width:14%}.c-c{width:11%}.c-a{width:11%}
td.name{font:.8rem/1.45 var(--mono);word-break:break-all}
.mu{color:var(--mu)}
.chip{display:inline-block;max-width:100%;background:var(--hd);border:1px solid var(--rule);border-radius:7px;
padding:.05rem .45rem;font:600 .76rem/1.5 var(--mono);word-break:break-all}
.chip.bad{color:var(--acc)}
.r{margin:0 0 .4rem}.r:last-child{margin:0}
.sigs{display:flex;flex-wrap:wrap;gap:.3rem}.sigs .chip{font-weight:400;color:var(--mu)}
details.more{margin-top:1rem}
details.more>summary{cursor:pointer;list-style:none;display:inline-flex;align-items:center;gap:.5rem;
background:var(--card);border:1px solid var(--rule);border-radius:99px;padding:.35rem .95rem;
font:600 .78rem/1.4 var(--mono);color:var(--fg)}
details.more>summary::-webkit-details-marker{display:none}
details.more>summary::before{content:"+";color:var(--acc);font-weight:700}
details.more[open]>summary::before{content:"−"}
details.more>summary:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
details.more .tbl{margin-top:.8rem}
.note{font-size:.82rem;color:var(--mu);margin:1rem 0 0}
footer{margin-top:2.6rem}
.id{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:.2rem 1rem;font:.75rem/1.5 var(--mono);color:var(--mu);
margin:0}
.id dd{margin:0}
@media (max-width:40rem){main{padding:1.25rem .9rem 2rem}.tile{min-width:4.6rem;height:4.6rem;font-size:2rem}}
""".strip()


def _css() -> str:
    """Light variables first, the dark set in one media query, then the static rules (the contrast test reads this order)."""
    def block(style):
        return ";".join(f"--{k}:{v}" for k, v in PALETTE[style].items())
    return (f":root{{color-scheme:light dark;{block('light')}}}\n"
            f"@media (prefers-color-scheme:dark){{:root{{{block('dark')}}}}}\n" + _STATIC_CSS)


def _get(r, key, default=None):
    """Read one field from a result object or its to_dict() form."""
    if isinstance(r, dict):
        return r.get(key, default)
    return getattr(r, key, default)


def _row(r, i: int) -> dict:
    """Flatten one result into the few fields the report shows; a missing verdict (an unreadable file) is "error"."""
    signals = _get(r, "signals") or []
    ids = [s.get("id") if isinstance(s, dict) else getattr(s, "id", None) for s in signals]
    reason = _get(r, "reason") or _get(r, "error") or ""
    return {
        "name": str(_get(r, "file") or _get(r, "url") or f"page {i + 1}"),
        "verdict": str(_get(r, "verdict") or "error"),
        "confidence": str(_get(r, "confidence") or ""),
        "reason": str(reason),
        "signals": [str(x) for x in ids if x],
        "action": str(_get(r, "action") or ""),
    }


def _pct(part: int, whole: int) -> int:
    """Whole percent rounded down, so 1,239 of 1,240 never shows as 100%."""
    return part * 100 // whole if whole else 0


def summary(results: Iterable) -> dict:
    """The numbers behind the report, as a JSON-serialisable dict (rows of the not-ok pages included, uncapped)."""
    if isinstance(results, RunStats):
        rows = []
        total, high, recovered = results.pages, results.high_confidence, results.recovered
        counts, kinds = results.verdicts, results.kinds
    else:
        results = list(results)
        rows = [_row(r, i) for i, r in enumerate(results)]
        counts = Counter(x["verdict"] for x in rows)
        kinds = Counter(_get(r, "kind") or "default" for r in results)
        high = sum(x["confidence"] == "high" for x in rows)
        recovered = sum(bool(_get(r, "recovered")) for r in results)
        total = len(rows)
    usable = counts.get("ok", 0)
    ordered = sorted(counts.items(), key=lambda kv: (kv[0] != "ok", -kv[1], kv[0]))
    return {
        "falseok_version": __version__,
        "checked": total,
        "usable": usable,
        "not_usable": total - usable,
        "usable_percent": _pct(usable, total),
        "high_confidence": high,
        "high_confidence_percent": _pct(high, total),
        "verdicts": dict(ordered),
        "kinds": dict(kinds), "recovered": recovered,
        "not_ok": [x for x in rows if x["verdict"] != "ok"],
    }


def _headline(s: dict) -> str:
    """The plain-words first sentence, e.g. "1,240 pages checked: 1,198 usable, 42 not"."""
    n = s["checked"]
    if n == 0:
        return "No pages checked"
    word = "page" if n == 1 else "pages"
    if s["not_usable"] == 0:
        return f"{n:,} {word} checked: all usable"
    if s["usable"] == 0:
        return f"{n:,} {word} checked: none usable"
    return f"{n:,} {word} checked: {s['usable']:,} usable, {s['not_usable']:,} not"


_QUERY_VALUE = re.compile(r"""([?&][^\s?&=#]*=)[^\s&#]*""")


def build_report(results: Iterable, *, title: Optional[str] = None, generated: Optional[str] = None, show_query: bool = False) -> str:
    """Return one self-contained HTML page for these results; same input, same bytes (the caller passes the time)."""
    s = summary(results)
    e = html.escape
    head = _headline(s)
    total = s["checked"]
    out: List[str] = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        # Nothing may load from anywhere: styles are inline, the logo is inline SVG.
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">',
        '<meta name="referrer" content="no-referrer">',
        f"<title>{e(title or head)} - falseok report</title>",
        f"<style>{_css()}</style>",
        "</head>",
        "<body>",
        "<main>",
        f'<header><div class="wm">{_GHOST}<span class="wmt">false<span>ok</span></span></div>',
    ]
    if title:
        out.append(f'<p class="kick">{e(title)}</p>')
    out.append(f"<h1>{e(head)}</h1>")
    out.append(f'<p class="sub">falseok {e(__version__)}' + (f" · {e(generated)}" if generated else "") + "</p></header>")
    if total:
        out.append(f'<section class="top"><div class="card hero"><div class="tile" role="img" '
                   f'aria-label="{s["usable_percent"]}% usable">{s["usable_percent"]}<small>%</small></div>'
                   f'<div><b>usable</b><p class="sub">{s["usable_percent"]}% usable. falseok was sure (high confidence) '
                   f'on {s["high_confidence"]:,} of {total:,} ({s["high_confidence_percent"]}%).</p></div></div>')
        out.append('<div class="stats">'
                   + _stat(f"{total:,}", "checked") + _stat(f"{s['usable']:,}", "usable")
                   + _stat(f"{s['not_usable']:,}", "not usable", s["not_usable"] > 0)
                   + _stat(f"{s['high_confidence']:,}", "sure (high confidence)") + "</div></section>")
        out.append("<h2>Verdicts</h2>")
        out.append('<div class="card">' + "".join(_bar(v, n, total) for v, n in s["verdicts"].items()) + "</div>")
        if s["kinds"].keys() != {"default"}:
            out.append("<h2>Kinds</h2>")
            out.append('<div class="card">' + "".join(_bar(k, n, total) for k, n in s["kinds"].items()) + "</div>")
        if s["recovered"]:
            out.append(f'<p>Recovered: {s["recovered"]:,}</p>')
    bad = s["not_ok"]
    if not show_query:
        for row in bad:
            for field in ("name", "reason"):
                row[field] = _QUERY_VALUE.sub(r"\1[redacted]", row[field])
    if bad:
        out.append(f"<h2>Pages not usable ({len(bad):,})</h2>")
        shown = bad[:MAX_ROWS]
        out.append(_table(shown[:SHOW_ROWS]))
        if len(shown) > SHOW_ROWS:
            out.append(f'<details class="more"><summary>{len(shown) - SHOW_ROWS:,} more pages</summary>'
                       + _table(shown[SHOW_ROWS:]) + "</details>")
        if len(bad) > MAX_ROWS:
            out.append(f'<p class="note">...and {len(bad) - MAX_ROWS:,} more.</p>')
    when = f" on {e(generated)}" if generated else ""
    ident = [("falseok", e(__version__)), ("generated", e(generated) if generated else "–"),
             ("pages", f"{total:,} checked, {s['not_usable']:,} not usable")]
    if bad:
        ident.append(("rows listed", f"{min(len(bad), MAX_ROWS):,} of {len(bad):,}"))
    out.append('<footer><h2>Identity</h2><dl class="id">' + "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in ident)
               + f'</dl><p class="note">Checked with <a href="{REPO}">falseok</a> {e(__version__)}{when}. '
               "This page was made on the computer that ran the check and loads nothing from the internet.</p></footer>")
    out += ["</main>", "</body>", "</html>", ""]
    return "\n".join(out)


def _stat(value: str, label: str, bad: bool = False) -> str:
    """One small number card: the value large, its label below (the value in the accent when it counts bad pages)."""
    return f'<div class="card stat{" bad" if bad else ""}"><b>{value}</b><span>{label}</span></div>'


def _bar(verdict: str, n: int, total: int) -> str:
    """One labelled horizontal bar: the verdict and its count above, its share of all pages below."""
    cls = "ok" if verdict == "ok" else "bad"
    return (f'<div class="m"><div class="ml"><code>{html.escape(verdict)}</code><b>{n:,} · {_pct(n, total)}%</b></div>'
            f'<div class="tr"><i class="{cls}" style="width:{n * 1000 // total / 10:g}%"></i></div></div>')


def _table(rows: list) -> str:
    """The not-usable pages as a table: name, verdict chip, confidence, the reason with its signal chips, what to do."""
    e = html.escape
    out = ['<div class="tbl"><table><thead><tr><th class="c-page">Page</th><th class="c-v">Verdict</th>'
           '<th class="c-c">Confidence</th><th>Why</th><th class="c-a">Do</th></tr></thead><tbody>']
    for x in rows:
        why = (f'<p class="r">{e(x["reason"])}</p>' if x["reason"] else "") + (
            '<div class="sigs">' + "".join(f'<span class="chip">{e(g)}</span>' for g in x["signals"]) + "</div>"
            if x["signals"] else "")
        do = f'<span class="chip">{e(x["action"])}</span>' if x["action"] else ""
        out.append(f'<tr><td class="name">{e(x["name"])}</td><td><span class="chip bad">{e(x["verdict"])}</span></td>'
                   f'<td class="mu">{e(x["confidence"])}</td><td>{why}</td><td>{do}</td></tr>')
    out.append("</tbody></table></div>")
    return "".join(out)


def write_report(results: Iterable, path: str, *, title: Optional[str] = None,
                 generated: Optional[str] = None, show_query: bool = False) -> dict:
    """Write the HTML report to its own file at path and return summary-style numbers (without the row list)."""
    if not isinstance(results, RunStats):
        results = list(results)
    page = build_report(results, title=title, generated=generated, show_query=show_query)
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    s = summary(results)
    s.pop("not_ok")
    return s


def load_results(path: str) -> list:
    """Read the output of `falseok page --json` (one object or a list) back into a list of result dicts."""
    with open(path, encoding="utf-8") as f:
        try:
            data = json.load(f)
        except RecursionError:
            raise ValueError(f"{path}: not valid JSON (nested too deep)") from None
    if isinstance(data, dict):
        return data.get("results", [data])
    if not isinstance(data, list):
        raise ValueError(f"{path}: expected a JSON list of page results or one result object")
    return data


# The badge uses only fonts already on the reader's computer: a README image is shown through <img>, which loads none.
_SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
_MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"
_MONO_ADVANCE = 72  # tenths of a pixel per character of 12px monospace (0.6 em); textLength holds every run to it
_BADGE_TEXT_X = 104  # where the right-hand text starts, after the logo, "falseok" and the divider


def _tenths(t: int) -> str:
    """Tenths of a pixel as the shortest decimal, e.g. 504 -> "50.4", 510 -> "51" (integer maths, same in JS)."""
    return f"{t // 10}.{t % 10}" if t % 10 else str(t // 10)


def _badge_text(checked: Optional[int], usable: Optional[int]) -> str:
    """Right half of the badge: "checked", "1,240 pages" or "1,240 pages · 97% usable"."""
    if checked is None:
        return "checked"
    word = "page" if checked == 1 else "pages"
    if usable is None:
        return f"{checked:,} {word}"
    return f"{checked:,} {word} · {_pct(usable, checked)}% usable"


def badge_svg(checked: Optional[int] = None, usable: Optional[int] = None) -> str:
    """The brand badge (ghost, "falseok", "| checked" or "| 1,240 pages · 97% usable") as one SVG that loads nothing.

    Every text run has its own x and a fixed textLength, so the layout is the same whatever system font draws it; the
    width grows with the right-hand text (12px monospace, 7.2 px a character).
    """
    if checked is not None and checked < 0 or usable is not None and (checked is None or not 0 <= usable <= checked):
        raise ValueError("usable needs checked, and must be between 0 and checked")
    right = _badge_text(checked, usable)
    tl = len(right) * _MONO_ADVANCE
    w = _BADGE_TEXT_X + (tl + 9) // 10 + 15
    label = html.escape(f"falseok: {right}")
    fit = 'lengthAdjust="spacingAndGlyphs"'
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="32" viewBox="0 0 {w} 32" role="img" '
        f'aria-label="{label}"><title>{label}</title>'
        f'<rect x="0.5" y="0.5" width="{w - 1}" height="31" rx="6" fill="#15181C" stroke="#FAFAF7" '
        f'stroke-opacity="0.22"/>'
        f'<g transform="translate(4 2.3) scale(0.44)"><path fill-rule="evenodd" fill="#FAFAF7" d="M14 15 Q14 8 21 8 '
        f'H40 L50 18 V50 A4.5 4.5 0 0 1 41 50 A4.5 4.5 0 0 1 32 50 A4.5 4.5 0 0 1 23 50 A4.5 4.5 0 0 1 14 50 Z '
        f'M22.5 30 a3 4.5 0 1 0 6 0 a3 4.5 0 1 0 -6 0 Z M35.5 30 a3 4.5 0 1 0 6 0 a3 4.5 0 1 0 -6 0 Z"/>'
        f'<path fill="#E8590C" d="M40 8 V18 H50 Z"/></g>'
        f'<g font-family="{_SANS}" font-weight="700" font-size="14">'
        f'<text x="32" y="21" fill="#FAFAF7" textLength="32" {fit}>false</text>'
        f'<text x="64" y="21" fill="#E8590C" textLength="16" {fit}>ok</text></g>'
        f'<g font-family="{_MONO}" font-size="12">'
        f'<text x="88" y="21" fill="#6F757C">|</text>'
        f'<text x="{_BADGE_TEXT_X}" y="21" fill="#C9CCD0" textLength="{_tenths(tl)}" {fit}>{html.escape(right)}</text>'
        f'</g></svg>'
    )


def badge_markdown(checked: Optional[int] = None, usable: Optional[int] = None, *,
                   image: str = "falseok-badge.svg", link: str = REPO) -> str:
    """The README line for a badge file the user saved from badge_svg(): the image, linked to the repo (or a report)."""
    alt = "checked with falseok: " + _badge_text(checked, usable)
    return f"[![{alt}]({image})]({link})"


def suggestion_line(n_pages: int) -> Optional[str]:
    """The one optional hint after a large run, for stderr on a terminal only; None for small runs or FALSEOK_QUIET=1."""
    if os.environ.get("FALSEOK_QUIET", "").strip() not in ("", "0"):
        return None
    if n_pages < SUGGEST_MIN:
        return None
    return (f"falseok: {n_pages:,} pages checked. A shareable report: falseok page ... --json > results.json, then "
            "falseok report results.json -o report.html (FALSEOK_QUIET=1 hides this line)")
