# Benchmark

How often is falseok right, and how does it compare with the checks people already use? Two questions, measured
separately: pages, and datasets.

## Pages

### The short version

**5,071 pages from sites falseok had never seen**, 38 languages, 12 tools, the same bytes for each, with the status
code and the response headers. 5,067 pages got a label: **3,494** real, **588** anti-bot blocks, **646** other
refusals (not found, gone, server errors, login only, refused without a vendor), **339** empty. Of the 1,573 unusable
pages, **444** came back without an error status. Brackets are 95% confidence intervals.

**Wrong verdicts** (an unusable page let through, or a real page flagged, out of all 5,067): falseok **2.5%**, the
next best tool 8.2%, the best tool built for the same job 15.2%.

| tool | built to catch (its own claim) | wrong verdicts | blocks caught /588 | real pages flagged /3,494 | unusable "200 OK" /444 | all unusable /1,573 | correct | ms per page |
|---|---|---|---|---|---|---|---|---|
| **falseok** | any unusable page: blocks, refusals, not found, empty | **2.5%** | **579** (98.5% [97.1, 99.2]) | 24 (0.7% [0.5, 1.0]) | **340** | **1,469** | **97.5%** | 1.91 |
| the ban rule of the most used proxy-rotation add-on | bans: any status but 200/301/302, or an empty 200 | 8.2% | 553 | 1 ([0.0, 0.2]) | 27 | 1,156 | 91.8% | 0.14 |
| status-code check (4xx/5xx = bad) | the server's own error status | 8.8% | 550 | 1 ([0.0, 0.2]) | 0 | 1,129 | 91.2% | < 0.01 |
| page-size check (< 10 KB = bad) | pages too small to be real | 13.3% | 524 | 40 ([0.8, 1.6]) | 249 | 941 | 86.7% | < 0.01 |
| a Rust scraper's anti-bot classifier | anti-bot blocks and silent blocks, from status + HTML | 15.2% | 538 | 4 ([0.0, 0.3]) | 200 | 808 | 84.8% | 1.72 |
| the blocked-page detector of a popular Python crawler | anti-bot blocks, silent blocks and empty shells, from status + HTML | 15.3% | 539 | 7 ([0.1, 0.4]) | 201 | 807 | 84.7% | 3.19 |
| the blocked-request rule of a major crawling framework (rebuilt from its source) | status 401/403/429 or a known challenge element | 20.2% | 530 | **0** ([0.0, 0.1]) | 1 | 551 | 79.8% | 25.52 |
| a new Python response classifier | blocks, challenges, soft 404, login walls, empty shells | 22.2% | 364 | 11 ([0.2, 0.6]) | 96 | 458 | 77.8% | 57.32 |
| the most used anti-bot detector (JavaScript) | anti-bot vendors' blocks | 23.0% | 386 (65.6% [61.7, 69.4]) | **0** ([0.0, 0.1]) | 25 | 409 | 77.0% | 2.54 |
| the challenge checks of the most used Cloudflare library (newest code) | Cloudflare challenges and firewall blocks only | 31.0% | 0 | **0** ([0.0, 0.1]) | 0 | 0 | 69.0% | 0.02 |
| a Rust challenge detector | anti-bot challenges (to decide when to call a solver) | 34.3% | 344 | 641 (18.3% [17.1, 19.7]) | 55 | 477 | 65.7% | 0.21 |
| keyword search in the HTML (captcha, blocked, access denied...) | block wording anywhere in the HTML | 63.0% | 496 | 2,660 (76.1% [74.7, 77.5]) | 218 | 1,042 | 37.0% | 3.06 |

"Correct" counts every labelled page: a real page left alone, or an unusable page flagged; "wrong verdicts" is the
rest. Tools built for a narrower job are not wrong to skip what they never claimed; the column next to the name says
what each one is for. The new Python classifier also declined to judge 1,466 of the 3,494 real pages; those count as
not flagged.

### Where falseok loses

**Real pages flagged: 24 of 3,494 (0.7%). Three tools flagged none, two more flagged a single page.** The 24:

