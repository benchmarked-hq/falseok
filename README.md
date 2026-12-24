<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/benchmarked-hq/falseok/main/assets/hero-dark.svg">
    <img src="https://raw.githubusercontent.com/benchmarked-hq/falseok/main/assets/hero-light.svg" alt="falseok: catch the 200 OK that isn't" width="880">
  </picture>
</p>

**Your scraper didn't fail. It succeeded at saving a captcha.**

`falseok` tells you when a scraped page that came back `200 OK` is really a block, a login wall or an empty shell,
and when today's dataset quietly broke.

```bash
pip install falseok
printf '<title>Just a moment...</title>' | falseok page -
```

```text
challenge [Cloudflare]: cf-just-a-moment (title: "Just a moment...") -> stop (high confidence)
```

This example exits **1**. Exit **0** means all inputs passed, **1** means a check failed,
**2** means a bad option or input error and **3** means the run brake tripped.
`falseok run` keeps your command's own exit code. An input error takes precedence over the brake. A failed page below the brake threshold still gives 1.

An `ok` verdict means the check found no failure. A short page can have `medium` confidence.
The other verdicts are `challenge`, `captcha`, `rate_limited`, `login_wall`, `consent_wall`, `soft_block`,
`soft_404`, `empty_shell`, `http_error`, `not_html`, `invalid_payload` and `missing_content`; `check_answer` adds
`wrong_page`, `wrong_rows` and `missing_rows`.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/benchmarked-hq/falseok/main/assets/answer-dark.svg">
    <img src="https://raw.githubusercontent.com/benchmarked-hq/falseok/main/assets/answer-light.svg" alt="Three real pages, all 200 OK, all the wrong answer: a start page in place of a flight search, jobs in Milano, Texas in place of Milano, 24,750 reviews announced and none taken" width="880">
  </picture>
</p>

**A real page can still be the wrong answer.** Tell falseok what you asked for and what your parser took:

```python
falseok.check_answer(html, url=url, rows=rows, asked="engineer", place="Milano", limit=30)
# wrong_rows: 30 of 30 rows are in another country than "Milano", e.g. "Rockdale, TX"
falseok.check_answer(html, url=url, rows=[], asked="Slack", limit=20, total="ratingCount")
# missing_rows: the page announces 24,750, 0 taken of the 20 wanted
falseok.check_answer(html, url=url, rows=0, asked=["JFK", "LHR"])
# wrong_page: the page never names "JFK" or "LHR"
```

