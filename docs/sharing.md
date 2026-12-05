# Report and badge

Two optional files you can make from a run of `falseok page`: one HTML page to share, and a README badge. Both are
separate files you choose to make. falseok never writes anything into your data, your pages or your results.

## The report

```bash
falseok page pages/*.html --json > results.json
falseok report results.json -o report.html --title "Shop crawl, 5 Dec"
```

One self-contained HTML file: how many pages were checked and how many are usable, how many verdicts were `high`
confidence, a bar per verdict, and a table of the pages that are not usable (page, verdict, confidence, why, what to
do; the first 500, the rest counted in one line). It follows light and dark mode.

It loads nothing from the network: no fonts, images, scripts or tracking, and its content security policy forbids it.
Its only links are the footer's links to the falseok repository. The same input gives the same bytes (the time is
passed in by the command line).

In Python:

```python
falseok.write_report(results, "report.html", title="Shop crawl")   # results: check_page results or their dicts
html = falseok.build_report(results)
numbers = falseok.summary(results)   # checked, usable, usable_percent, high_confidence, verdicts, not_ok rows
```

## The badge

```bash
falseok badge results.json            # writes falseok-badge.svg, prints the README line
falseok badge                         # without results: a plain "falseok | checked" badge
```

```
[![checked with falseok: 1,240 pages · 97% usable](falseok-badge.svg)](https://github.com/benchmarked-hq/falseok)
```

A small SVG ("falseok | 1,240 pages · 97% usable", or "falseok | checked") that loads nothing. Add it to your README
only if you want to; nothing adds it for you. In Python: `falseok.badge_svg(checked, usable)` and
`falseok.badge_markdown(checked, usable, image=..., link=...)`.

## The one hint line

After a run of 100 pages or more, in text mode on a terminal, `falseok page` prints one line on stderr that says how
to make a report. It is never printed with `--json`, into a pipe or a file, or for smaller runs. `FALSEOK_QUIET=1`
hides it.

The report and the badge are in the Python package only for now.
