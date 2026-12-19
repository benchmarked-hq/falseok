# Stop a run that has gone bad: the run brake

When a site starts refusing a scraper, every page after that is useless. `RunStats` counts ok and not-ok pages, per
site over its last pages and for the whole run, and says when the share of not-ok pages goes over your limit. It only
measures: what to do next (pause, look at the pages, stop) is your call.

```python
from falseok import RunStats, check_page

stats = RunStats(window=50, min_pages=20)
for url, html in pages:
    stats.add(check_page(html, url=url), url)
    if stats.tripped(0.3):                   # [(host, rate, pages)] for sites over 30% not ok
        break
stats.rate(), stats.rate("shop.example"), stats.to_dict()
```

```js
const { RunStats, checkPage } = require("falseok");

const stats = new RunStats(50, 20);
stats.add(checkPage(html, { url }), url);
stats.tripped(0.3);   // [[host, rate, pages], ...], the worst first
```

- `add(result, url=None)`: the site comes from `url`, else from the result's `final_url` / `url` when it has one (a
  dict you built with those keys; JavaScript also reads `finalUrl`). falseok's own results carry no address, so pass
  `url`: a page with no address counts in the totals only. Results may be objects or the dicts of `falseok page --json`.
- `rate(host=None)`: the whole run, or one site's window; `0.0` with no pages. `hosts()`: the sites followed.
- `tripped(limit)`: sites with at least `min_pages` pages in their window whose share of not-ok pages is over `limit`.
  `limit` must be a number (not a bool, not NaN): anything else is a `TypeError`, in both languages.
- `window` and `min_pages`: whole numbers from 1 to 1,000,000 (`50.0` counts as `50`); else `ValueError` (JS:
  `RangeError`). An address given as bytes is read as UTF-8 text.
- Cost: O(1) per page; at most `window` entries per site, filled as pages arrive, and 10,000 sites (the least recently
  seen is dropped).

## Command line

```
falseok page pages/*.html --urls urls.txt --fail-rate 0.3 [--fail-rate-min 20]
```

`--brake-rate` and `--fail-rate` are equivalent. After the run, when more than that share of pages was not ok, one line per site goes to stderr and the exit code is
**3** (`falseok: fail rate over 0.3 for shop.example: 31 of the last 50 pages not ok`). Per site over its last 50 pages
when `--url` / `--urls` give addresses; else, or when no single site has enough pages, over the whole run
(`... for all pages: 12 of 25 not ok`). `--fail-rate-min` (default 20) is the pages a site, or the run, needs first.
The limit must be between 0 and 1. Exit codes: 0 all ok, 1 a page not ok, 2 an unreadable file or a bad option,
3 the brake tripped (it wins over 1, while 2 wins over 3). Without `--fail-rate` nothing changes. Same in the JavaScript command.

## Attempts and final outcomes

```python
stats.add(challenge, url, kind="detail", request_id="q7")
stats.finalize("q7", validated_result)
print(stats.summary())
```

```js
stats.add(challenge, url, { kind: "detail", requestId: "q7" });
stats.finalize("q7", validatedResult);
console.log(stats.summary());
```

Use a distinct ID for each pending request. Calls without an ID count immediately, even at the same URL.
With an ID, only the last attempt and whether any attempt failed need to be kept. Finalize once per ID,
passing the final result or omitting it to count the last attempt.

Attempts added with `request_id` (JavaScript `requestId`) and never finalized count only in
`summary()["pending"]`, once per outstanding ID. They contribute nothing to any other count, report or brake rate.
**Finalize every ID before reading the brake or deciding the exit code.** Finalizing an unknown or already finalized
ID raises `ValueError` in Python and `Error` in JavaScript. The message includes the ID.

An eventual success after a failure counts once as usable and increments `recovered`. A final failure counts once.
The summary adds `pending`, `recovered`, `verdicts` and `kinds` to the window counts.
Keep kind names to a small set such as `detail` and `search`. The default label is `default`.
Pass the stats object to `build_report` or `buildReport` for aggregate totals without individual page rows.
Storage also grows with outstanding IDs and distinct labels.