All three are real, all three came back `200 OK` with nothing in the log: [is it your answer?](https://github.com/benchmarked-hq/falseok/blob/main/docs/answer.md)

How far to trust `wrong_page`: one search on each of two sets of sites falseok had never seen, 0 rows taken,
with the code and the conditions fixed before each.

| | set 1: 1,196 sites | set 2: 1,026 sites |
|---|---:|---:|
| the site ignored the search and sent another page: caught | 89 of 111 | 82 of 108 |
| a real results page called `wrong_page` | 12 of 954 (1.3%) | 4 of 816 (0.5%) |

Set 1 missed the limit we had set ourselves, 1%. A plain `"word" in html` catches fewer of those sites (60 and 55) and flags
more real pages (16 and 9), but it is better at spotting the home page or the answer to another search: over all wrong
answers, 3.0% and 3.9% get past it, 5.4% and 6.6% past falseok. [All the figures](https://github.com/benchmarked-hq/falseok/blob/main/docs/answer.md#measured)

**Or put it in front of the scraper you already have**, in Python or Node, with nothing to change in its code:

```bash
falseok run --data products.json python scraper.py
```

```text
60 rows saved, no errors

falseok run: 64 responses from 1 site, 9 not the page although the status said OK
  shop.example: 64 responses, 9 false OK (7 soft_block, 2 challenge [Akamai]), the first at response 3, 3.8 s into the run
products.json: 7 of 60 rows came from a page that was not real
    row 2: https://shop.example/dp/B0G3Y6559R  soft_block; empty here: price, rating, brand
    ...
```

A real run of a 25-line scraper, shortened, with the shop's name changed: [falseok run](https://github.com/benchmarked-hq/falseok/blob/main/docs/run.md).

```bash
falseok page product.html --status 200 --expect 'Add to cart'
falseok api answer.json --expect-keys items.0.id
falseok data today.json --vs yesterday.json --min-rows 100 --require price
```

Text expectations search the source, including scripts. The path `items` accepts an empty array.
Use `items.0.id` to require an ID on the first item.

With `--json`, read `results` and `errors` as arrays even for a single file.
The envelope includes `schema_version` (1), `falseok_version` and `summary`. For example,

```bash
printf '[]' | falseok api - --json
```

Python and JavaScript (`npm install falseok`, the same commands and the same answers), zero dependencies, works with whatever fetches
your pages. It recognises blocks. It never tries to get around them.

In a scraper, in three lines (Python 3.10+ or Node 18+; `check_response` takes the response of requests, httpx,
aiohttp or scrapy, `checkFetch` the one of `fetch`):

```python
from falseok import check_response
r = check_response(resp)            # no network, just reads what you downloaded
print(r.ok, r.verdict, r.action)    # False challenge stop   (a normal page: True ok keep)
```

<p align="center">
  <img src="https://raw.githubusercontent.com/benchmarked-hq/falseok/main/assets/flow.png" alt="Where falseok sits: while you scrape, check_response gives a verdict and an action (keep, retry, back off, stop); after the run, falseok data compares today.jsonl with last_good.jsonl and ends ok, or with exit code 1 so you keep yesterday's file" width="880">
</p>

Latest release: **1.0.1** (24 Dec 2026), a faster `check_answer` that finds a total you name beside a list of tags. New in 1.0: `check_answer` tells a real page that is not your answer, `falseok run` goes in front of any scraper, and verdicts, fields and exit codes stay put. [What's new](https://github.com/benchmarked-hq/falseok#whats-new) · [What 1.0 promises](https://github.com/benchmarked-hq/falseok/blob/main/docs/stability.md) · [Changelog](https://github.com/benchmarked-hq/falseok/blob/main/CHANGELOG.md)

No install: the same check runs as a free actor on the Apify Store. Paste a list of URLs and get a verdict for each one:
[Blocked Page & Fake 200 OK Checker](https://apify.com/benchmarked/blocked-page-checker).

For AI agents: [falseok-mcp](https://github.com/benchmarked-hq/falseok-mcp), an MCP server with the same checks
(`npx -y falseok-mcp`). In GitHub Actions: [falseok-action](https://github.com/benchmarked-hq/falseok-action) fails
the build when your scraper starts saving block pages.

We run it ourselves: every [Benchmarked scraper on the Apify Store](https://apify.com/benchmarked) passes each page
and API answer it reads through falseok and saves the counts with the run.

## Twelve tools, the same fresh pages

<!-- bench:start -->
<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/benchmarked-hq/falseok/main/assets/bench-dark.svg">
    <img src="https://raw.githubusercontent.com/benchmarked-hq/falseok/main/assets/bench-light.svg" alt="Twelve tools on the same 4,200 fresh pages, with the requested address given: falseok gave a wrong verdict on 1.9% of them, the next best tool on 7.6%; falseok caught 99.4% of the anti-bot blocks and 81.5% of the unusable 200 OK pages, and flagged 0.6% of the real pages" width="880">
  </picture>
</p>

The 0.9 benchmark set: 4,200 pages on 3,378 sites in 37 languages, drawn at random from 7,385 fresh pages that no earlier table, test or rule had used. The conditions (what counts as wrong, which rows are shown, which truth is the headline) were written down and the code was frozen before any tool scored any of these pages; the sample was drawn and labelled after that, by reviewers who never saw falseok's output. Two independent automatic reviewers from two vendors labelled every page and a third settled their disagreements, so a page counts when at least two gave it the same label; pages that came back `404` or `410` count as refusals without review. Then every page with no majority label, every page where a label disagreed with a verdict of falseok 0.8.2, falseok 0.9.2 or the next best tool, and 100 random pages were re-judged blind by stronger automatic reviewers: 460 pages; of the 416 that already had a majority label, 41 changed.

**With the address given.** Every tool judged the same bytes, with the status code and the response headers. falseok also got the address that was requested and the address the request ended at (`url` and `final_url`, what `check_response` fills in from your HTTP client). None of the other tools judges a page by the address that was requested. A made-up address on a real site (a path that cannot exist) answered with a normal status counts as unusable for every tool, whatever the page looks like: the caller asked for a page that does not exist and got something else; 14 such pages were labelled real by the reviewers. 4,198 pages got a label: 2,919 real, 512 anti-bot blocks, 560 other refusals, 207 empty. 336 of the 1,279 unusable pages came back without an error status; the table calls them "200 OK". A wrong verdict is an unusable page let through or a real page flagged, out of all 4,198.

<details>
<summary>The same figures as a table</summary>

| tool | wrong verdicts | blocks caught | unusable "200 OK" caught | real pages flagged | other refusals caught | empty pages caught |
|---|---:|---:|---:|---:|---:|---:|
| **falseok** | **1.9%** | **99.4%** | **81.5%** | 0.6% | **93.6%** | **88.9%** |
| *Built for the same job* | | | | | | |
| a Rust scraper's anti-bot classifier | 15.0% | 94.5% | 33.0% | 0.1% | 13.0% | 46.9% |
| the blocked-page detector of a popular Python crawler | 15.0% | 94.3% | 33.0% | 0.1% | 13.0% | 46.9% |
| a new Python response classifier | 21.5% | 62.9% | 19.3% | 0.4% | 2.9% | 24.2% |
| the most used anti-bot detector, JavaScript | 23.3% | 56.2% | 4.2% | **0.0%** | 0.7% | 5.3% |
| a Rust challenge detector | 37.5% | 65.4% | 10.4% | 26.0% | 20.2% | 7.2% |
| *Rules inside scraping frameworks* | | | | | | |
| the ban rule of the most used proxy-rotation add-on | 7.6% | 95.3% | 5.7% | **0.0%** | 81.4% | 8.7% |
| the blocked-request rule of a major crawling framework | 19.0% | 92.4% | 0.6% | **0.0%** | 1.2% | 1.0% |
| the challenge checks of the most used Cloudflare library | 30.5% | 0.0% | 0.0% | **0.0%** | 0.0% | 0.0% |
| *One-line checks* | | | | | | |
| status-code check (4xx/5xx = bad) | 8.0% | 95.1% | 0.0% | **0.0%** | 81.4% | 0.0% |
| page-size check (under 10 KB = bad) | 13.1% | 88.7% | 51.8% | 1.8% | 36.6% | 60.9% |
| keyword search (captcha, blocked, access denied...) | 63.6% | 77.5% | 49.4% | 76.6% | 63.9% | 43.0% |

Bold is the best value in a column.

</details>

| from the page alone (no address given, labels as reviewed) | wrong verdicts | blocks caught | unusable "200 OK" caught | real pages flagged |
|---|---:|---:|---:|---:|
| **falseok** | 2.2% (93 of 4,198) | 99.4% | 245 of 322 (76.1%) | 16 of 2,933 (0.5%) |
| the next best tool | 7.2% (304 of 4,198) | 95.3% | 19 of 322 (5.9%) | 1 of 2,933 (0.0%) |

falseok gave a wrong verdict on 1.88% of the labelled pages (79 of 4,198); the next best tool, the ban rule of the most used proxy-rotation add-on, on 7.58% (318); the best tool built for the same job on 14.96%: **4.0 times fewer** wrong verdicts than the next best. Without the address, from the page alone, falseok is wrong on 2.22% (93), the next best tool on 7.24%. This is a new sample, so the figures differ from those of earlier tables: every fresh set brings its own mix of sites, languages and hard pages, and the comparison that holds is the one between tools measured on the same pages.

Measured with 0.9.2, code frozen. On this set 0.9.2 and 0.8.2 differ by one page (79 against 80 wrong verdicts with the address given; the same verdicts from the page alone), so this table does not show 0.9 to be more accurate than 0.8: what 0.9 changes is in [what's new](https://github.com/benchmarked-hq/falseok#whats-new). No speed column this time: speed was not measured on this set.

Some of these tools were built for a narrower job (only Cloudflare challenges, only status codes, only anti-bot vendors); the [benchmark](https://github.com/benchmarked-hq/falseok/blob/main/docs/benchmark.md) quotes what each one claims to catch, with 95% confidence intervals.

"Other refusals" are pages not found, server errors, login-only pages and the like. Most of them carry an error status, which is why a plain status check does well there (81.4%) and catches no empty page at all.

**Where falseok loses: real pages flagged.** It flagged 17 of 2,919 real pages (0.6%). Three tools flagged none, two more flagged a single page. The tools with zero false alarms judge only the status code or a few known signatures, or decline to judge many pages, and they catch 0 to 2 of the 336 unusable pages that came back without an error status; falseok caught 274.

**What it missed:** 3 of the 512 blocks.
<!-- bench:end -->

**What is inside "unusable 200 OK".** Those 336 pages are three different things, and falseok is not equally good at them:

| came back without an error status | caught from the page alone | with `url` and `final_url` |
|---|---:|---:|
| an anti-bot block | 22 of 25 (88.0%) | 22 of 25 (88.0%) |
| an empty page | 184 of 207 (88.9%) | 184 of 207 (88.9%) |
| another refusal dressed as a normal page (not found, sign-in only, an error) | 39 of 90 (43.3%) | 68 of 104 (65.4%) |

The last row is where a single page runs out: a dead address answered with a page that looks like the rest of the site
cannot be told from a real page without knowing the site. Passing `url` and `final_url` catches more of them (the
second column also counts the 14 made-up addresses that came back as a real-looking page). The
[site memory](https://github.com/benchmarked-hq/falseok#remember-the-site) and the probe added in 0.6 are for the rest: [what's new](https://github.com/benchmarked-hq/falseok#whats-new).

The first five versions on an earlier fresh set and its made-up addresses:

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/benchmarked-hq/falseok/main/assets/versions-dark.svg">
    <img src="https://raw.githubusercontent.com/benchmarked-hq/falseok/main/assets/versions-light.svg" alt="Five versions on the same fresh pages (982 labelled pages and 5,315 made-up addresses): 0.5 checks a page in 1.67 ms (0.1: 15.4 ms, 0.2: 2.15 ms, 0.3: 1.68 ms, 0.4: 1.70 ms), catches 75.0% of the made-up addresses that answer 200 OK (0.1: 64.2%, 0.2: 69.8%, 0.3 and 0.4: 74.6%) and gets 96.8% of everyday pages right (0.1: 96.4%)" width="880">
  </picture>
</p>

## What's new

### 1.0.1 (24 Dec 2026)

- **Cut lists are found again when you name the total.** With `total="reviewsCount"`, 2 reviews taken where 10 were asked is
  `missing_rows` on 25 of 25 answers of one site; 1.0.0 missed them all, because that total stood beside a list of tags.
- **`check_answer` is faster on long pages:** 1 million characters in 124 ms instead of 206 in Python, 38 instead of 101 in
  JavaScript. On 7,308 pages every other verdict is the same.

### 1.0.0 (24 Dec 2026): is it your answer?

- **`check_answer`: the page is real, but is it yours?** A start page in place of your search, jobs from Milano, Texas,
  a page that says 24,750 reviews when your parser took 0: [is it your answer?](https://github.com/benchmarked-hq/falseok/blob/main/docs/answer.md),
  with what it catches, what it misses and where a plain word check does better.
- **`falseok run python scraper.py`.** Your scraper runs as it is, in Python or Node; falseok judges every response it
  gets and lists the rows that came from block pages: [falseok run](https://github.com/benchmarked-hq/falseok/blob/main/docs/run.md).
- **A promise.** Verdicts, actions, result fields, exit codes, the JSON output and the memory files stay the same through
  every 1.x release, and a test in each language guards the list: [what 1.0 promises](https://github.com/benchmarked-hq/falseok/blob/main/docs/stability.md).
- **Say what a good run holds.** `falseok data today.json --min-rows 100 --require price --require salary:0.8` fails a
  run that brought too few rows or left a field empty, with no earlier run to compare to.
- **The dataset check in JavaScript.** `npx falseok data` and `compare()` give the same answers as Python.
- **A run that found nothing no longer passes.** `{"hotels": [], "count": 0}` used to count as one good row.
- **CSV files read right.** A quoted cell with doubled quotes far into the file was cut at its comma; one real file of
  1,000 rows was read as 3,704.
- **JSON errors through `check_response`:** `{"error": "quota"}` with status 200 is no longer `ok`.

The page rules are those of 0.9.2, and every result on the 4,200 benchmark pages is identical, so the table above holds
for 1.0. Two changes can break a script: [changelog](https://github.com/benchmarked-hq/falseok/blob/main/CHANGELOG.md).

### Earlier releases

<details>
<summary><b>0.9.2</b> (19 Dec 2026): one JSON shape, stricter inputs, a new signal for made-up addresses</summary>

One release for everything since 0.8.2. Some changes break old scripts: read the
[migration notes](https://github.com/benchmarked-hq/falseok/blob/main/CHANGELOG.md#092-2026-12-19) before you upgrade.

- **One JSON shape.** With `--json`, `falseok page`, `falseok api` and `falseok data` all give `schema_version`,
  `falseok_version`, `summary`, `results` and `errors`, and every result carries `ok`. Exit codes: 0 all passed,
  1 a check failed, 2 a bad option or input, 3 the run brake tripped.
- **A new signal for made-up addresses.** Pass `url` and `final_url` (`finalUrl` in JavaScript): when the name in the
  address you asked for looks like nothing the page shows or the site links to, the page is `soft_404` (signal
  `lost-slug`, low confidence). A redirect to the home page can pass when the name you asked for matches the landing page.
- **A full page behind a 5xx** with real paragraphs and no sign of failure can be `ok` with low confidence; CDN errors
  in the 52x range stay flagged.
- **API checks** call broken JSON, XML, binary data and ordinary HTML `invalid_payload`.
- **Files you keep:** memory files are written atomically and need the version 1 schema; the data check refuses HTML
  and broken JSON instead of counting them as rows; HTML reports hide query values unless you pass `--show-query`.

On the new benchmark set above, 0.9.2 and 0.8.2 differ by one page of 4,198, so expect the same accuracy on everyday
pages. The new signal fired once there: that set's made-up addresses are plain English words, and `lost-slug` is built
for names that look like nothing on the site. Python and JavaScript still give the same
verdicts. Full list: [changelog](https://github.com/benchmarked-hq/falseok/blob/main/CHANGELOG.md).

</details>

<details>
<summary><b>0.8.2</b> (12 Dec 2026): verdict fixes from real runs</summary>

The same in both languages; the data check and the report are unchanged.

- An error status (400 and up) with an empty body is now `http_error` ("HTTP status 404"), not `empty_shell`: the status
  speaks first. The action stays `drop` for 404 and `retry` for 5xx; an empty 401, 403, 407 or 451 now gets `stop`, the
  usual action for those statuses.
- New rule `banned-access` (`soft_block`): the short "The owner of this website has banned your access" page, sent as
  403 with no anti-bot header, was named `empty_shell`.
- `kasada` now needs Kasada's script (`ips.js?`) or its `KPSDK` object in code: the five letters alone matched random
  tokens inside good pages of several hundred KB.
- Two block pages that were already caught are now locked by tests: a PerimeterX page (`px-captcha`) and a Cloudflare
  challenge sent as 403 with `cf-mitigated: challenge`.

</details>

<details>
<summary><b>0.8.1</b> (10 Dec 2026): a calmer data check, a new report look</summary>

Page verdicts are the same as 0.8.0 in both languages. What changed is `falseok data` and `falseok report`:

- A row is no longer called fake because a block phrase sits deep inside a long free-text value (a description or a
  review over 400 characters). The phrase still counts when it opens the text, in a short value, or in stored markup.
- `falseok data --group <field>` (`compare(..., group=)`): when a run read one input (one hotel, one search), a field
  equal on every row is no longer `field_constant`. It still is when the run read two or more inputs and the value is
  the same across them. Without `--group`, the usual input fields (search, query, keywords, input, startUrl) are tried.
- A field empty in every row, with no earlier run to compare to, is now a note (`notes` in the JSON), not a break: the
  exit code ignores it. With a baseline where the field was filled, it stays `field_emptied`.
- `falseok report` has a new look: logo, a usable-share tile, four number cards, labelled bars per verdict, chips in the
  table of pages that are not usable, light and dark following the system. Same numbers, same flags, still one offline
  file.

</details>

<details>
<summary><b>0.8</b> (9 Dec 2026): fewer false captcha alarms, more error pages caught</summary>

A user reported a normal contact page that falseok called `captcha`. The page had no captcha gate: its cookie
banner's settings listed hCaptcha among the vendors it could load. 0.8 counts a captcha widget only when it sits in
the page's real markup (a tag, with the widget's exact class name), not in a script's JSON, a stylesheet or plain
text, and a captcha inside a form the visitor fills in (contact, comment, newsletter) guards that form, not the page.
It also catches four kinds of error page served with `200`: Cloudflare 5xx and 1xxx errors, F5 "The requested URL
was rejected" and Fortinet "Web Page Blocked". Python and JavaScript still give identical results.

On the three public benchmark sets, from the HTML alone (no status code; these sets also helped choose between
candidate rules, so this is not a fresh-set proof): wrong verdicts 6.34% -> 5.93%, real pages
flagged 56 -> 54, other refusals missed 543 -> 494. With the status code and headers, as in the 0.5 benchmark table, these
error pages were mostly caught already: the table is unchanged, and on the harder set 2 fewer real pages are flagged
(18 -> 16 of 2,657). [Changelog](https://github.com/benchmarked-hq/falseok/blob/main/CHANGELOG.md)

</details>

<details>
<summary><b>0.7</b> (8 Dec 2026): the block that looks like "no results"</summary>

A large public search API, after many fast requests from one address, kept answering every search with `200` and
`{"data": {"search": {"count": 0, "edges": []}}}`: valid, well formed, and empty only because the client was blocked.
One such answer looks exactly like a search that found nothing, so 0.7 adds two optional ways to give falseok the
context it needs: `expect_more=True` (the previous page said there was more) and `SiteMemory.check_api` (the endpoint
answered with items, then 4 different requests in a row came back empty). Both only lower trust (`empty_shell`, `low`
confidence, action `retry`). Without them every result is the same as 0.6.0, in both languages. Recipe and limits:
[When the block is a valid, empty answer](https://github.com/benchmarked-hq/falseok#when-the-block-is-a-valid-empty-answer).

On 278 answers from 8 free public search APIs, a third of the searches made up so they really found nothing, shuffled
into 1,600 random orders, the memory rule flagged 4.1 of 1,000 real answers and caught every simulated block that had
at least 4 answers left.

</details>

<details>
<summary><b>0.6</b> (7 Dec 2026): tell it about the site</summary>

One page has a ceiling: three rounds of new page rules moved almost nothing on fresh pages. So 0.6 leaves the page
check as it was and lets you tell it what one page cannot show. Page verdicts are the same as in 0.5.2 except for one
small rule (4 of 44,244 stored results), every new option does nothing until you use it, and Python and JavaScript
still give identical results.

**Pass the response, not just the body.** `check_response` (Python) and `checkResponse` / `checkFetch` (JavaScript)
read the body, status, headers and both addresses from your HTTP client's response (requests, httpx, aiohttp, urllib,
urllib3, scrapy; fetch, undici, axios, got), so a redirect to a sign-in or home page is seen. No new dependency.
[docs/adapters.md](https://github.com/benchmarked-hq/falseok/blob/main/docs/adapters.md)

```python
from falseok import check_response
r = requests.get(url)
print(check_response(r).verdict)   # "soft_404" when /item/123 was sent to the home page
```

**Say what a good page holds.** With `expect=`, a page that passes every block rule but lacks your content (a price,
a JSON key) becomes `missing_content`. [docs/expect.md](https://github.com/benchmarked-hq/falseok/blob/main/docs/expect.md)

```python
from falseok import check_page
r = check_page(html, expect=["price", "in stock"])
r.verdict, r.expected               # ("missing_content", False) on a page with neither
```

**Teach it a site's "not found" page.** The site memory makes an address that cannot exist; you fetch it, falseok
keeps the answer, and a later page that is the same as that answer is `soft_404`. Make the probe next to the pages
you fetch: sites often answer an honest 404 near the home page and a fake 200 deeper.
[docs/probe.md](https://github.com/benchmarked-hq/falseok/blob/main/docs/probe.md)

```python
probe = memory.probe_url("https://shop.example/item/123")
memory.register_probe(probe, status=resp.status_code, body=resp.content, final_url=resp.url)
memory.check_page(html, url="https://shop.example/item/456").verdict   # "soft_404" when it is that page
```

On 409 fresh sites, with a probe made next to the fetched pages, falseok flagged **59 of 76** made-up addresses that
answered with a 2xx status; without the probe, 31. The probe newly flagged 2 of 2,357 real pages.

**Stop a run that has gone bad.** `RunStats` counts ok and not-ok pages per site over the last pages; the command
line exits with code 3 when a site goes over your limit. [docs/run-brake.md](https://github.com/benchmarked-hq/falseok/blob/main/docs/run-brake.md)

```
falseok page pages/*.html --urls urls.tsv --fail-rate 0.3
# falseok: fail rate over 0.3 for shop.example: 31 of the last 50 pages not ok   (exit code 3)
```

**Faster and lighter.** The JavaScript check is a third faster (2.67 ms down to 1.76 ms per page on 5,071 pages, now
level with Python), Python batches push 21% more pages per second with 8 processes, and a kept result no longer keeps
its page alive: 10,000 kept results take 1.6 GB instead of 6.9 GB in Python, 42 MB instead of 2.5 GB in Node.

**A more honest `action`.** A site that is down for now says `retry` instead of `stop`, and an empty page with no
script at all no longer says `render_js`, because a browser would show the same nothing.

**Measured on a harder set.** The table at the top is random pages. This set was built to hurt: 600 fresh sites,
every answer of each site (the home page, up to five deep links, a search, two made-up addresses), 4,090 labelled
pages, code frozen before any of it was scored. Many of the made-up deep addresses come back as a page that looks
real, which is why every tool scores lower here.

| | page alone | with `url` and `final_url` | with site memory |
|---|---:|---:|---:|
| wrong verdicts | 3.7% | 3.9% | 3.7% |
| unusable "200 OK" caught | 193 of 325 (59.4%) | 235 of 374 (62.8%) | 250 of 374 (66.8%) |
| real pages flagged | 0.7% | 0.8% | 1.0% |

On the same pages the next best of the twelve tools gave 7.6% wrong verdicts, a status-code check 7.9%, and the best
tool built for the same job 26.0%; that tool caught 20.0% of the unusable "200 OK" pages, a third of what falseok
caught from the page alone. falseok caught all 216 anti-bot blocks. It was sure on 77.7% of the pages and
wrong 3.8 times in 1,000 when sure (12 of 3,176, all of them unusable pages it called ok); the 1.5 in 1,000 quoted
below holds on the two random-page sets, not here. The full table:
[docs/benchmark.md](https://github.com/benchmarked-hq/falseok/blob/main/docs/benchmark.md).

</details>

<details>
<summary><b>0.5</b> (5 Dec 2026): remembers the site it is checking</summary>

On a single page 0.5 judges as 0.4 did. Of the 4,199 labelled pages of the 0.5 benchmark set, 7 got a different verdict, all of them
pages both versions already flagged (an anti-bot page now named `challenge` instead of `rate_limited` or
`empty_shell`). Wrong verdicts, pages flagged and confidence are unchanged, and so is the speed: 1.62 ms a page for
0.4.0, 1.63 for 0.5.0. What is new sits around the single page:

- **Site memory** (`falseok page --memory FILE --urls FILE`, `SiteMemory`): a dead deep address that answers `200`
  with the site's home page looks real on its own; after seeing other pages of the site, falseok can tell. On 2,154
  deep addresses each answered with its own site's home page, 242 were still called `ok` with `high` confidence
  without memory, 2 with it; 0 of 2,452 real deep pages were flagged. It helps only on sites it has seen pages of.
  [docs/memory.md](https://github.com/benchmarked-hq/falseok/blob/main/docs/memory.md)
- **JavaScript package** (`npm install falseok`): zero dependencies, Node 18 or newer, the page check, the site memory
  and the API check. The same result, field by field, as the Python package on 44,244 stored results and on the
  4,200 new pages with and without addresses (0 differences); memory files work in both.
  [js/README.md](https://github.com/benchmarked-hq/falseok/blob/main/js/README.md)
- **API response check** (`falseok api`, `check_api`): is this `200 OK` JSON answer the data, or an error, a block
  page or nothing at all? It follows documented error conventions and is unit-tested; it is not benchmarked, because
  no labelled set of real API answers exists. [docs/api.md](https://github.com/benchmarked-hq/falseok/blob/main/docs/api.md)
- **Report and badge** (`falseok report`, `falseok badge`): one offline HTML page of your results to share, and a
  README badge if you want one. Nothing is ever written into your data.
  [docs/sharing.md](https://github.com/benchmarked-hq/falseok/blob/main/docs/sharing.md)
- Four new rules, each worded as on saved pages.

**How far a sure verdict goes.** Every verdict carries a confidence: `high`, `medium` or `low`. Measured on the same
labelled pages, this time with `url` and `final_url` passed, where a made-up address on a real site that answered
with a normal page counts as unusable (the twelve-tool table was measured without them):

| | 0.4.0 | 0.5.0 |
|---|---:|---:|
| pages it is sure about (`high`) | 3,382 of 4,199 (80.5%) | 3,385 of 4,199 (80.6%) |
| wrong when sure | 5 of 3,382 (1.5 in 1,000) | 5 of 3,385 (1.5 in 1,000) |
| &nbsp;&nbsp;says not ok, sure: wrong | 1 of 1,100 | 1 of 1,103 |
| &nbsp;&nbsp;says ok, sure: wrong | 4 of 2,282 | 4 of 2,282 |
| unusable "200 OK" pages called ok with `high` confidence (they slip through unnoticed) | 4 of 342 (1.2%) | 4 of 342 (1.2%) |
| real pages flagged with `medium` or `high` confidence | 7 of 2,884 (0.2%) | 7 of 2,884 (0.2%) |
| real pages flagged with `high` confidence | 1 of 2,884 (0.0%) | 1 of 2,884 (0.0%) |
| unusable "200 OK" caught, without the URL | 263 of 332 (79.2%) | 263 of 332 (79.2%) |
| unusable "200 OK" caught, with `url` and `final_url` | 289 of 342 (84.5%) | 289 of 342 (84.5%) |

The two "200 OK" rows count different pages: with the URL given, made-up addresses that came back as a normal page
join the unusable ones. With the URL, falseok gave a wrong verdict on 69 of the 4,199 pages (1.6%) and caught 481 of
the 483 anti-bot blocks; it flagged 16 of 2,884 real pages. Run on the 0.4 benchmark set, 0.5.0 gives exactly the
figures published for 0.4.0 there.

</details>

<details>
<summary><b>0.5.2</b> (6 Dec 2026): share the results from JavaScript too, and a new badge</summary>

Page verdicts, rules and signatures are unchanged.

- JavaScript: `falseok report`, `falseok badge` and the one hint line after a long run, the same as in Python. The
  report and the badge come out byte for byte the same from both packages.
- A new badge in both languages, with the ghost. It uses only the reader's system fonts, so it looks the same on
  GitHub, in a terminal preview and in a report.

<p><img src="https://raw.githubusercontent.com/benchmarked-hq/falseok/main/assets/badge.svg" alt="falseok: checked" width="170" height="32"></p>

</details>

<details>
<summary><b>0.5.1</b> (6 Dec 2026): fixes only</summary>

We threw 35,800 hostile inputs at 0.5.0 and fixed what broke. Verdicts on real pages did not change: the 44,244 stored
results are identical to 0.5.0, in Python and in JavaScript.

- JavaScript: a 90 KB page of spaces took 5.3 s, now 0.04 s.
- A 1 MB `<title>`: 0.58 s down to 0.05 s in Python, 0.14 s down to 0.05 s in Node.
- Very deeply nested JSON is reported as unreadable JSON instead of raising.
- A wrong option fails at once with a clear error; `SiteMemory(per_host < 1)` was an endless loop in JavaScript.

The full list is in the [changelog](https://github.com/benchmarked-hq/falseok/blob/main/CHANGELOG.md).

</details>

<details>
<summary><b>0.4</b> (5 Dec 2026): a "high" confidence you can act on</summary>

The verdicts are the same as in 0.3. What changed is how far you can trust `high`. On the 4,198 labelled pages of the
0.4 benchmark set, checked with `url` and `final_url`, 0.4 is sure on 79.7% of pages instead of 66.9%, and wrong 1.5 times in 1,000 when
it is sure instead of 5.0. When it says a page is not ok with high confidence, it was wrong once in 1,086.

| | 0.3.0 | 0.4.0 |
|---|---:|---:|
| pages it is sure about (`high`) | 2,810 of 4,198 (66.9%) | 3,347 of 4,198 (79.7%) |
| wrong when sure | 14 of 2,810 (5.0 in 1,000) | 5 of 3,347 (1.5 in 1,000) |
| &nbsp;&nbsp;says not ok, sure: wrong | 1 of 508 | 1 of 1,086 |
| &nbsp;&nbsp;says ok, sure: wrong | 13 of 2,302 | 4 of 2,261 |
| wrong when sure, without the URL | 19 of 2,847 (6.7 in 1,000) | 23 of 3,492 (6.6 in 1,000) |
| unusable "200 OK" pages called ok with `high` confidence (they slip through unnoticed) | 13 of 363 (3.6%) | 4 of 363 (1.1%) |
| real pages flagged with `medium` or `high` confidence | 15 of 2,875 (0.5%) | 11 of 2,875 (0.4%) |
| real pages flagged with `high` confidence | 1 of 2,875 (0.0%) | 1 of 2,875 (0.0%) |
| unusable "200 OK" caught, without the URL | 244 of 328 (74.4%) | 244 of 328 (74.4%) |
| unusable "200 OK" caught, with `url` and `final_url` | 278 of 363 (76.6%) | 278 of 363 (76.6%) |

With the URL given, a made-up address on a real site that answered with a normal page counts as unusable, so the two
"200 OK" rows count different pages.

**Pass `url` and `final_url`. A dead address answered with a normal page cannot be told from the page alone.**
On 1,068 real deep addresses each answered with its own site's home page (status 200, no redirect), 0.3.0 still called
23% of them ok with high confidence, 0.4.0 calls 12%. The cost: 4.9% of 2,301 real deep pages lose `high` (3.5% in 0.3).

If your scraper already drives a browser, give falseok the rendered HTML.

What 0.4 looks at: the words of the address you asked for (a deep page that never shows them, or a redirect to
another path, is no longer sure), whether a search shows its results, and a nearly empty page that still carries a
link or an image (`low`, not `high`). One verdict changed: a search that found nothing, recognised from the address
(or a filled search box), is `ok`, not `soft_404`. Details in the [changelog](https://github.com/benchmarked-hq/falseok/blob/main/CHANGELOG.md).

</details>

<details>
<summary><b>0.3</b> (5 Dec 2026): where the request ended up, and what to do next</summary>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/benchmarked-hq/falseok/main/assets/new03-dark.svg">
    <img src="https://raw.githubusercontent.com/benchmarked-hq/falseok/main/assets/new03-light.svg" alt="New in 0.3: where the request ended up (url, final_url), what to do next (action, confidence, retry_after), page facts, your own rules, many pages at once (check_pages, --jobs)" width="880">
  </picture>
</p>

</details>

## More than a block detector

<!-- more:start -->
<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/benchmarked-hq/falseok/main/assets/more-dark.svg">
    <img src="https://raw.githubusercontent.com/benchmarked-hq/falseok/main/assets/more-light.svg" alt="More than a block detector: page not found 91.8% of 526 made-up addresses, empty shells 88.9%, block markers in the response headers of 4 anti-bot services, 44 languages, 1,020 of 1,020 broken dataset days caught" width="880">
  </picture>
</p>

- **Page not found:** 483 of 526 made-up addresses on real sites (91.8%), including 11 of the 20 that answered `200 OK` at the same address; 507 (96.4%) when you also pass `url` and `final_url`.
- **Empty shells:** 184 of 207 pages that loaded a menu and a footer and nothing else.
- **Response headers:** pass them (`--headers`, or `headers=` in Python) and it reads the anti-bot service's own
  block marker and names the vendor (4 services so far).
- **44 languages:** "page not found", "access denied" and the other wording sites write themselves, each phrase
  taken from a page that really came back.
- **Datasets:** on four real scraped datasets, it caught **1,020 of 1,020** deliberately broken days (lost rows,
  emptied or vanished fields, frozen values, type changes, duplicates, block pages saved as rows) and stayed quiet on
  **200 of 200** healthy ones. A row-count alert, what most pipelines have, caught 240.

Three things we learned the hard way:

- **Status codes lie.** 336 of the 1,279 unusable pages in the benchmark came back without an error status. A status check calls all of them a success.
- **Grepping for "captcha" flags 77% of real pages** (2,236 of 2,919). Anti-bot scripts, signup captchas and cookie
  banners load on normal pages too.
- **Block pages are short. Real pages aren't.** The block pages we measured carry 0 to ~2,000 characters of visible
  text. That one fact does most of the work, and it is also where falseok's few false alarms come from.
<!-- more:end -->

## Check pages

```bash
falseok page product.html
falseok page pages/*.html --status 200
falseok page page.html --headers headers.txt   # the response headers, as `curl -D headers.txt` saves them
falseok page page.html --json
```

### Where the request ended up

Give the address you asked for and the one you landed on after redirects (`--final-url` may be relative). A deep
link that ended on a sign-in, consent, error or home page, on a captcha or challenge address, or on a search that
lost its words is flagged even when the page itself looks fine. Without them nothing changes.

```bash
falseok page page.html --url https://example.com/item/123 --final-url "/login?next=/item/123"   # login_wall
```

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/benchmarked-hq/falseok/main/assets/verdicts-dark.svg">
    <img src="https://raw.githubusercontent.com/benchmarked-hq/falseok/main/assets/verdicts-light.svg" alt="Every page gets one verdict: ok, not_html, challenge, captcha, rate_limited, login_wall, consent_wall, soft_block, soft_404, empty_shell, http_error, invalid_payload, missing_content, and from check_answer wrong_page, wrong_rows, missing_rows" width="880">
  </picture>
</p>

<details>
<summary>The verdicts as text</summary>

| verdict | what it means |
|---|---|
| `ok` | no block signal found |
| `invalid_payload` | an API returned unusable JSON or an ordinary HTML page |
| `missing_content` | the content you required was absent |
| `wrong_page` | only from `check_answer`: the page never names what you asked for (one that says it found nothing may stay `ok`, with a signal) |
| `wrong_rows` | only from `check_answer`: the rows are somewhere else, or about something else |
| `missing_rows` | only from `check_answer`: the page announces more rows than your parser took |
| `not_html` | binary or compressed data, not a page |
| `challenge` | an anti-bot check page (the vendor is named when the HTML shows it) |
| `captcha` | a captcha in place of the content |
| `rate_limited` | "too many requests", or HTTP 429 |
| `login_wall` | you need to sign in to see this |
| `consent_wall` | a consent page in place of the content |
| `soft_block` | "access denied", "continue shopping", "something went wrong" served as 200 |
| `soft_404` | 200, but the page says it does not exist |
| `empty_shell` | empty response, a saved redirect, or a JavaScript app that never rendered |
| `http_error` | you passed `--status` 4xx/5xx and no other signal was found |

</details>

### What to do next

Every result also carries an `action`: `keep`, `render_js` (the content needs a browser to appear), `retry`,
`backoff` (wait, then retry slower; `retry_after` holds the seconds when the server sent `Retry-After`), `drop`,
`decompress` (the body is still packed) or `stop` (the site refuses this client or wants a person; falseok does not
suggest ways around a block). `confidence` is `high`, `medium` or `low`: a vendor, a response header, the status or
a page's own "not found" words are sure, other wording less so, a guess from the page's shape least; an `ok` is sure
only on a page whose content shows and, with the address given, that looks like the page asked for. Measured error
for each level and the rules are in
[docs/verdicts.md](https://github.com/benchmarked-hq/falseok/blob/main/docs/verdicts.md).

```
challenge [Cloudflare]: cf-mitigated-header (header: "cf-mitigated: challenge") -> stop (high confidence)
```

### Adjust the rules

Add your own rules on top of the bundled ones (same JSON format; one with an existing id replaces it), turn rule or
signal ids off, or accept a category you expect, such as a login wall when you scrape behind a login:

```bash
falseok page page.html --extra-signatures my_rules.json --disable enable-js --allow login_wall
```

```python
r = check_page(html, signatures=load_signatures(extra_signatures="my_rules.json"), allow_categories=["login_wall"])
```

Details in [docs/signatures.md](https://github.com/benchmarked-hq/falseok/blob/main/docs/signatures.md#adjust-the-rules).

In Python, `check_pages(pages, jobs=0)` or `falseok page pages/*.html --jobs 0` uses every CPU core; the answers and their order are the
same as with one. In Python, `falseok.check_pages(items, jobs=None)` takes html (or dicts of `check_page` arguments)
and returns a list of results in the same order.

```python
results = falseok.check_pages([{"html": body, "status": 200} for body in bodies], jobs=4)
```

### Remember the site

A dead deep address that answers `200` with the site's home page is a real page, just not the one asked for. Give
falseok a memory file and the address of each page, and a deep page that repeats the home page, or a page already
seen at two other paths, becomes `soft_404`:

```bash
falseok page pages/*.html --urls urls.tsv --memory site-memory.json   # urls.tsv: file<TAB>address[<TAB>final address]
```

It only helps on sites it has already seen pages of, and runs in one process. Measured numbers, the file format and
what it cannot know: [docs/memory.md](https://github.com/benchmarked-hq/falseok/blob/main/docs/memory.md).

## Check API answers

Use `check_api_response(resp)` in Python, `checkApiResponse(res)` in JavaScript or `await checkFetchApi(res)` with fetch.

```bash
falseok api answer.json --status 200
```

Error envelopes (problem details, JSON:API and GraphQL `errors`, `success: false` and the like), an error status, an
HTML block page where JSON was expected, a cut-off or empty answer. Same verdicts and result fields as a page. Unit-tested,
not benchmarked: [docs/api.md](https://github.com/benchmarked-hq/falseok/blob/main/docs/api.md).

### When the block is a valid, empty answer

Some APIs, once they decide you asked too much, keep answering `200` with perfectly formed JSON and zero results
for every request, for example `{"data": {"search": {"count": 0, "edges": [], "page_info": {"end_cursor": null}}}}`. One such answer cannot be told apart from a search that really found
nothing, so falseok needs context from you. Three ways, strongest first:

```python
import falseok

# 1. Control query (recommended): one request that always has results, checked with expect=.
#    If it comes back empty, every empty answer around it is suspect.
r = falseok.check_api(control.content, status=control.status_code, expect={"keys": ["items.0"]})
if r.verdict != "ok":           # missing_content: the "always has results" query found nothing
    ...                         # stop or slow down; do not record the empty searches as "no results"

# 2. Pagination: the previous page said there was more, this one is empty.
r = falseok.check_api(page2.content, expect_more=True)   # empty_shell, low confidence, signal api-empty-after-more

# 3. Memory: the endpoint answered with items before, then several different requests in a row came back empty.
mem = falseok.SiteMemory()
r = mem.check_api(resp.content, url=resp.url, request=graphql_body)   # empty_shell, signal api-empty-run
```

Both new signals give `empty_shell` with `low` confidence and action `retry`, never a block verdict: they make an empty
answer suspect, they do not prove a block. Without `expect_more` or `SiteMemory.check_api` nothing changes. In
JavaScript: `checkApi(body, { expectMore: true })` and `memory.checkApi(body, { url, request })`. The memory counts
every different query string or `request` as a different request, cursors and page numbers included, and is meant for
list and search endpoints: on an endpoint that returns single records, records whose lists are all empty look the same.

## Share the results

```bash
falseok page pages/*.html --json > results.json
falseok report results.json -o report.html   # one HTML file, loads nothing from the network
falseok badge results.json                    # writes falseok-badge.svg and prints the README line
```

<p><img src="https://raw.githubusercontent.com/benchmarked-hq/falseok/main/assets/badge.svg" alt="falseok: checked" width="170" height="32"></p>

The same two commands exist in the JavaScript package. Both are separate files you choose to make; nothing is written into your data. After a run of 100 pages or more on a
terminal, `falseok page` prints one line that points here; `FALSEOK_QUIET=1` hides it.
[docs/sharing.md](https://github.com/benchmarked-hq/falseok/blob/main/docs/sharing.md)

## Check data

```bash
falseok data today.json --vs yesterday.json
```

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/benchmarked-hq/falseok/main/assets/terminal-dark.svg">
    <img src="https://raw.githubusercontent.com/benchmarked-hq/falseok/main/assets/terminal-light.svg" alt="falseok data output: 131 rows instead of 200, 10 duplicates, a block page saved as a row, salary 62% empty" width="880">
  </picture>
</p>

Reads JSON, JSON Lines, CSV and TSV, including what Excel saves on Windows and European semicolon CSVs. Finds lost
rows, fields that went empty, disappeared or froze on one value, changed types, duplicates, and block-page text that
got parsed as data. Without `--vs` it checks the file on its own.

Say what a good run holds, and no earlier run is needed:

```bash
falseok data today.json --min-rows 100 --require title --require price:0.9   # price in at least 90% of rows
```

## In a cron job or CI

Exit codes are `0` for success, `1` for a failed check, `2` for an input error and `3` for the run brake.

```bash
falseok data out/today.jsonl --vs out/last_good.jsonl && cp out/today.jsonl out/last_good.jsonl
```

On GitHub, [falseok-action](https://github.com/benchmarked-hq/falseok-action) does it in one step, with a note on
each failing file and a summary of the run:

```yaml
- uses: benchmarked-hq/falseok-action@v1
  with:
    pages: output/**/*.html
    data: output/today.jsonl
    data-baseline: output/last_good.jsonl
```

## From Python

```python
import falseok

r = falseok.check_page(html, status=200)   # html can be text or the raw bytes you received
r = falseok.check_page(resp.content, status=resp.status_code, headers=resp.headers)   # headers are optional
r = falseok.check_page(resp.content, url=asked_url, final_url=resp.url)   # where the redirects ended, optional
if not r.ok:
    print(r.verdict, r.reason)   # captcha robot-check-title (title: "Robot Check")
print(r.action, r.confidence, r.retry_after)   # keep / render_js / retry / backoff / drop / decompress / stop
print(r.content_kind, r.canonical_url, r.meta_refresh, r.script_count)   # html / document / data / compressed / binary / empty

mem = falseok.SiteMemory.load("site-memory.json")   # or falseok.SiteMemory()
r = mem.check_page(html, url=asked_url, final_url=resp.url)   # soft_404 when a deep address shows the home page
mem.save("site-memory.json")

r = falseok.check_api(resp.content, status=resp.status_code, headers=resp.headers)   # a JSON answer, same result fields

report = falseok.compare(rows_today, rows_yesterday)
for issue in report.issues:
    print(issue.kind, issue.message)
```

## How hard we tried to break it

- **A stress suite** written to break it: random bytes, 50 MB pages, unclosed tags, every rule's wording hidden in
  long real pages, Excel CSVs, JSON nested three levels down, a million rows. The first run found 107 failures. All
  fixed, all still in the suite, which now holds 3,162 tests (and 636 for the JavaScript package).
- **140,000 random inputs** from property-based testing. Nothing broke.
- **Fresh sets of pages**, one after another, from sites it had never seen. Every set that showed misses we then
  fixed became a working set, so we don't quote it as proof (the 0.2.0 and 0.3.0 benchmark sets are among them now,
  and two more fresh samples were used up while 0.4 was tuned, one more while 0.9 was). The benchmark above is a
  random sample of 4,200 of 7,385 fresh pages no earlier table, test or rule had used, scored with the code frozen.
- **Two languages, one answer:** the JavaScript package gives the same result, field by field, as the Python one on
  12,614 stored pages and on the 4,200 benchmark pages with and without addresses, and the same output on 18,000
  random dataset files (JSON, JSON Lines and CSV, broken ones included).
- **Linux, macOS and Windows, Python 3.10 to 3.14**, on every change.

The whole story, failures included: [docs/testing.md](https://github.com/benchmarked-hq/falseok/blob/main/docs/testing.md).

## Where the signatures come from

Every rule lives in one file, [`src/falseok/signatures.json`](https://github.com/benchmarked-hq/falseok/blob/main/src/falseok/signatures.json): a pattern, where to
look (title, visible text or raw HTML), and the category. They come from block pages our own production scrapers
received with `200 OK`, and from the live tests above. The test pages in [`tests/pages`](https://github.com/benchmarked-hq/falseok/blob/main/tests/pages) are rebuilt
from those cases with identifiers removed.

**Seen a block page falseok missed?** Send one entry in `signatures.json` and a small cleaned page in `tests/pages`.
That's the whole contribution: [docs/contributing.md](https://github.com/benchmarked-hq/falseok/blob/main/docs/contributing.md).

## Documentation

[falseok run](https://github.com/benchmarked-hq/falseok/blob/main/docs/run.md) · [What 1.0 promises](https://github.com/benchmarked-hq/falseok/blob/main/docs/stability.md) · [Benchmark](https://github.com/benchmarked-hq/falseok/blob/main/docs/benchmark.md) · [How it works](https://github.com/benchmarked-hq/falseok/blob/main/docs/how-it-works.md) · [Verdicts](https://github.com/benchmarked-hq/falseok/blob/main/docs/verdicts.md) ·
[Data checks](https://github.com/benchmarked-hq/falseok/blob/main/docs/data-checks.md) · [Signatures](https://github.com/benchmarked-hq/falseok/blob/main/docs/signatures.md) · [Testing](https://github.com/benchmarked-hq/falseok/blob/main/docs/testing.md) ·
[Site memory](https://github.com/benchmarked-hq/falseok/blob/main/docs/memory.md) · [Probe](https://github.com/benchmarked-hq/falseok/blob/main/docs/probe.md) · [Adapters](https://github.com/benchmarked-hq/falseok/blob/main/docs/adapters.md) · [Expect](https://github.com/benchmarked-hq/falseok/blob/main/docs/expect.md) · [Run brake](https://github.com/benchmarked-hq/falseok/blob/main/docs/run-brake.md) · [API check](https://github.com/benchmarked-hq/falseok/blob/main/docs/api.md) · [Report and badge](https://github.com/benchmarked-hq/falseok/blob/main/docs/sharing.md) ·
[JavaScript](https://github.com/benchmarked-hq/falseok/blob/main/js/README.md) · [Known limits](https://github.com/benchmarked-hq/falseok/blob/main/docs/limits.md) · [Contributing](https://github.com/benchmarked-hq/falseok/blob/main/docs/contributing.md)

## License

MIT. Made by [Benchmarked](https://benchmarked.website): we measure data tools against the most used alternatives on
price, speed and output.
