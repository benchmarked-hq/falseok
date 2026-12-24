"""Draw the README pictures in assets/: each one in a light and a dark version.

    python scripts/make_readme_art.py [folder-for-social-svg]

Benchmark numbers sit in the marked data block below (written from the scored run), the rest from docs/testing.md. Plain SVG with presentation
attributes only: GitHub shows README images through <img>, which drops scripts, external fonts and external images,
so text uses system font stacks and nothing is loaded from outside. The social card (assets/social-preview.png) is
drawn as SVG in a temporary folder (or the one given) and turned into PNG with rsvg-convert.
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets"

SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"
CORNER = "#E8590C"  # the ghost's folded corner, same in both themes

THEMES = {
    "light": dict(bg="#FAFAF7", fg="#15181C", card="#FFFFFF", mut="#5B6068", rule="#D9D9D2", acc="#C2410C",
                  code="#15181C", code_fg="#FAFAF7", code_mut="#A3A8B0", code_acc="#FF8A4C", code_ok="#7DD3EA",
                  dot_ok="#C9C9C0",
                  chip={"block": ("#FBE3D6", "#9A3412"), "ok": ("#DCEFF5", "#155E75"), "other": ("#ECECE6", "#3F444B")}),
    "dark": dict(bg="#15181C", fg="#FAFAF7", card="#1C2026", mut="#A3A8B0", rule="#3A4048", acc="#FF8A4C",
                 code="#0E1013", code_fg="#FAFAF7", code_mut="#A3A8B0", code_acc="#FF8A4C", code_ok="#7DD3EA",
                 dot_ok="#4A515B",
                 chip={"block": ("#3A2418", "#FF8A4C"), "ok": ("#13303A", "#7DD3EA"), "other": ("#262B32", "#C4C9D0")}),
}
# Colours of the approved design, used by the hero, the benchmark chart and the social card.
DESIGN = {
    "light": dict(bg="#FAFAF7", rule="#E3E1D9", fg="#15181C", mut="#4A4F57", ok="#B8440A", band="#F1EEE4",
                  track="#E4E2DA", bar="#15181C", term="#15181C", term_edge="#15181C", term_fg="#FAFAF7",
                  term_mut="#A9ADB4", term_acc="#FF9259", term_rule="#3A3F47"),
    "dark": dict(bg="#15181C", rule="#30353D", fg="#FAFAF7", mut="#B4B8BF", ok="#FF9259", band="#1D2127",
                 track="#2B3038", bar="#D9D7CF", term="#0B0D10", term_edge="#30353D", term_fg="#FAFAF7",
                 term_mut="#8D939C", term_acc="#FF9259", term_rule="#3A3F47"),
}


def svg(w, h, label, body, t, rx=20):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'role="img" aria-label="{escape(label)}">\n'
            f'<title>{escape(label)}</title>\n'
            f'<rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="{rx}" fill="{t["bg"]}" stroke="{t["rule"]}"/>\n'
            f'{body}</svg>\n')


def text(x, y, s, size, fill, weight=400, family=SANS, anchor="start"):
    return (f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" font-weight="{weight}" '
            f'fill="{fill}" text-anchor="{anchor}">{escape(s)}</text>\n')


def ghost(x, y, scale, body, eyes):
    # The mascot: a page with a folded orange corner and a wavy hem. Eyes drawn on top in the page colour.
    return (f'<g transform="translate({x} {y}) scale({scale})">'
            f'<path fill="{body}" d="M14 15 Q14 8 21 8 H40 L50 18 V50 A4.5 4.5 0 0 1 41 50 A4.5 4.5 0 0 1 32 50 '
            f'A4.5 4.5 0 0 1 23 50 A4.5 4.5 0 0 1 14 50 Z"/>'
            f'<ellipse cx="25.5" cy="30" rx="3" ry="4.5" fill="{eyes}"/><ellipse cx="38.5" cy="30" rx="3" ry="4.5" fill="{eyes}"/>'
            f'<path fill="{CORNER}" d="M40 8 V18 H50 Z"/></g>\n')


def wordmark(x, y, size, fg, ok):
    # The name as a logo: "false" in ink, "ok" in orange.
    return (f'<text x="{x}" y="{y}" font-family="{SANS}" font-size="{size}" font-weight="700" fill="{fg}">'
            f'false<tspan fill="{ok}">ok</tspan></text>\n')


def headline(x, y, size, step, fg):
    # The two-line promise, with "isn't." in orange.
    return (text(x, y, "Catch the 200 OK", size, fg, 700) +
            f'<text x="{x}" y="{y + step}" font-family="{SANS}" font-size="{size}" font-weight="700" fill="{fg}">'
            f'that <tspan fill="{CORNER}">isn’t.</tspan></text>\n')


def design(t):
    # The design colours that match a THEMES entry.
    return DESIGN["dark" if t is THEMES["dark"] else "light"]


def hero(t):
    d = design(t)
    w, h = 880, 330
    b = ghost(40, 38, 52 / 64, d["fg"], d["bg"])
    b += wordmark(104, 76, 32, d["fg"], CORNER)
    b += headline(40, 152, 46, 50, d["fg"])
    for i, s in enumerate(("Block pages, login walls and empty shells", "that arrive as a success. And datasets that",
                           "broke without an error.")):
        b += text(40, 240 + i * 26, s, 17, d["mut"])
    x, y, pw, ph = 500, 54, 340, 222
    b += f'<rect x="{x}" y="{y}" width="{pw}" height="{ph}" rx="10" fill="{d["term"]}" stroke="{d["term_edge"]}"/>\n'
    lines = [(38, "GET /product/8841", "term_mut", 400), (64, "HTTP/1.1 200 OK", "term_fg", 400),
             (90, "<title>Just a moment...</title>", "term_mut", 400), (136, "$ falseok page product.html", "term_mut", 400),
             (162, "challenge [Cloudflare]", "term_acc", 700), (188, "cf-just-a-moment", "term_fg", 400)]
    for dy, s, color, weight in lines:
        b += text(x + 22, y + dy, s, 15, d[color], weight, MONO)
    b += f'<rect x="{x + 22}" y="{y + 110}" width="{pw - 44}" height="1" fill="{d["term_rule"]}"/>\n'
    return svg(w, h, "falseok: catch the 200 OK that isn't", b, d, rx=14)


VERDICTS = [
    ("ok", "ok", "no block signal found"),
    ("not_html", "other", "binary or compressed data"),
    ("challenge", "block", "an anti-bot check page"),
    ("captcha", "block", "a captcha instead of content"),
    ("rate_limited", "block", "too many requests, or HTTP 429"),
    ("login_wall", "block", "content needs an account"),
    ("consent_wall", "block", "a consent page instead of content"),
    ("soft_block", "block", "a refusal dressed as 200 OK"),
    ("soft_404", "other", "200, but says it does not exist"),
    ("empty_shell", "other", "nothing usable came back"),
    ("http_error", "other", "4xx or 5xx, nothing else fired"),
    ("invalid_payload", "other", "an API answer that cannot be read"),
    ("missing_content", "other", "lacks what you said it must hold"),
    ("wrong_page", "other", "never names what you asked for"),
    ("wrong_rows", "other", "rows from elsewhere, or about something else"),
    ("missing_rows", "other", "announces more rows than you took"),
]


def verdicts(t):
    step = 46
    w, h = 880, 96 + len(VERDICTS) * step + 20
    b = text(40, 64, "Every page gets one verdict", 30, t["fg"], 800)
    for i, (name, kind, meaning) in enumerate(VERDICTS):
        y = 92 + i * step
        bg, fg = t["chip"][kind]
        b += f'<rect x="40" y="{y}" width="236" height="38" rx="19" fill="{bg}"/>\n'
        b += text(60, y + 26, name, 21, fg, 700, MONO)
        b += text(300, y + 26, meaning, 23, t["fg"], 500)
    return svg(w, h, "Verdicts: " + "; ".join(f"{n}: {m}" for n, _, m in VERDICTS), b, t)


def terminal(t):
    lines = [
        ("cmd", "$ falseok data today.json --vs yesterday.json"),
        ("bad", "PROBLEM: 131 rows (before: 200)"),
        ("item", "  - duplicates: 10 of 131 rows are exact repeats (8%)"),
        ("item", '  - block_text: 1 row contains block-page text, e.g. title = "Just a moment..."'),
        ("item", "  - rows_dropped: 131 rows, was 200 (-34%)"),
        ("item", "  - field_emptied: salary: 0% empty before, 62% now"),
    ]
    w, h = 880, 96 + len(lines) * 32 + 28
    b = f'<rect x="20" y="20" width="840" height="{h - 40}" rx="14" fill="{t["code"]}"/>\n'
    for j, c in enumerate(("#5B6068", "#5B6068", "#5B6068")):
        b += f'<circle cx="{48 + j * 22}" cy="48" r="6" fill="{CORNER if j == 0 else c}"/>\n'
    for i, (kind, s) in enumerate(lines):
        y = 104 + i * 32
        if kind == "item":
            name, rest = s.split(":", 1)
            b += (f'<text x="44" y="{y}" font-family="{MONO}" font-size="16" fill="{t["code_fg"]}">'
                  f'<tspan fill="{t["code_acc"]}">{escape(name)}</tspan>:{escape(rest)}</text>\n')
        else:
            color = {"cmd": t["code_mut"], "bad": t["code_acc"]}[kind]
            b += text(44, y, s, 16, color, 700 if kind == "bad" else 400, MONO)
    return svg(w, h, "falseok data output: 131 rows instead of 200, duplicates, block-page text, salary emptied", b, t)


# Benchmark data, written between the two markers from the scored run (code frozen before it); not edited by hand.
# Percentages of the labelled pages in each group; groups and their order as the README table shows them.
# bench:start
BENCH_SET = {'pages': 4200, 'langs': 37, 'tools': 12, 'next_best': 7.6, 'sites': 3378, 'pool': 7385, 'address': True}
BENCH_OURS = ('falseok', 1.9, 99.4, 81.5, 0.6, None)
BENCH = [  # (group, [(label, wrong verdicts %, blocks caught %, unusable 200 OK caught %, real pages flagged %, ms per page)])
    ('Built for the same job', [
        ("A Rust scraper's anti-bot classifier", 15.0, 94.5, 33.0, 0.1, None),
        ('Blocked-page detector of a popular Python crawler', 15.0, 94.3, 33.0, 0.1, None),
        ('A new Python response classifier', 21.5, 62.9, 19.3, 0.4, None),
        ('The most used anti-bot detector, JavaScript', 23.3, 56.2, 4.2, 0.0, None),
        ('A Rust challenge detector', 37.5, 65.4, 10.4, 26.0, None),
    ]),
    ('Rules inside scraping frameworks', [
        ('Ban rule of the most used proxy-rotation add-on', 7.6, 95.3, 5.7, 0.0, None),
        ('Blocked-request rule of a major crawling framework', 19.0, 92.4, 0.6, 0.0, None),
        ('Challenge checks of the most used Cloudflare library', 30.5, 0.0, 0.0, 0.0, None),
    ]),
    ('One-line checks', [
        ('Status-code check (4xx/5xx = bad)', 8.0, 95.1, 0.0, 0.0, None),
        ('Page-size check (< 10 KB = bad)', 13.1, 88.7, 51.8, 1.8, None),
        ('Keyword search (captcha, blocked, denied…)', 63.6, 77.5, 49.4, 76.6, None),
    ]),
]
# Not from this page set: header services are counted in signatures.json; languages and dataset days come from
# docs/testing.md (still true for 0.5: no wording removed, dataset checks unchanged since they were measured).
MORE = [  # (title, figure, unit, sentence)
    ('Page not found', '91.8%', 'of 526 made-up URLs', '55.0% of those that answer 200 OK.'),
    ('Empty shells', '88.9%', 'of 207 empty pages', 'A menu and a footer, and nothing else.'),
    ('Response headers', '4', 'anti-bot services', 'Reads their own block marker and names the vendor.'),
    ('Languages', '44', 'languages of wording', 'Each phrase taken from a page that really came back.'),
    ('Datasets', '1,020', 'of 1,020 broken days', 'Quiet on 200 of 200 healthy days.'),
]
# bench:end

# Version comparison, copied by hand from bench-date/rezultate/versiuni/comparatie.json, -v04.json and -v05.json (measured 5 Dec 2026 on test8;
# everyday pages re-scored with the hand-checked labels, speed kept); raw counts only, every percentage is computed below.
# versions:start
VERS_SET = {'pages': 40432, 'sites': 30066, 'date': '5 Dec 2026', 'speed_pages': 5071}
VERS = [  # (name, ms per page, fake 404s caught, all made-up caught, everyday pages wrong)
    ('v0.1', 15.401, 149, 4865, 35),
    ('v0.2', 2.151, 162, 4897, 32),
    ('v0.3', 1.677, 173, 4910, 31),
    ('v0.4', 1.697, 173, 4910, 31),
    ('v0.5', 1.674, 174, 4911, 31),
]
VERS_TOTALS = {'fake_404': 232, 'made_up': 5315, 'everyday': 982, 'made_up_with_url': 5159}
VERS_JOBS = {'files': 2000, 'one_core_s': 6.4, 'all_cores_s': 1.8, 'since': 'v0.3'}
# versions:end
NEW03 = [  # (title, one line, code hint lines)
    ('Where the request ended up', 'A redirect to a sign-in, consent, error or home page, a captcha address, '
     'a search that lost its words.', ['check_page(html,', 'url=asked, final_url=landed)']),
    ('What to do next', 'Every verdict says what to do and how sure it is; retry_after comes from the header.',
     ['action: keep  render_js  retry  backoff', 'drop  decompress  stop', 'confidence: high  medium  low']),
    ('Page facts', 'What kind of content came back, where the page says it lives, where it sends you, '
     'how much script it carries.', ['content_kind   canonical_url', 'meta_refresh   script_count']),
    ('Your rules', 'Add your own rules, switch some off, accept a category, e.g. login_wall when you scrape '
     'with an account.', ['extra_signatures=  disable_ids=', 'allow_categories={"login_wall"}']),
    ('Many pages at once', 'Check a whole folder on every core; the results are the same as one by one.',
     ['check_pages(...)', '$ falseok page *.html --jobs 0']),
]
NEW03_RULES = ('And 20 new checks, plus new wording in 15 rules, all from real pages: Anubis, CrowdSec, BunkerWeb, Link11, edge error IDs, '
               'parked domains, maintenance pages.')


def wrap(s, n=35):
    # Split a text into lines of at most n characters, at spaces.
    lines = []
    while len(s) > n:
        i = s.rfind(" ", 0, n + 1)
        lines.append(s[:i])
        s = s[i + 1:]
    return lines + [s]


def pct_text(v):
    # A percentage as the chart prints it: one decimal, a plain 100%.
    return "100%" if v == 100 else f"{v:.1f}%"


NUMBER_WORDS = "Zero One Two Three Four Five Six Seven Eight Nine Ten Eleven Twelve Thirteen Fourteen Fifteen".split()


def ms_text(v):
    # Milliseconds as the chart prints them: "<0.01", 2 decimals under 10, else 1.
    return "<0.01" if v < 0.01 else f"{v:.2f}" if v < 10 else f"{v:.1f}"


def bench(t):
    d = design(t)
    rows = [BENCH_OURS] + [r for _, rs in BENCH for r in rs]
    heads = [("Wrong", "verdicts", False), ("Anti-bot blocks", "caught", True), ("Unusable", "“200 OK” caught", True),
             ("Real pages", "flagged", False)]
    best = [(max if hi else min)(r[i + 1] for r in rows) for i, (_, _, hi) in enumerate(heads)]
    top = [max(r[i + 1] for r in rows) or 1 for i in range(len(heads))]  # each column's bars scale to its largest value
    x0, x1, label_w, cw, gap = 40, 840, 236, 112, 12
    cols = [x0 + label_w + gap + i * (cw + gap) for i in range(len(heads))]
    n = BENCH_SET["tools"]
    b = text(x0, 72, f"Same pages. {NUMBER_WORDS[n] if n < len(NUMBER_WORDS) else n} tools.", 28, d["fg"], 700)
    if "sites" in BENCH_SET:  # a fresh set drawn from a bigger pool, labelled by independent automatic reviewers
        b += text(x0, 102, f"{BENCH_SET['pages']:,} random pages from {BENCH_SET['sites']:,} fresh sites in "
                           f"{BENCH_SET['langs']} languages, labelled by independent automatic reviewers,", 14, d["mut"])
        b += text(x0, 122, "the doubtful ones re-checked blind. Every tool read the same bytes"
                           + ("; falseok also got the requested address." if BENCH_SET.get("address") else "."), 14, d["mut"])
    else:
        b += text(x0, 102, f"{BENCH_SET['pages']:,} saved pages in {BENCH_SET['langs']} languages, from sites sampled off a "
                           f"public top-sites list.", 14, d["mut"])
        b += text(x0, 122, "Every tool read the same bytes. Bars scale to the largest value in each column.", 14, d["mut"])
    b += f'<rect x="{x0}" y="142" width="{x1 - x0}" height="3" fill="{CORNER}"/>\n'
    for cx, (h1, h2, hi) in zip(cols, heads):
        b += text(cx, 170, h1, 12.5, d["fg"], 600) + text(cx, 186, h2, 12.5, d["fg"], 600)
        b += text(cx, 203, "more is better" if hi else "fewer is better", 11, d["mut"], 400, MONO)
    speed = BENCH_OURS[5] is not None  # no speed measured on the set: the ms column is left out
    if speed:
        b += text(x1, 186, "ms / page", 12.5, d["fg"], 600, anchor="end")
    b += text(x0, 203, "bold = best in column", 11, d["mut"], 400, MONO)
    y = 216
    items = [(None, BENCH_OURS)] + [x for g, rs in BENCH for x in [(g, None)] + [(None, r) for r in rs]]
    for group, row in items:
        if group:
            b += f'<rect x="{x0}" y="{y + 14}" width="{x1 - x0}" height="1" fill="{d["rule"]}"/>\n'
            b += text(x0, y + 32, group.upper(), 11, d["mut"], 600, MONO)
            y += 42
            continue
        ours = row is BENCH_OURS
        lines = wrap(row[0], 33)
        rh = 36 if len(lines) == 1 else 20 + 16 * len(lines)
        cy = y + rh / 2
        if ours:
            b += f'<rect x="28" y="{y}" width="{x1 - x0 + 24}" height="{rh}" rx="6" fill="{d["band"]}"/>\n'
            b += ghost(x0, cy - 10, 20 / 64, d["fg"], d["band"])
            b += wordmark(x0 + 26, cy + 6, 17, d["fg"], d["ok"])
        else:
            for j, s in enumerate(lines):
                b += text(x0, cy + 5 + (j - (len(lines) - 1) / 2) * 16, s, 13.5, d["fg"])
        for i, cx in enumerate(cols):
            v, tw = row[i + 1], cw - 54
            b += f'<rect x="{cx}" y="{cy - 4}" width="{tw}" height="8" rx="2" fill="{d["track"]}"/>\n'
            if v:
                b += (f'<rect x="{cx}" y="{cy - 4}" width="{max(2, round(tw * v / top[i], 1))}" height="8" rx="2" '
                      f'fill="{CORNER if ours else d["bar"]}"/>\n')
            b += text(cx + cw, cy + 4.5, pct_text(v), 13, d["fg"], 700 if v == best[i] else 400, MONO, "end")
        if speed:
            b += text(x1, cy + 4.5, ms_text(row[5]), 13, d["fg"], 400, MONO, "end")
        y += rh + 2
    o = BENCH_OURS
    label = (f"Same {BENCH_SET['pages']:,} {'fresh' if 'sites' in BENCH_SET else 'saved'} pages, {n} tools. falseok: wrong verdicts {pct_text(o[1])} (next best "
             f"{pct_text(BENCH_SET['next_best'])}), anti-bot blocks caught {pct_text(o[2])}, unusable 200 OK pages caught "
             f"{pct_text(o[3])}, real pages flagged {pct_text(o[4])}" + (f", {ms_text(o[5])} ms per page." if speed else "."))
    return svg(880, y + 22, label, b, d, rx=14)


def more(t):
    # The five things falseok does besides blocks, one tile each: title, a big figure, its unit, one sentence.
    d = design(t)
    x0, x1, gap, th = 40, 840, 12, 180
    tw = (x1 - x0 - gap * (len(MORE) - 1)) / len(MORE)
    b = text(x0, 72, "More than a block detector", 28, d["fg"], 700)
    b += f'<rect x="{x0}" y="92" width="{x1 - x0}" height="3" fill="{CORNER}"/>\n'
    y = 116
    for i, (title, figure, unit, sentence) in enumerate(MORE):
        x = round(x0 + i * (tw + gap), 1)
        b += f'<rect x="{x}" y="{y}" width="{round(tw, 1)}" height="{th}" rx="10" fill="{d["band"]}"/>\n'
        b += text(x + 14, y + 28, title, 13, d["fg"], 600)
        b += text(x + 14, y + 72, figure, 30, d["ok"], 700, MONO)
        b += text(x + 14, y + 94, unit, 11.5, d["mut"])
        for j, s in enumerate(wrap(sentence, 20)):
            b += text(x + 14, y + 124 + j * 17, s, 12.5, d["fg"])
    label = "More than a block detector: " + "; ".join(f"{a}: {f} {u}" for a, f, u, _ in MORE)
    return svg(880, y + th + 32, label, b, d, rx=14)


def versions(t):
    count = {3: 'Three', 4: 'Four', 5: 'Five', 6: 'Six'}[len(VERS)]
    # The versions side by side on the same fresh set: speed, fake 404s, made-up addresses, everyday pages.
    d = design(t)
    x0, x1, label_w, gap = 40, 840, 236, 12
    cw = (x1 - x0 - label_w - gap * len(VERS)) / len(VERS)
    cols = [round(x0 + label_w + gap + i * (cw + gap), 1) for i in range(len(VERS))]
    tot, (first, last) = VERS_TOTALS, (VERS[0], VERS[-1])
    pct = lambda n, of: 100 * n / of  # noqa: E731
    fast, was, now = round(first[1] / last[1]), round(pct(first[2], tot['fake_404'])), round(pct(last[2], tot['fake_404']))
    b = text(x0, 72, f"{count} versions, the same fresh pages", 28, d["fg"], 700)
    b += text(x0, 100, f"{tot['everyday']} labelled pages and {tot['made_up']:,} made-up addresses from {VERS_SET['sites']:,} "
                       f"sites none of them was tuned on.", 15, d["mut"])
    b += f'<rect x="{x0}" y="118" width="{x1 - x0}" height="3" fill="{CORNER}"/>\n'
    b += (f'<text x="{x0}" y="160" font-family="{SANS}" font-size="22" font-weight="700" fill="{d["fg"]}">'
          f'<tspan fill="{d["ok"]}">{fast}x faster</tspan> than {first[0]}, <tspan fill="{d["ok"]}">{now}%</tspan> '
          f'of fake 404s caught (was {was}%)</text>\n')
    for i, (cx, v) in enumerate(zip(cols, VERS)):
        ours = i == len(VERS) - 1
        b += text(cx, 204, v[0], 17, d["ok"] if ours else d["fg"], 700, MONO)
    y = 216
    rows = [("Speed per page", "one core, less is better"), ("Fake 404s caught", f"made-up addresses that answer 200 OK"),
            ("All made-up addresses caught", f"of {tot['made_up']:,}"),
            ("Everyday pages right", f"{tot['everyday']} random fresh pages"),
            ("Many pages at once", f"{VERS_JOBS['files']:,} files, --jobs, since {VERS_JOBS['since']}")]
    for r, (title, sub) in enumerate(rows):
        rh = 62
        b += f'<rect x="{x0}" y="{y}" width="{x1 - x0}" height="1" fill="{d["rule"]}"/>\n'
        cy = y + rh / 2
        b += text(x0, cy - 2, title, 15, d["fg"], 600) + text(x0, cy + 17, sub, 13, d["mut"])
        for i, (cx, v) in enumerate(zip(cols, VERS)):
            ours = i == len(VERS) - 1
            ink, weight = (d["ok"], 700) if ours else (d["fg"], 400)
            if r in (0, 1):  # bars: speed scaled to the slowest, fake 404s to 100%
                val = v[1] if r == 0 else pct(v[2], tot['fake_404'])
                tw = cw - 78
                full = first[1] if r == 0 else 100
                b += f'<rect x="{cx}" y="{cy - 10}" width="{round(tw, 1)}" height="8" rx="2" fill="{d["track"]}"/>\n'
                b += (f'<rect x="{cx}" y="{cy - 10}" width="{max(2, round(tw * val / full, 1))}" height="8" rx="2" '
                      f'fill="{CORNER if ours else d["bar"]}"/>\n')
                b += text(round(cx + cw, 1), cy - 1, f"{ms_text(val)} ms" if r == 0 else pct_text(val), 15, ink, weight,
                          MONO, "end")
                note = f"{1000 / v[1]:,.0f} pages / s" if r == 0 else f"{v[2]} of {tot['fake_404']}"
                b += text(cx, cy + 17, note, 13, d["mut"], 400, MONO)
            elif r in (2, 3):
                val = pct(v[3], tot['made_up']) if r == 2 else 100 - pct(v[4], tot['everyday'])
                b += text(cx, cy + 3, pct_text(val), 20, ink, weight, MONO)
                if r == 2 and ours:
                    b += text(round(cx + cw, 1), cy + 22, f"{pct_text(pct(tot['made_up_with_url'], tot['made_up']))} with final_url",
                              13, d["ok"], 600, MONO, "end")
            elif ours:
                j = VERS_JOBS
                b += text(round(cx + cw, 1), cy + 3, f"{j['one_core_s']:g} s → {j['all_cores_s']:g} s", 18, ink, weight, MONO, "end")
                b += text(round(cx + cw, 1), cy + 22, f"{j['one_core_s'] / j['all_cores_s']:.1f}x more on all cores", 13, d["mut"], 400, SANS, "end")
            elif v[0] >= VERS_JOBS['since']:
                pass  # --jobs exists from that version on: one figure, drawn under the newest
            else:
                b += text(cx, cy + 3, "–", 18, d["mut"], 400, MONO)
        y += rh
    b += f'<rect x="{x0}" y="{y}" width="{x1 - x0}" height="1" fill="{d["rule"]}"/>\n'
    right = [100 - pct(v[4], tot['everyday']) for v in VERS]
    for k, s in enumerate((
            f"Everyday pages: all {count.lower()} get {pct_text(min(right))} to {pct_text(max(right))} right; the differences there are "
            f"small. Labels by three independent",
            f"reviewers, the hardest 144 re-checked by hand. Speed: verdict only, one core, {VERS_SET['speed_pages']:,} saved "
            f"pages. Measured {VERS_SET['date']}.")):
        b += text(x0, y + 28 + k * 19, s, 13, d["mut"])
    label = (f"{count} versions on the same fresh pages: {last[0]} is {fast}x faster than {first[0]} "
             f"({ms_text(first[1])} to {ms_text(last[1])} ms per page) and catches {now}% of fake 404s (was {was}%).")
    return svg(880, y + 28 + 19 + 26, label, b, d, rx=14)


def answer(t):
    """The three questions of check_answer: what was asked, what came back with 200 OK, the verdict."""
    cases = [("flights JFK to LHR", ["Find cheap flights", "Where from?", "Where to?", ""], "Is it your page?", "wrong_page", "never names JFK or LHR"),
             ("engineer jobs in Milano", ["Network Engineer II · Rockdale, TX", "Field Engineer · Burlington, TX", "Data Engineer · Milano, TX", "+ 27 more in Texas"],
              "Is it what you asked for?", "wrong_rows", "30 of 30 in another country"),
             ("reviews of one product", ["24,750 reviews", "", "rows your parser took", "0"], "Is it all of it?", "missing_rows", "24,750 announced, 0 taken")]
    body = text(28, 46, "A real page can still be the wrong answer.", 24, t["fg"], 700)
    for i, (asked, lines, question, verdict, why) in enumerate(cases):
        x = 28 + i * 280
        body += (f'<rect x="{x}" y="68" width="264" height="262" rx="14" fill="{t["card"]}" stroke="{t["rule"]}"/>\n'
                 + text(x + 16, 96, "asked: " + asked, 12, t["mut"], family=MONO)
                 + f'<rect x="{x + 16}" y="108" width="62" height="22" rx="11" fill="{t["chip"]["ok"][0]}"/>\n'
                 + text(x + 47, 123, "200 OK", 12, t["chip"]["ok"][1], 700, anchor="middle"))
        for n, line in enumerate(lines):
            body += text(x + 16, 156 + n * 22, line, 14 if n or i == 1 else 15, t["fg"], 400 if n or i == 1 else 700)
        body += (f'<path d="M{x} 244 H{x + 264}" stroke="{t["rule"]}"/>\n' + text(x + 16, 268, question, 14, t["fg"], 700)
                 + text(x + 16, 291, verdict, 16, t["acc"], 700, family=MONO) + text(x + 16, 312, why, 13, t["mut"]))
    return svg(880, 350, "Three real pages, all 200 OK, all the wrong answer: a start page in place of a flight search (wrong_page), jobs in Milano, "
                         "Texas in place of Milano (wrong_rows), 24,750 reviews announced and 0 taken (missing_rows)", body, t)


def new03(t):
    # What 0.3 adds, one row each: title and one line on the left, a short code hint in a terminal box on the right.
    d = design(t)
    x0, x1, cx, gap = 40, 840, 470, 10
    b = text(x0, 72, "New in 0.3", 28, d["fg"], 700)
    b += f'<rect x="{x0}" y="92" width="{x1 - x0}" height="3" fill="{CORNER}"/>\n'
    y = 116
    for title, line, code in NEW03:
        desc = wrap(line, 54)
        rh = max(52 + 17 * (len(desc) - 1) + 18, 20 * len(code) + 18 + 24)
        b += f'<rect x="{x0}" y="{y}" width="{x1 - x0}" height="{rh}" rx="10" fill="{d["band"]}"/>\n'
        b += text(x0 + 18, y + 30, title, 16, d["fg"], 700)
        for j, s in enumerate(desc):
            b += text(x0 + 18, y + 52 + j * 17, s, 13.5, d["mut"])
        bh = 20 * len(code) + 18
        b += (f'<rect x="{cx}" y="{y + (rh - bh) / 2}" width="{x1 - 12 - cx}" height="{bh}" rx="8" '
              f'fill="{d["term"]}" stroke="{d["term_edge"]}"/>\n')
        for k, s in enumerate(code):
            ink = d["term_mut"] if s.startswith("$") else d["term_fg"]
            b += text(cx + 16, y + (rh - bh) / 2 + 23 + k * 20, s, 13.5, ink, 400, MONO)
        y += rh + gap
    for k, s in enumerate(wrap(NEW03_RULES, 96)):
        b += text(x0, y + 22 + k * 21, s, 15, d["fg"], 500)
    label = "New in 0.3: " + "; ".join(f"{a}: {s}" for a, s, _ in NEW03) + " " + NEW03_RULES
    return svg(880, y + 22 + 21 * len(wrap(NEW03_RULES, 96)) + 14, label, b, d, rx=14)


def social(d):
    # The 1280x640 card GitHub shows when the repo link is shared; always dark.
    b = f'<rect width="1280" height="640" fill="{d["bg"]}"/>\n'
    b += ghost(88, 178, 232 / 64, d["fg"], d["bg"])
    b += wordmark(376, 168, 40, d["fg"], CORNER)
    b += headline(376, 268, 82, 84, d["fg"])
    b += text(376, 412, "Block pages, login walls and empty shells", 28, d["mut"])
    b += text(376, 450, "that arrive as a success.", 28, d["mut"])
    b += f'<rect x="88" y="528" width="1104" height="3" fill="{CORNER}"/>\n'
    b += text(88, 572, "pip install falseok", 20, d["mut"], 400, MONO)
    b += text(1192, 572, "github.com/benchmarked-hq/falseok", 20, d["mut"], 400, MONO, "end")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="640" viewBox="0 0 1280 640" role="img" '
            f'aria-label="falseok: catch the 200 OK that isn’t">\n{b}</svg>\n')


PIECES = {"bench": bench, "more": more, "hero": hero, "verdicts": verdicts, "terminal": terminal,
          "versions": versions, "new03": new03, "answer": answer}

if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for name, draw in PIECES.items():
        for theme, t in THEMES.items():
            (OUT / f"{name}-{theme}.svg").write_text(draw(t), "utf-8")
    tmp = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp())
    tmp.mkdir(parents=True, exist_ok=True)
    (tmp / "social-preview.svg").write_text(social(DESIGN["dark"]), "utf-8")
    subprocess.run([shutil.which("rsvg-convert") or "rsvg-convert", "-w", "1280", "-h", "640",
                    "-o", str(OUT / "social-preview.png"), str(tmp / "social-preview.svg")], check=True)
    print(f"{len(PIECES) * len(THEMES)} files and social-preview.png in {OUT}")