- 14 called empty (`empty_shell`): real pages with very little visible text, a few of them search pages with no
  results;
- 3 pages that are a login form (`login_wall`), labelled real;
- 6 called a captcha or a challenge;
- 1 real page its server sent with status `503`.

The tools with no false alarm judge only the status code or a few known signatures, or decline to judge many pages.
That is why they stay quiet on real pages, and also why they catch 0 to 25 of the 444 unusable pages that came back
without an error status, where falseok caught 340.

Short real pages are the price of the rule that does most of the work (block pages are short). Raising the bar for
"too little text" would let real empty shells and short block pages through. We left it, and it is in
[known limits](limits.md).

**Blocks missed: 9 of 588**, all nine served with status `200`.

### Against the most used anti-bot detector

The JavaScript detector looks for about 50 anti-bot providers in headers, cookies, HTML and URLs, and it is careful.
On the same pages:

| | falseok | the detector |
|---|---|---|
| anti-bot blocks caught | **579 of 588** (98.5% [97.1, 99.2]) | 386 of 588 (65.6% [61.7, 69.4]) |
| the same, from the page alone (no status, no headers) | **542 of 588** (92.2% [89.7, 94.1]) | 292 of 588 (49.7% [45.6, 53.7]) |
| blocks served with status `200` | **26 of 35** | 5 of 35 |
| blocks only one of the two caught | **197** | 4 |
| other refusals caught | **614 of 646** (95.0% [93.1, 96.5]) | 3 of 646 |
| empty pages caught | **276 of 339** (81.4% [76.9, 85.2]) | 20 of 339 |
| every unusable page | **1,469 of 1,573** (93.4% [92.1, 94.5]) | 409 of 1,573 (26.0% [23.9, 28.2]) |
| real pages flagged | 24 of 3,494 | **0 of 3,494** |

Speed, on all 5,071 pages held in memory, best of 5 warm passes, 3 rounds taking turns: falseok 1.93, 1.91 and 2.61
ms a page (the third round looks like other load on the machine); the detector 2.51, 2.54 and 2.54. On the medians,
falseok is **about 1.3 times faster**. It is level with the Rust classifier, which is slightly faster on this set
(1.72 ms), and slower than the one-line checks (status code, page size, the proxy add-on's ban rule, the Cloudflare
checks, the Rust challenge detector), which read almost nothing or stop at the first match. Downloading a page takes
500 to 3,000 ms, so either way the check is noise.

### Page not found, empty pages, languages

- **Not found:** 529 of 529 pages that answered `404` or `410` (with the status), 408 of 529 (77.1% [73.4, 80.5])
  from the page alone. Those 529 pages came from 38 languages; from the page alone, falseok caught at least one in
  every language and every one in 5 of them.
- **Empty pages:** 276 of 339 (81.4% [76.9, 85.2]), with or without the status.
- **38 languages** in the set. The 9 missed blocks were 3 of 35 in French, 3 of 17 in German, 1 of 28 in Japanese,
  1 of 23 in Polish and 1 of 21 in Lithuanian; in the other 33 languages falseok caught every block. The 24 real
  pages flagged are spread thin: never more than 3 in one language (3 of 171 in Spanish, 2 of 367 in English).

### How it was measured

1. **Sites.** Sampled automatically, country by country, from a public list of the most visited sites, so nobody
   picked easy or hard ones. Of the 5,071 pages, 3,341 are home pages; the other 1,730 are 787 deeper pages, 266
   search results and 677 made-up URLs on real sites (to see what "page not found" looks like). 38 languages.
2. **Fetch.** One request per URL, from a home connection, with an honest user agent, no retries, no browser, no
   proxies: what a simple scraper sees. Status, response headers and body were saved.
3. **Label.** Every page was labelled from its status, title and visible text, without any tool's verdict (none
   existed yet): **R** real content, **A** anti-bot block, **O** other refusal, **E** nothing usable. The 529 pages
   that answered `404` or `410` were labelled O by rule. The other 4,542 were labelled by majority of three
   automatic passes of one language model: two at medium reasoning effort, each on a sheet in a different order,
   and one at low effort. All three agreed on 4,482; 4 pages with no majority were dropped. No label was changed by
   hand. Three passes of one model are less independent than three different readers: they can share the same
   blind spots. The three earlier sets (below) were labelled by readers from two vendors.
