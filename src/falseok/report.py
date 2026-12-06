"""Shareable results: a self-contained HTML report, a README badge and one optional hint line.

Everything here is written next to the user's data, never into it: the report and the badge are separate files the
user chooses to make and to share. The report loads nothing from the network (no fonts, images, scripts or tracking);
its only links are the footer's links to the falseok repository.
"""
import html
import json
import os
from typing import Iterable, List, Optional

from . import __version__

REPO = "https://github.com/benchmarked-hq/falseok"
MAX_ROWS = 500  # rows of the not-ok table; the rest is counted in one "...and N more" line
SUGGEST_MIN = 100  # runs smaller than this never print the hint line

# The ghost logo (64x64 grid), drawn with currentColor so it follows light and dark.
_GHOST = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="28" height="28" aria-hidden="true">'
          '<path fill-rule="evenodd" fill="currentColor" d="M14 15 Q14 8 21 8 H40 L50 18 V50 A4.5 4.5 0 0 1 41 50 '
          'A4.5 4.5 0 0 1 32 50 A4.5 4.5 0 0 1 23 50 A4.5 4.5 0 0 1 14 50 Z M22.5 30 a3 4.5 0 1 0 6 0 a3 4.5 0 1 0 -6 0 '
          'Z M35.5 30 a3 4.5 0 1 0 6 0 a3 4.5 0 1 0 -6 0 Z"/><path fill="#E8590C" d="M40 8 V18 H50 Z"/></svg>')

_CSS = """
:root{--bg:#FAFAF7;--card:#fff;--line:#E3E1D9;--ink:#15181C;--sub:#4A4F57;--track:#E4E2DA;--bar:#15181C;
--bad:#E8590C;--badt:#B8440A;--link:#0969da;color-scheme:light dark}
@media (prefers-color-scheme:dark){:root{--bg:#0d1117;--card:#15181C;--line:#30353D;--ink:#FAFAF7;--sub:#B4B8BF;
--track:#2B3038;--bar:#D9D7CF;--badt:#FF9259;--link:#4493f8}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",
"Noto Sans",Helvetica,Arial,sans-serif}
main{max-width:960px;margin:0 auto;padding:24px 16px 40px}
header{display:flex;align-items:center;gap:10px;color:var(--ink)}
header b{font-size:18px}header b span{color:var(--bad)}
h1{font-size:24px;line-height:1.25;margin:16px 0 4px}
h2{font-size:17px;margin:28px 0 10px}
.sub{color:var(--sub);margin:0}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px 16px}
.bars{list-style:none;margin:0;padding:0}
.bars li{display:grid;grid-template-columns:minmax(90px,150px) 1fr auto;gap:10px;align-items:center;margin:6px 0}
.track{background:var(--track);height:10px;border-radius:5px;overflow:hidden}
.fill{background:var(--bar);height:100%}
.fill.bad{background:var(--bad)}
.n{font-variant-numeric:tabular-nums;color:var(--sub);text-align:right}
.wrap{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:14px}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--sub);font-weight:600}
td.name{word-break:break-all;max-width:320px}
code{font:13px ui-monospace,SFMono-Regular,Menlo,monospace;color:var(--badt)}
footer{margin-top:32px;color:var(--sub);font-size:13px}
a{color:var(--link)}
""".strip()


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
    rows = [_row(r, i) for i, r in enumerate(results)]
    counts: dict = {}
    high = 0
    for x in rows:
        counts[x["verdict"]] = counts.get(x["verdict"], 0) + 1
        high += x["confidence"] == "high"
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


def build_report(results: Iterable, *, title: Optional[str] = None, generated: Optional[str] = None) -> str:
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
        f"<style>{_CSS}</style>",
        "</head>",
        "<body>",
        "<main>",
        f"<header>{_GHOST}<b>false<span>ok</span></b></header>",
    ]
    if title:
        out.append(f'<p class="sub">{e(title)}</p>')
    out.append(f"<h1>{e(head)}</h1>")
    if total:
        out.append(f'<p class="sub">{s["usable_percent"]}% usable. falseok was sure (high confidence) on '
                   f'{s["high_confidence"]:,} of {total:,} ({s["high_confidence_percent"]}%).</p>')
        out.append("<h2>Verdicts</h2>")
        out.append('<div class="card"><ul class="bars">')
        for verdict, n in s["verdicts"].items():
            width = n * 1000 // total / 10
            cls = "fill" if verdict == "ok" else "fill bad"
            out.append(f'<li><code>{e(verdict)}</code><div class="track"><div class="{cls}" '
                       f'style="width:{width:g}%"></div></div><span class="n">{n:,}</span></li>')
        out.append("</ul></div>")
    bad = s["not_ok"]
    if bad:
        out.append(f"<h2>Pages not usable ({len(bad):,})</h2>")
        out.append('<div class="wrap"><table>')
        out.append("<thead><tr><th>Page</th><th>Verdict</th><th>Confidence</th><th>Why</th><th>Do</th></tr></thead>")
        out.append("<tbody>")
        for x in bad[:MAX_ROWS]:
            why = x["reason"]
            if x["signals"]:
                why = f"{why} [{', '.join(x['signals'])}]" if why else ", ".join(x["signals"])
            out.append(f'<tr><td class="name">{e(x["name"])}</td><td><code>{e(x["verdict"])}</code></td>'
                       f'<td>{e(x["confidence"])}</td><td>{e(why)}</td><td>{e(x["action"])}</td></tr>')
        out.append("</tbody></table></div>")
        if len(bad) > MAX_ROWS:
            out.append(f'<p class="sub">...and {len(bad) - MAX_ROWS:,} more.</p>')
    when = f" on {e(generated)}" if generated else ""
    out.append(f'<footer>Checked with <a href="{REPO}">falseok</a> {e(__version__)}{when}. '
               "This page was made on the computer that ran the check and loads nothing from the internet.</footer>")
    out += ["</main>", "</body>", "</html>", ""]
    return "\n".join(out)


def write_report(results: Iterable, path: str, *, title: Optional[str] = None,
                 generated: Optional[str] = None) -> dict:
    """Write the HTML report to its own file at path and return summary-style numbers (without the row list)."""
    results = list(results)
    page = build_report(results, title=title, generated=generated)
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
        return [data]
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
