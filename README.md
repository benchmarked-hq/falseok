<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/falseok-dark.svg">
    <img src="assets/falseok-light.svg" alt="falseok" width="120">
  </picture>
</p>

<h1 align="center">falseok</h1>
<p align="center"><b>Catch the 200 OK that isn't.</b></p>

Most scraping failures don't raise an error. The server answers `200 OK`, but the page is a captcha, a
"Just a moment..." check, a login wall, or an app that never rendered. Your scraper saves it, and the next day the
table has 300 rows instead of 2,000, or half the prices are blank. Nobody notices for a week.

`falseok` looks at what you got and tells you, in plain words:

- **page:** is this HTML real content, or a block page in disguise? Which kind, and why.
- **data:** did today's run silently lose rows or fields compared to the last good one?

Pure Python, no dependencies, works with any scraper (requests, Scrapy, Playwright, Selenium, anything that gives
you HTML or JSON/CSV). It only *recognises* blocks; it does not try to get around them.

## Install

```bash
pip install falseok
```

## Try it in 5 seconds

```bash
echo '<title>Just a moment...</title>' | falseok page -
```
```
challenge [Cloudflare]: cf-just-a-moment (title: "Just a moment...")
```

## Check pages

```bash
falseok page product.html
falseok page pages/*.html --status 200
falseok page page.html --json
```

```
block_akamai_refresh.html: challenge [Akamai]: akamai-bm-verify (html: "bm-verify=")
block_continue_shopping.html: soft_block: continue-shopping (text: "Click the button below to continue shopping")
block_datadome.html: challenge [DataDome]: datadome (html: "captcha-delivery.com")
ok_product.html: ok: no block signal found
shell_js_app.html: empty_shell: too-little-text (0 chars of text, 2 scripts: an app that never rendered)
soft404_german.html: soft_404: not-found-title (title: "nicht gefunden")
```

| verdict | what it means |
|---|---|
| `ok` | no block signal found |
| `not_html` | binary or compressed data, not a page |
| `challenge` | an anti-bot check page (the vendor is named when it is visible in the HTML) |
| `captcha` | a captcha in place of the content |
| `rate_limited` | "too many requests", or HTTP 429 |
| `login_wall` | you need to sign in to see this |
| `consent_wall` | a consent page in place of the content |
| `soft_block` | "access denied", "continue shopping", "something went wrong" served as 200 |
| `soft_404` | 200, but the page says it does not exist |
| `empty_shell` | empty response, a saved redirect, or a JavaScript app with no content |
| `http_error` | you passed `--status` 4xx/5xx and no other signal was found |

## Check data

```bash
falseok data today.json --vs yesterday.json
```
```
PROBLEM: 131 rows (before: 200)
  - duplicates: 10 of 131 rows are exact repeats (8%)
  - block_text: 1 row contains block-page text, e.g. title = "Just a moment..."
  - rows_dropped: 131 rows, was 200 (-34%)
  - field_emptied: salary: 0% empty before, 62% now
```

Reads JSON (a list, or an object holding one), JSON Lines and CSV. It finds lost rows, fields that went empty or
disappeared, fields that suddenly hold the same value in every row, changed types, duplicates, and block-page text
that got parsed as data. Without `--vs` it checks the file on its own.

## Use it in a cron job or CI

The exit code is `0` when all is fine, `1` when something is wrong, `2` when the input could not be read:

```bash
falseok data out/today.jsonl --vs out/last_good.jsonl && cp out/today.jsonl out/last_good.jsonl
```

## Use it from Python

```python
import falseok

r = falseok.check_page(html, status=200)   # html can be text or the raw bytes you received
if not r.ok:
    print(r.verdict, r.reason)   # captcha robot-check-title (title: "Robot Check")

report = falseok.compare(rows_today, rows_yesterday)
for issue in report.issues:
    print(issue.kind, issue.message)
```

## How we tested it

- **530 real pages:** 451 that our own scrapers saved, plus the home pages of 79 well-known sites fetched once from a
  home connection (33 of them refused us at the first request). Every block page we found among them is caught, and no real
  page is flagged.
- **A stress suite of 1,476 tests** written to break it: random bytes, 50 MB pages, unclosed tags, every
  rule's wording hidden in long real pages, CSV files from European Excel, JSON nested three levels down, a million
  rows. The first run found 107 failures; all are fixed and stay in the suite.
- Runs on Linux, macOS and Windows, Python 3.10 to 3.14, on every change.

The full story, with numbers, is in [docs/testing.md](docs/testing.md).

## Where the signatures come from

Every rule lives in one file, [`src/falseok/signatures.json`](src/falseok/signatures.json): a pattern, where to
look (title, visible text or raw HTML), and the category. Most come from block pages our own production scrapers
received with `200 OK`; the test pages in [`tests/pages`](tests/pages) are rebuilt from those cases, with identifiers
removed.

Some markers sit on normal pages too (bot-vendor scripts, captcha scripts on signup forms, cookie banners). Those rules
carry `max_text`: they only count on short pages, where there is no real content around them. The tests keep a
"real page" full of such traps, so a new rule cannot bring old false alarms back.

**Seen a block page falseok missed?** Open a pull request with one entry in `signatures.json` and a small cleaned
page in `tests/pages`. That is the whole contribution; the steps are in [docs/contributing.md](docs/contributing.md).

## Documentation

[How it works](docs/how-it-works.md) · [Verdicts](docs/verdicts.md) · [Data checks](docs/data-checks.md) ·
[Signatures](docs/signatures.md) · [Testing](docs/testing.md) · [Known limits](docs/limits.md) ·
[Contributing](docs/contributing.md)

## Run the tests

```bash
python -m unittest discover -s tests
```

## License

MIT. Made by [Benchmarked](https://benchmarked.website), where we measure data tools against the most used
alternatives on price, speed and output.