4. **Freeze.** The order was: fetch, then label, then freeze. Only after the labels were done was the SHA-256 of
   every source file and of `signatures.json` recorded. Until that hash file existed, no tool (falseok or any other)
   was run on these pages and no person read them; the only steps that touched them were automatic: the fetch,
   building the label sheets, and the three label passes. Nothing in falseok was changed after the freeze.
5. **Score.** falseok counts a page as unusable when its verdict is anything but `ok`. Every other tool is run as its
   own code decides (or, for the crawling framework, its rule rebuilt from its source), on the same bytes, with the
   status and headers when it can use them.

### Why only this set counts

Before this one, three other fresh sets of pages from sites falseok had never seen were scored the same way. Each
showed misses, we fixed them, and that made each one a working set: their numbers now describe pages the rules were
tuned on, so we don't quote them as proof.

- **962 pages:** showed misses in many languages and on "not found" pages; the fixes added wording in more languages.
- **628 pages:** the first set sampled automatically from the top-sites list; it showed false alarms on short real
  pages.
- **632 pages:** sampled the same way; it showed the last false alarms (whole documents, a form around a whole page)
  and a few missed blocks, which the last fix round addressed.

The set above was fetched and labelled before the last freeze, and no tool was run on it until then. If we fix
something it shows, the next proof will need a new set again.

### What the status code misses

**444 of the 1,573 unusable pages came back without an error status**: blocks, logins, empty shells and "not found"
pages that say so only in the text. A status check calls all of them a success.

### What keyword search costs

Searching the HTML for block words flags **2,660 of 3,494 real pages** (76%): anti-bot vendors' scripts, captcha
widgets on sign-up forms and cookie banners sit on ordinary pages. falseok uses the same words, but only counts them
on pages with little visible text.

## Without the status code

Not every scraper keeps the status. Judging the body alone, on the same 5,071 pages with the same frozen code:
542 of 588 blocks (92.2% [89.7, 94.1]), 408 of 529 "not found" pages, 1,289 of 1,573 unusable pages
(81.9% [80.0, 83.8]), 23 of 3,494 real pages flagged, 93.9% correct overall.

## Datasets

Four real datasets our scrapers produced (car listings, 6,000 rows; three job boards, 1,700, 1,478 and 1,242 rows).

**Healthy days must stay quiet.** 200 pairs of "yesterday" and "today", built the way listings really move: 5-15%
of rows disappear, new rows arrive, the count drifts between -10% and +15%. falseok raised **0 false alarms**.

**Broken days must be caught.** 1,020 broken "todays", each with one of the breakages that really happen:

| breakage | severities | falseok | row-count alert (fewer than 80% of yesterday's rows) |
|---|---|---|---|
| rows lost | 30%, 50%, 80% | 240 of 240 | 240 of 240 |
| a field emptied | 30%, 60%, 100% of rows | 240 of 240 | 0 of 240 |
| a field gone | every row | 80 of 80 | 0 of 80 |
| the same value in every row | every row | 80 of 80 | 0 of 80 |
| a number became text | every row | 60 of 60 | 0 of 60 |
| duplicate rows | 10%, 30% | 160 of 160 | 0 of 160 |
| a block page saved as a row | 1 row, 5 rows | 160 of 160 | 0 of 160 |
| **total** | | **1,020 of 1,020** | **240 of 1,020** |

The row-count alert is what most pipelines have. It sees one kind of breakage out of seven.

A note on honesty: the first healthy-day run raised 40 alarms. They were real: our simulation had added the same new
listing twice, and falseok reported the duplicates. We fixed the simulation, not falseok, and reran.

## Rerun it

The scripts that fetch, label sheets, freeze and score are small and live outside the package; open an issue if you
want them, or point falseok at your own saved pages:

```bash
falseok page saved_pages/*.html --json > verdicts.json
```
