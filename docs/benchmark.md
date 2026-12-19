# Benchmark

How often is falseok right, and how does it compare with the checks people already use? Two questions, measured
separately: pages, and datasets.

## Pages (0.9.2)

### The short version

**4,200 fresh pages** on 3,378 sites in 37 languages, drawn at random from 7,385 fresh pages that no earlier table,
test or rule had used. 12 tools, the same bytes for each, with the status code and the response headers. The
conditions (what counts as wrong, which rows are shown, which truth is the headline) were written down before any
tool scored any of these pages, and whatever came out is published. Brackets are 95% confidence intervals.

Two truths, both fixed in advance:

- **With the address given (the headline).** falseok also gets the address that was requested and the address the
  request ended at (`url` and `final_url`, what `check_response` fills in). None of the other tools judges a page by the
  address that was requested, and that is the difference being measured. A made-up address on
  a real site (a path that cannot exist) answered with a normal status counts as unusable for every tool, whatever the
  page looks like: the caller asked for a page that does not exist and got something else. 14 such pages had been
  labelled real. Labels: **2,919** real, **512** anti-bot blocks, **560** other refusals, **207** empty; 2 pages got
  no label and are left out. Of the 1,279 unusable pages, **336** came back without an error status.
- **From the page alone.** falseok gets the body, status and headers only; labels exactly as the reviewers gave them
  (2,933 real, 512 blocks, 546 other refusals, 207 empty; 322 unusable pages without an error status).

**Wrong verdicts, with the address given** (an unusable page let through, or a real page flagged, out of all 4,198):
falseok **1.88%** (79), the next best tool 7.58% (318), the best tool built for the same job 14.96%: 4.0 times fewer
wrong verdicts than the next best.

| tool | built to catch (its own claim) | wrong verdicts | blocks caught /512 | real pages flagged /2,919 | unusable "200 OK" /336 | all unusable /1,279 | correct |
|---|---|---|---|---|---|---|---|
| **falseok 0.9.2** | any unusable page: blocks, refusals, not found, empty | **1.9% [1.5, 2.3]** | **509** (99.4% [98.3, 99.8]) | 17 (0.6% [0.4, 0.9]) | **274** (81.5% [77.1, 85.3]) | **1,217** | **98.1%** |
| the ban rule of the most used proxy-rotation add-on | bans: any status but 200/301/302, or an empty 200 | 7.6% [6.8, 8.4] | 488 | 1 (0.0% [0.0, 0.2]) | 19 (5.7%) | 962 | 92.4% |
| status-code check (4xx/5xx = bad) | the server's own error status | 8.0% [7.2, 8.9] | 487 | **0** (0.0% [0.0, 0.1]) | 0 (0.0%) | 943 | 92.0% |
| page-size check (under 10 KB = bad) | pages too small to be real | 13.1% [12.1, 14.1] | 454 | 54 (1.8% [1.4, 2.4]) | 174 (51.8%) | 785 | 86.9% |
| a Rust scraper's anti-bot classifier | anti-bot blocks and silent blocks, from status + HTML | 15.0% [13.9, 16.1] | 484 | 3 (0.1% [0.0, 0.3]) | 111 (33.0%) | 654 | 85.0% |
| the blocked-page detector of a popular Python crawler | anti-bot blocks, silent blocks and empty shells, from status + HTML | 15.0% [13.9, 16.1] | 483 | 3 (0.1% [0.0, 0.3]) | 111 (33.0%) | 653 | 85.0% |
| the blocked-request rule of a major crawling framework | status 401/403/429 or a known challenge element | 19.0% [17.8, 20.2] | 473 | **0** (0.0% [0.0, 0.1]) | 2 (0.6%) | 482 | 81.0% |
| a new Python response classifier | blocks, challenges, soft 404, login walls, empty shells | 21.5% [20.3, 22.8] | 322 | 11 (0.4% [0.2, 0.7]) | 65 (19.3%) | 388 | 78.5% |
| the most used anti-bot detector, JavaScript | anti-bot vendors' blocks | 23.3% [22.0, 24.6] | 288 | 1 (0.0% [0.0, 0.2]) | 14 (4.2%) | 303 | 76.7% |
| the challenge checks of the most used Cloudflare library | Cloudflare challenges and firewall blocks only | 30.5% [29.1, 31.9] | 0 | **0** (0.0% [0.0, 0.1]) | 0 (0.0%) | 0 | 69.5% |
| a Rust challenge detector | anti-bot challenges (to decide when to call a solver) | 37.5% [36.1, 39.0] | 335 | 760 (26.0% [24.5, 27.7]) | 35 (10.4%) | 463 | 62.5% |
| keyword search (captcha, blocked, access denied...) | block wording anywhere in the HTML | 63.6% [62.2, 65.1] | 397 | 2,236 (76.6% [75.0, 78.1]) | 166 (49.4%) | 844 | 36.4% |

**From the page alone** (out of all 4,198; real pages /2,933, unusable "200 OK" /322, all unusable /1,265):

| tool | wrong verdicts | blocks caught /512 | real pages flagged /2,933 | unusable "200 OK" /322 | all unusable /1,265 | correct |
|---|---|---|---|---|---|---|
| **falseok 0.9.2** | **2.2% [1.8, 2.7]** (93) | **509** | 16 (0.5% [0.3, 0.9]) | **245** (76.1% [71.1, 80.4]) | **1,188** | **97.8%** |
| the ban rule of the most used proxy-rotation add-on | 7.2% [6.5, 8.1] (304) | 488 | 1 (0.0% [0.0, 0.2]) | 19 (5.9%) | 962 | 92.8% |
| status-code check (4xx/5xx = bad) | 7.7% [6.9, 8.5] | 487 | **0** (0.0% [0.0, 0.1]) | 0 (0.0%) | 943 | 92.3% |
| page-size check (under 10 KB = bad) | 12.7% [11.8, 13.8] | 454 | 54 (1.8% [1.4, 2.4]) | 174 (54.0%) | 785 | 87.3% |
| a Rust scraper's anti-bot classifier | 14.6% [13.6, 15.7] | 484 | 3 (0.1% [0.0, 0.3]) | 111 (34.5%) | 654 | 85.4% |
| the blocked-page detector of a popular Python crawler | 14.6% [13.6, 15.8] | 483 | 3 (0.1% [0.0, 0.3]) | 111 (34.5%) | 653 | 85.4% |
| the blocked-request rule of a major crawling framework | 18.7% [17.5, 19.9] | 473 | **0** (0.0% [0.0, 0.1]) | 2 (0.6%) | 482 | 81.3% |
| a new Python response classifier | 21.2% [19.9, 22.4] | 322 | 11 (0.4% [0.2, 0.7]) | 65 (20.2%) | 388 | 78.8% |
| the most used anti-bot detector, JavaScript | 22.9% [21.7, 24.2] | 288 | 1 (0.0% [0.0, 0.2]) | 14 (4.3%) | 303 | 77.1% |
| the challenge checks of the most used Cloudflare library | 30.1% [28.8, 31.5] | 0 | **0** (0.0% [0.0, 0.1]) | 0 (0.0%) | 0 | 69.9% |
| a Rust challenge detector | 37.4% [36.0, 38.9] | 335 | 764 (26.0% [24.5, 27.7]) | 31 (9.6%) | 459 | 62.6% |
| keyword search (captcha, blocked, access denied...) | 63.8% [62.4, 65.3] | 397 | 2,247 (76.6% [75.0, 78.1]) | 155 (48.1%) | 833 | 36.2% |

The other tools get the same input in both tables; only the truth changes (the 14 made-up addresses), so their rows
move a little too. "Correct" counts every labelled page: a real page left alone, or an unusable page flagged; "wrong
verdicts" is the rest. Tools built for a narrower job are not wrong to skip what they never claimed.

**0.9.2 against 0.8.2.** Both were run on this set. With the address given they differ on one page (79 against 80
wrong verdicts: one more made-up address caught); from the page alone they give the same verdicts. This set does not
show 0.9 to be more accurate than 0.8.

**Where falseok loses: real pages flagged.** 17 of 2,919 (0.6%) with the address given; three tools flagged none, two
more flagged a single page. Those tools judge only the status code or a few known signatures, or decline to judge many
pages, and they catch 0 to 2 of the 336 unusable pages that came back without an error status, where falseok caught
274. **What it missed:** 3 of the 512 blocks.

**Speed** was not measured on this set; the 0.5 figures below are the last measured ones.

### How far a sure verdict goes

With the address given, falseok 0.9.2 was sure (`high`) on 3,393 of 4,198 pages (80.8% [79.6, 82.0]) and wrong on 8
of them (2.4 in 1,000): 1 of 1,061 sure "not ok" verdicts, 7 of 2,332 sure "ok" verdicts. 7 of the 336 unusable "200 OK"
pages were called ok with `high` confidence; 1 of 2,919 real pages was flagged with `high` confidence. Made-up
addresses answered with a status below 400: 49 of 68 caught (72.1% [60.4, 81.3]).

### How it was measured

1. **Conditions.** Written before the pages were downloaded: the two truths, the rows, what "next best" means, and
   that the numbers are published whatever they show.
2. **Freeze.** The code (Python and JavaScript) was frozen and hashed before the download.
3. **Pages.** The recipe of the 0.5 set, on sites no earlier set used: once each, from a home connection, with an
   honest user agent, no retries, no browser, no proxies. Home pages, deeper pages, searches and made-up addresses.
4. **Sample.** 4,200 pages drawn at random (fixed seed) from the 7,385 saved pages, after the freeze.
5. **Label.** From each page's status, title and visible text, never any tool's verdict. Two independent automatic
   reviewers from two vendors labelled every page and a third settled their disagreements: **R** real content,
   **A** anti-bot block, **O** other refusal, **E** nothing usable, **U** unclear. The 408 pages that came back `404`
   or `410` count as refusals without review.
6. **Re-check.** Every page with no majority label, every page where the label disagreed with a verdict of falseok
   0.8.2, falseok 0.9.2 or the next best tool (the proxy add-on's ban rule), and 100 random pages were judged again,
   blind, by stronger automatic reviewers: 460 pages. Of the 416 that already had a majority label, 41 changed; 2 pages
   stayed unclear and are left out.
7. **Score.** falseok counts a page as unusable when its verdict is anything but `ok`. Every other tool is run as its
   own code decides (or, for the crawling framework, its rule rebuilt from its source), on the same bytes, with the
   status and headers when it can use them.

## Pages: 0.5.0 on the 0.5 benchmark set (history)

### The short version

**4,200 fresh pages** on 4,082 sites in 38 languages, drawn at random from 6,514 fresh pages that no earlier table,
test or rule had used. 12 tools, the same bytes for each, with the status code and the response headers. Labels:
**2,894** real, **483** anti-bot blocks, **611** other refusals (not found, gone, server errors, login only, refused
without a vendor), **211** empty; 1 page got no label and is left out. Of the 1,305 unusable pages, **332** came back
without an error status. Brackets are 95% confidence intervals.

**Wrong verdicts** (an unusable page let through, or a real page flagged, out of all 4,199): falseok **2.0%**, the next
best tool 7.5%, the best tool built for the same job 15.3%.

| tool | built to catch (its own claim) | wrong verdicts | blocks caught /483 | real pages flagged /2,894 | unusable "200 OK" /332 | all unusable /1,305 | correct | ms per page |
|---|---|---|---|---|---|---|---|---|
| **falseok** | any unusable page: blocks, refusals, not found, empty | **2.0%** | **481** (99.6%, lower 95% bound 98.5%) | 16 (0.6% [0.3, 0.9]) | **263** | **1,236** | **98.0%** | 1.63 |
| the ban rule of the most used proxy-rotation add-on | bans: any status but 200/301/302, or an empty 200 | 7.5% | 456 | 1 ([0.0, 0.2]) | 17 | 990 | 92.5% | 0.13 |
| status-code check (4xx/5xx = bad) | the server's own error status | 7.9% | 455 | **0** ([0.0, 0.1]) | 0 | 973 | 92.1% | < 0.01 |
| page-size check (< 10 KB = bad) | pages too small to be real | 12.6% | 456 | 50 ([1.3, 2.3]) | 182 | 828 | 87.4% | < 0.01 |
| a Rust scraper's anti-bot classifier | anti-bot blocks and silent blocks, from status + HTML | 15.3% | 452 | 2 ([0.0, 0.3]) | 133 | 664 | 84.7% | 1.66 |
| the blocked-page detector of a popular Python crawler | anti-bot blocks, silent blocks and empty shells, from status + HTML | 15.3% | 452 | 2 ([0.0, 0.3]) | 133 | 663 | 84.7% | 3.26 |
| the blocked-request rule of a major crawling framework (rebuilt from its source) | status 401/403/429 or a known challenge element | 20.3% | 441 | **0** ([0.0, 0.1]) | 2 | 453 | 79.7% | 26.0 |
| a new Python response classifier | blocks, challenges, soft 404, login walls, empty shells | 22.4% | 305 | 10 ([0.2, 0.6]) | 69 | 373 | 77.6% | 52.0 |
| the most used anti-bot detector (JavaScript) | anti-bot vendors' blocks | 23.8% | 289 (59.8% [55.4, 64.1]) | **0** ([0.0, 0.1]) | 14 | 307 | 76.2% | 2.37 |
| the challenge checks of the most used Cloudflare library (newest code) | Cloudflare challenges and firewall blocks only | 31.1% | 0 | **0** ([0.0, 0.1]) | 0 | 0 | 68.9% | 0.01 |
| a Rust challenge detector | anti-bot challenges (to decide when to call a solver) | 38.1% | 318 | 747 (25.8% [24.3, 27.4]) | 50 | 451 | 61.9% | 0.18 |
| keyword search in the HTML (captcha, blocked, access denied...) | block wording anywhere in the HTML | 63.8% | 409 | 2,264 (78.2% [76.7, 79.7]) | 179 | 888 | 36.2% | 2.64 |

"Correct" counts every labelled page: a real page left alone, or an unusable page flagged; "wrong verdicts" is the
rest. Tools built for a narrower job are not wrong to skip what they never claimed. The new Python classifier also
declined to judge 1,117 of the 2,894 real pages; those count as not flagged. falseok 0.4.0 scored the same in every
column: on 7 pages its verdict differs from 0.5.0's, all of them pages both versions flagged.

**Where falseok loses: real pages flagged.** 16 of 2,894 (0.6%); four tools flagged none, one more flagged a single
page. Those tools judge only the status code or a few known signatures, or decline to judge many pages, and they catch
0 to 14 of the 332 unusable pages that came back without an error status, where falseok caught 263. **What it
missed:** 2 of the 483 blocks.

**Speed**, on all 4,200 pages held in memory, best of 5 warm passes, 3 rounds taking turns: falseok 1.63 ms a page in
each round; the most used JavaScript detector 2.43, 2.37 and 2.35. On the medians, falseok is **about 1.5 times
faster**. 0.4.0 and 0.5.0 measured the same way, in alternating rounds: 1.62 and 1.63 ms a page (medians).

### How far a sure verdict goes

Every verdict carries a confidence: `high`, `medium` or `low`. Measured on the same 4,199 labelled pages, this time
with `url` and `final_url` passed, where a made-up address on a real site that answered with a normal page counts as
unusable (the table above was measured without them).

| | 0.4.0 | 0.5.0 |
|---|---:|---:|
| pages it is sure about (`high`) | 3,382 of 4,199 (80.5%) | 3,385 of 4,199 (80.6%) |
| wrong when sure | 5 of 3,382 (1.5 in 1,000) | 5 of 3,385 (1.5 in 1,000 [1, 3]) |
| &nbsp;&nbsp;says not ok, sure: wrong | 1 of 1,100 | 1 of 1,103 |
| &nbsp;&nbsp;says ok, sure: wrong | 4 of 2,282 | 4 of 2,282 |
| wrong when sure, without the URL | 22 of 3,494 (6.3 in 1,000) | 22 of 3,497 (6.3 in 1,000) |
| unusable "200 OK" pages called ok with `high` confidence | 4 of 342 (1.2%) | 4 of 342 (1.2%) |
| real pages flagged with `medium` or `high` confidence | 7 of 2,884 (0.2%) | 7 of 2,884 (0.2%) |
| real pages flagged with `high` confidence | 1 of 2,884 | 1 of 2,884 |
| unusable "200 OK" caught, without the URL | 263 of 332 (79.2%) | 263 of 332 (79.2%) |
| unusable "200 OK" caught, with `url` and `final_url` | 289 of 342 (84.5%) | 289 of 342 (84.5%) |
| wrong verdicts, with `url` and `final_url` | 69 of 4,199 (1.6%) | 69 of 4,199 (1.6%) |
| made-up addresses with a status below 400, caught | 45 of 56 (27 without the URL) | 45 of 56 (27 without the URL) |

The 1.5 in 1,000 for a sure verdict is the same on a second fresh set: the 0.4 benchmark set gave 5 of 3,347. Run on
that set, 0.5.0 gives exactly the figures published for 0.4.0 there (111 wrong verdicts of 4,198 with the URL, `high`
on 3,347 pages, 5 of them wrong). Without the URL a sure verdict is wrong about four times as often: **pass `url` and
`final_url`.**

### Dead addresses answered with a normal page, with site memory

The page alone cannot show that a deep address answered with the site's home page is dead; the site memory can, once
it has seen the site. Paired check, no labels needed, on sites the memory had seen: 2,154 deep addresses each
answered with its own site's home page were still called `ok` with `high` confidence 242 times without memory, 2 times
with it; 0 of 2,452 real deep pages were flagged; made-up addresses answered with status 200 were caught 273 times of
326 (254 without memory). The thresholds were chosen on one half of the sites and these figures come from the other
half. Method and limits: [memory](memory.md).

### How it was measured

1. **Pages.** The same fetch as the 0.4 set: once each, from a home connection, with an honest user agent, no
   retries, no browser, no proxies. Home pages, deeper pages, searches and made-up addresses; status, response headers
   and body were saved.
2. **Freeze.** The code was frozen on 5 December at 17:41, before any tool scored any of these pages.
3. **Sample.** 4,200 pages drawn at random (fixed seed) from the 6,514 not used by any earlier table, test or rule,
   after the freeze.
4. **Label.** From each page's status, title and visible text, never any tool's verdict. Two independent automatic
   reviewers from two vendors labelled every page and a third settled their disagreements: **R** real content,
   **A** anti-bot block, **O** other refusal, **E** nothing usable. A label counts when at least two gave it. The 455
   pages that came back `404` or `410` count as refusals without review. Of the other 3,745, the first two agreed on
   3,658, the third settled most of the rest, and 4 were left without a label.
5. **Re-check.** Every page with no majority, and every page where the label disagreed with a verdict of falseok 0.4,
   falseok 0.5 or the next best tool (the proxy add-on's ban rule), was judged again, blind, by stronger automatic
   reviewers: two had to agree, and a third was asked only where they split. 341 pages, 52 labels changed, 1 page left
   without a label. Because the next best tool's disagreements were re-checked too, a wrong label was as likely to be
   fixed against falseok as for it.
6. **Score.** falseok counts a page as unusable when its verdict is anything but `ok`. Every other tool is run as its
   own code decides (or, for the crawling framework, its rule rebuilt from its source), on the same bytes, with the
   status and headers when it can use them.

### What it cannot do

- Tell a dead address answered with a normal page from the real page on a site it has not seen. Give it the URL, and
  on sites you scrape often, a [site memory](memory.md).
- See content that a browser builds with JavaScript. If your scraper already drives a browser, give falseok the
  rendered HTML; a browser second look did not make verdicts more accurate ([limits](limits.md)).
- Be sure about very short real pages: such a verdict is `low`, not `high`.
- Judge JSON API answers by measurement: the [API check](api.md) is unit-tested, not benchmarked.
- Correct the labels it is measured against beyond the re-check above: a wrong label that every re-checked tool
  happened to agree with stays in the count.

## Pages: 0.6.0 on a harder set (whole sites, made-up addresses)

The 0.5 table above is random pages. This set was built to be harder, to measure what 0.6 adds around the single page.

The 0.6 benchmark set: 4,096 pages from 600 sites drawn at random from 1,557 fresh sites that no earlier table, test or rule had used; every answer of a drawn site is in: the home page, up to five deep links, a search and two made-up addresses. The code was frozen before any tool scored any of these pages; the sample was drawn and labelled after that, by reviewers who never saw falseok's output. Two independent reviewers labelled every page and a third settled their disagreements, so a page counts when at least two gave it the same label; pages that came back `404` or `410` count as refusals without review. Pages with no majority label or a missing review, pages where a label disagreed with a verdict of falseok 0.5.2, falseok 0.6 or the next best tool, and 100 random pages were re-judged blind by stronger reviewers; a page counts when two of them agreed. Every tool judged the same bytes, with the status code and the response headers. 4,090 pages got a label: 2,657 real, 216 anti-bot blocks, 1,022 other refusals, 195 empty. 325 of the 1,433 unusable pages came back without an error status; the table calls them "200 OK". A wrong verdict is an unusable page let through or a real page flagged, out of all 4,090.

Why it is harder: two made-up addresses per site, one of them deep, and many of those come back as a page that looks
real: 126 of the 325 unusable pages that came back without an error status are made-up addresses (86 served as
a normal page, 40 as an empty one), and only one is an anti-bot block. Every tool scores lower than on the random pages; speed was not measured
on this set.

0.8.0 on the same pages (not in the table, which stays as frozen): 148 wrong verdicts instead of 150 (3.6%), 16 real
pages flagged instead of 18, every other column the same. These pages were among those used to choose 0.8's rules, so
this is not a fresh-set result.

| tool | wrong verdicts | blocks caught | unusable "200 OK" caught | real pages flagged | other refusals caught | empty pages caught |
|---|---:|---:|---:|---:|---:|---:|
| **falseok** | **3.7%** | **100%** | 59.4% | 0.7% | **92.5%** | **71.8%** |
| *Built for the same job* | | | | | | |
| a Rust scraper's anti-bot classifier | 26.0% | 96.8% | 20.0% | 0.4% | 10.8% | 31.8% |
| the blocked-page detector of a popular Python crawler | 26.0% | 96.8% | 20.0% | 0.4% | 10.8% | 31.8% |
| a new Python response classifier | 31.9% | 41.7% | 17.5% | 0.6% | 1.9% | 19.5% |
| the most used anti-bot detector, JavaScript | 32.6% | 41.7% | 2.2% | **0.0%** | 0.2% | 3.6% |
| a Rust challenge detector | 41.9% | 48.6% | 11.7% | 22.9% | 20.2% | 9.7% |
| *Rules inside scraping frameworks* | | | | | | |
| the ban rule of the most used proxy-rotation add-on | 7.6% | 99.5% | 4.3% | **0.0%** | 87.4% | 7.2% |
| the blocked-request rule of a major crawling framework | 29.8% | 93.1% | 0.0% | **0.0%** | 1.5% | 0.0% |
| the challenge checks of the most used Cloudflare library | 35.0% | 0.0% | 0.0% | **0.0%** | 0.0% | 0.0% |
| *One-line checks* | | | | | | |
| status-code check (4xx/5xx = bad) | 7.9% | 99.5% | 0.0% | **0.0%** | 87.4% | 0.0% |
| page-size check (under 10 KB = bad) | 23.0% | 88.0% | 26.5% | 2.3% | 29.3% | 32.8% |
| keyword search (captcha, blocked, access denied...) | 61.8% | 87.0% | **65.8%** | 80.4% | 71.4% | 62.6% |

On a single page 0.6.0 and 0.5.2 give the same verdict on every one of these pages. Keyword search catches more of
the unusable "200 OK" pages (65.8%) only because it flags 80.4% of the real pages too.

### With the address, and with site memory

| falseok 0.6.0 | page alone | with `url` and `final_url` | with site memory |
|---|---:|---:|---:|
| wrong verdicts | 150 of 4,090 (3.7%) | 3.9% | 3.7% |
| unusable "200 OK" caught | 193 of 325 (59.4%) | 235 of 374 (62.8%) | 250 of 374 (66.8%) |
| real pages flagged | 0.7% | 0.8% | 1.0% |

With the address given, made-up addresses that came back as a normal page count as unusable too, so the second and
third columns count more pages (374) than the first (325).

### How far a sure verdict goes on this set

With `url` and `final_url`: sure (`high`) on 3,176 of 4,090 pages (77.7%), wrong on 12 of them (3.8 in 1,000). All 12
are unusable pages called ok; none of the 1,165 sure "not ok" verdicts was wrong, and no real page was flagged with
`high` confidence. The 1.5 in 1,000 measured on the 0.4 and 0.5 sets does not hold on a set with this many dead
addresses dressed as pages.

### The probe

Measured apart, on 409 of these sites, with the design written before the fetch: a
probe address is made next to a fetched page, its answer registered, and a second made-up address is then checked.
76 second addresses answered with a 2xx status: falseok flagged 31 of them without the probe and **59 with it**
(60 of 77 with the two addresses swapped). Of 2,357 stored real-looking pages that were ok without the probe, 2 were
newly flagged. A probe made next to the home page adds almost nothing: sites answer an honest 404 there and a fake
200 deeper. See [probe.md](probe.md).

## Pages: 0.4.0 on the 0.4 benchmark set (history)

### The short version

**4,200 fresh pages** on 4,094 sites in 38 languages, drawn at random from 10,714 fresh pages that no earlier table,
test or rule had used. 12 tools, the same bytes for each, with the status code and the response headers. Labels:
**2,910** real, **507** anti-bot blocks, **556** other refusals (not found, gone, server errors, login only, refused
without a vendor), **225** empty; 2 pages got no label and are left out. Of the 1,288 unusable pages, **328** came back
without an error status. Brackets are 95% confidence intervals.

**Wrong verdicts** (an unusable page let through, or a real page flagged, out of all 4,198): falseok **2.5%**, the next
best tool 7.5%, the best tool built for the same job 15.0%.

| tool | built to catch (its own claim) | wrong verdicts | blocks caught /507 | real pages flagged /2,910 | unusable "200 OK" /328 | all unusable /1,288 | correct | ms per page |
|---|---|---|---|---|---|---|---|---|
| **falseok** | any unusable page: blocks, refusals, not found, empty | **2.5%** | **505** (99.6%, lower 95% bound 98.6%) | 22 (0.8% [0.5, 1.1]) | **244** | **1,204** | **97.5%** | 1.59 |
| the ban rule of the most used proxy-rotation add-on | bans: any status but 200/301/302, or an empty 200 | 7.5% | 489 | **0** ([0.0, 0.1]) | 13 | 973 | 92.5% | 0.13 |
| status-code check (4xx/5xx = bad) | the server's own error status | 7.8% | 487 | **0** ([0.0, 0.1]) | 0 | 960 | 92.2% | < 0.01 |
| page-size check (< 10 KB = bad) | pages too small to be real | 12.5% | 464 | 49 ([1.3, 2.2]) | 186 | 811 | 87.5% | < 0.01 |
| a Rust scraper's anti-bot classifier | anti-bot blocks and silent blocks, from status + HTML | 15.0% | 476 | 3 ([0.0, 0.3]) | 129 | 660 | 85.0% | 1.95 |
| the blocked-page detector of a popular Python crawler | anti-bot blocks, silent blocks and empty shells, from status + HTML | 15.1% | 476 | 3 ([0.0, 0.3]) | 129 | 658 | 84.9% | 3.13 |
| the blocked-request rule of a major crawling framework (rebuilt from its source) | status 401/403/429 or a known challenge element | 19.4% | 465 | **0** ([0.0, 0.1]) | 1 | 472 | 80.6% | 24.4 |
| a new Python response classifier | blocks, challenges, soft 404, login walls, empty shells | 21.6% | 327 | 10 ([0.2, 0.6]) | 67 | 393 | 78.4% | 53.5 |
| the most used anti-bot detector (JavaScript) | anti-bot vendors' blocks | 22.8% | 322 (63.5% [59.2, 67.6]) | **0** ([0.0, 0.1]) | 8 | 329 | 77.2% | 2.37 |
| the challenge checks of the most used Cloudflare library (newest code) | Cloudflare challenges and firewall blocks only | 30.7% | 0 | **0** ([0.0, 0.1]) | 0 | 0 | 69.3% | 0.01 |
| a Rust challenge detector | anti-bot challenges (to decide when to call a solver) | 35.7% | 324 | 649 (22.3% [20.8, 23.9]) | 33 | 440 | 64.3% | 0.18 |
| keyword search in the HTML (captcha, blocked, access denied...) | block wording anywhere in the HTML | 63.6% | 425 | 2,265 (77.8% [76.3, 79.3]) | 152 | 885 | 36.4% | 2.76 |

"Correct" counts every labelled page: a real page left alone, or an unusable page flagged; "wrong verdicts" is the
rest. Tools built for a narrower job are not wrong to skip what they never claimed. The new Python classifier also
declined to judge 1,124 of the 2,910 real pages; those count as not flagged. falseok scored the same in every column
with 0.3.0 and 0.4.0: 0.4 changed how sure it says it is, not what it says (the one verdict change, a search that
found nothing, made no difference to these counts).

**Where falseok loses: real pages flagged.** 22 of 2,910 (0.8%); five tools flagged none. Those tools judge only the
status code or a few known signatures, or decline to judge many pages, and they catch 0 to 13 of the 328 unusable
pages that came back without an error status, where falseok caught 244. **What it missed:** 2 of the 507 blocks.

**Speed**, on all 4,200 pages held in memory, best of 5 warm passes, 3 rounds taking turns: falseok 1.59, 1.59 and
1.69 ms a page; the most used JavaScript detector 2.37 in each round. On the medians, falseok is **about 1.5 times
faster**.

### How far a sure verdict goes

Every verdict carries a confidence: `high`, `medium` or `low`. Measured on the same 4,198 labelled pages, this time
with `url` and `final_url` passed, where a made-up address on a real site that answered with a normal page counts as
unusable (the table above was measured without them).

| | 0.3.0 | 0.4.0 |
|---|---:|---:|
| pages it is sure about (`high`) | 2,810 of 4,198 (66.9%) | 3,347 of 4,198 (79.7%) |
| wrong when sure | 14 of 2,810 (5.0 in 1,000 [3, 8]) | 5 of 3,347 (1.5 in 1,000 [1, 3]) |
| &nbsp;&nbsp;says not ok, sure: wrong | 1 of 508 | 1 of 1,086 |
| &nbsp;&nbsp;says ok, sure: wrong | 13 of 2,302 | 4 of 2,261 |
| wrong when sure, without the URL | 19 of 2,847 (6.7 in 1,000) | 23 of 3,492 (6.6 in 1,000) |
| unusable "200 OK" pages called ok with `high` confidence | 13 of 363 (3.6%) | 4 of 363 (1.1%) |
| real pages flagged with `medium` or `high` confidence | 15 of 2,875 (0.5%) | 11 of 2,875 (0.4%) |
| real pages flagged with `high` confidence | 1 of 2,875 | 1 of 2,875 |
| unusable "200 OK" caught, without the URL | 244 of 328 (74.4%) | 244 of 328 (74.4%) |
| unusable "200 OK" caught, with `url` and `final_url` | 278 of 363 (76.6%) | 278 of 363 (76.6%) |

Without the URL, 0.4 is sure on more pages but no less wrong when sure: a dead address answered with a normal
page gives nothing away in the page itself. **Pass `url` and `final_url`.**

### Dead addresses answered with a normal page

A paired check, no labels needed: 1,068 real deep addresses, each answered with its own site's home page (status 200,
no redirect), the way a site answers an address that no longer exists. 0.3.0 still called **23%** of them `ok` with
`high` confidence; 0.4.0 calls **12%** (it now checks whether the page carries the words of the address). The cost, on
2,301 real deep pages: the share that loses `high` went from 3.5% to 4.9%.

### How it was measured

1. **Pages.** Fetched once each, from a home connection, with an honest user agent, no retries, no browser, no
   proxies: what a simple scraper sees. Home pages, deeper pages, searches and made-up addresses; status, response
   headers and body were saved.
2. **Freeze.** The code was frozen on 5 December at 14:48, before any tool scored any of these pages.
3. **Sample.** 4,200 pages drawn at random (fixed seed) from the 10,714 not used by any earlier table, test or rule,
   after the freeze.
4. **Label.** From each page's status, title and visible text, never any tool's verdict. Two independent automatic
   reviewers from two vendors labelled every page and a third settled their disagreements: **R** real content,
   **A** anti-bot block, **O** other refusal, **E** nothing usable. A label counts when at least two gave it. The 426
   pages that came back `404` or `410` count as refusals without review. The first two agreed on 3,650 pages, the
   third settled 94, and 31 were left without a label.
5. **Re-check.** Pages with no majority, and pages where the label disagreed with a verdict falseok was sure about
   (52 in all), were judged again, blind, by two or three stronger automatic reviewers per page, from three vendors.
   Three answered on most pages, two on some; with two they had to agree, otherwise the page is left out. This settled
   30 of the 31 pages without a label and changed 12 of the 21 disputed labels; 2 pages are left out.
6. **Score.** falseok counts a page as unusable when its verdict is anything but `ok`. Every other tool is run as its
   own code decides (or, for the crawling framework, its rule rebuilt from its source), on the same bytes, with the
   status and headers when it can use them.

Two earlier fresh samples were used up while 0.4 was being tuned and are not shown: their numbers describe pages the
rules were tuned on.

### What it cannot do

- Tell a dead address answered with a normal page from the real page, when it only has the page: give it the URL.
  Even with the URL, about 1 in 8 such pages still gets a sure `ok` (see above).
- See content that a browser builds with JavaScript. If your scraper already drives a browser, give falseok the
  rendered HTML.
- Be sure about very short real pages: a splash page with a logo and one link looks like an empty shell, so such a
  verdict is `low`, not `high`.
- Correct the labels it is measured against. Only pages whose label disagreed with a sure verdict were re-checked, so a
  wrong label that happens to agree with falseok stays in the count.

## Pages: 0.3.0 on an earlier fresh set (history)

This was the published proof for 0.3.0. 0.4 was then tuned partly on these pages, so they now count as a working set;
the numbers stay here as history and are not quoted for 0.4.

### The short version

**982 fresh pages**, drawn at random from 40,432 pages fetched from 30,066 sites in 38 languages, which no rule of any
falseok version was written or tuned on. 12 tools, the same bytes for each, with the status code and the response
headers. Labels: **656** real, **117** anti-bot blocks, **141** other refusals (not found, gone, server errors, login
only, refused without a vendor), **68** empty. Of the 326 unusable pages, **104** came back without an error status.
Brackets are 95% confidence intervals.

**Wrong verdicts** (an unusable page let through, or a real page flagged, out of all 982): falseok **3.2%**, the next
best tool 9.9%, the best tools built for the same job 16.8%.

| tool | built to catch (its own claim) | wrong verdicts | blocks caught /117 | real pages flagged /656 | unusable "200 OK" /104 | all unusable /326 | correct | ms per page |
|---|---|---|---|---|---|---|---|---|
| **falseok** | any unusable page: blocks, refusals, not found, empty | **3.2%** | **114** (97.4% [92.7, 99.1]) | 3 (0.5% [0.2, 1.3]) | **76** | **298** | **96.8%** | 1.59 |
| the ban rule of the most used proxy-rotation add-on | bans: any status but 200/301/302, or an empty 200 | 9.9% | 113 | **0** ([0.0, 0.6]) | 7 | 229 | 90.1% | 0.12 |
| status-code check (4xx/5xx = bad) | the server's own error status | 10.6% | 112 | **0** ([0.0, 0.6]) | 0 | 222 | 89.4% | < 0.01 |
| page-size check (< 10 KB = bad) | pages too small to be real | 14.6% | 108 | 10 ([0.8, 2.8]) | 44 | 193 | 85.4% | < 0.01 |
| a Rust scraper's anti-bot classifier | anti-bot blocks and silent blocks, from status + HTML | 16.8% | 111 | 1 ([0.0, 0.9]) | 35 | 162 | 83.2% | 1.68 |
| the blocked-page detector of a popular Python crawler | anti-bot blocks, silent blocks and empty shells, from status + HTML | 16.8% | 111 | 1 ([0.0, 0.9]) | 35 | 162 | 83.2% | 3.15 |
| the blocked-request rule of a major crawling framework (rebuilt from its source) | status 401/403/429 or a known challenge element | 21.9% | 110 | **0** ([0.0, 0.6]) | 0 | 111 | 78.1% | 22.7 |
| a new Python response classifier | blocks, challenges, soft 404, login walls, empty shells | 23.5% | 76 | 2 ([0.1, 1.1]) | 21 | 97 | 76.5% | 49.5 |
| the most used anti-bot detector (JavaScript) | anti-bot vendors' blocks | 25.3% | 74 (63.2% [54.2, 71.4]) | **0** ([0.0, 0.6]) | 4 | 78 | 74.7% | 2.21 |
| the challenge checks of the most used Cloudflare library (newest code) | Cloudflare challenges and firewall blocks only | 33.2% | 0 | **0** ([0.0, 0.6]) | 0 | 0 | 66.8% | 0.02 |
| a Rust challenge detector | anti-bot challenges (to decide when to call a solver) | 39.6% | 75 | 170 (25.9% [22.7, 29.4]) | 15 | 107 | 60.4% | 0.17 |
| keyword search in the HTML (captcha, blocked, access denied...) | block wording anywhere in the HTML | 63.6% | 98 | 507 (77.3% [73.9, 80.3]) | 53 | 208 | 36.4% | 2.89 |

"Correct" counts every labelled page: a real page left alone, or an unusable page flagged; "wrong verdicts" is the
rest. Tools built for a narrower job are not wrong to skip what they never claimed; the column next to the name says
what each one is for. The new Python classifier also declined to judge 251 of the 656 real pages; those count as not
flagged.

### Where falseok loses

**Real pages flagged: 3 of 656 (0.5%). Five tools flagged none, two more flagged a single page.** The 3 were short
real pages, with 33, 57 and 961 characters of visible text, called empty (`empty_shell`). None was called an anti-bot
block.

The tools with no false alarm judge only the status code or a few known signatures, or decline to judge many pages.
That is why they stay quiet on real pages, and also why they catch 0 to 7 of the 104 unusable pages that came back
without an error status, where falseok caught 76.

**Blocks caught: ahead by one or two, not by much.** falseok caught 114 of 117; the proxy add-on's ban rule 113 and
the plain status check 112: on this set almost every block came with an error status. The 3 it missed were all served with status
`200` (a captcha page in Russian, a puzzle check in Slovak, a refusal in Korean whose text arrived garbled); the Rust
anti-bot classifier and the Python crawler's detector each caught two of them.

### Against the most used anti-bot detector

| | falseok | the detector |
|---|---|---|
| anti-bot blocks caught | **114 of 117** (97.4% [92.7, 99.1]) | 74 of 117 (63.2% [54.2, 71.4]) |
| the same, from the page alone (no status, no headers) | **111 of 117** (94.9% [89.3, 97.6]) | 61 of 117 (52.1% [43.2, 61.0]) |
| blocks only one of the two caught | **40** | 0 |
| other refusals caught | **127 of 141** (90.1% [84.0, 94.0]) | 1 of 141 |
| empty pages caught | **57 of 68** (83.8% [73.3, 90.7]) | 3 of 68 |
| every unusable page | **298 of 326** (91.4% [87.9, 94.0]) | 78 of 326 (23.9% [19.6, 28.8]) |
| real pages flagged | 3 of 656 | **0 of 656** |

Speed, on all 982 pages held in memory, best of 5 warm passes, 3 rounds taking turns: falseok 1.59, 1.59 and 1.58 ms
a page; the detector 2.30, 2.21 and 2.23. On the medians, falseok is **about 1.4 times faster**. It is level with the
Rust classifier (1.68 ms), and slower than the one-line checks (status code, page size, the proxy add-on's ban rule,
the Cloudflare checks, the Rust challenge detector), which read almost nothing or stop at the first match.
Downloading a page takes 500 to 3,000 ms, so either way the check is noise.

### Page not found: 5,315 made-up addresses

On each site, one address that cannot exist (a made-up path), fetched the same way. Every one of them should be
flagged, so no label is needed: any verdict but `ok` is right.

- With the status and headers: **4,910 of 5,315** (92.4% [91.6, 93.1]).
- The 232 that answered `200 OK` at the address asked for (a "not found" page dressed as a page): **173** (74.6%
  [68.6, 79.7]).
- With the addresses too (`url=` and `final_url=`, new in 0.3), which catches redirects to a home or sign-in page:
  **5,158 of 5,315** (97.0% [96.6, 97.5]).
- From the page alone, no status: 3,922 of 5,315 (73.8% [72.6, 75.0]).

Among the 982 labelled pages, the 95 that answered `404` or `410` were all caught with the status, 76 of 95 from the
page alone.

**With the addresses on the labelled pages.** Passing `url` and `final_url` on the 982 caught 8 more unusable pages
(made-up addresses that redirected to the site's home page) and flagged no more real pages: 23 wrong verdicts (2.3%)
instead of 31 (3.2%). The main table is scored without the addresses.

### Without the status code

Judging the body alone, on the same 982 pages with the same frozen code: 111 of 117 blocks, 269 of 326 unusable pages
(82.5% [78.0, 86.3]), 3 of 656 real pages flagged, 93.9% correct overall.

### How it was measured

1. **Sites.** 30,066 sites sampled automatically, country by country, from a public list of the most visited sites,
   leaving out every site used in earlier sets. From each: the home page, then a deeper page, a search and a made-up
   address where they could be found. 40,432 pages came back.
2. **Fetch.** One request per URL, from a home connection, with an honest user agent, no retries, no browser, no
   proxies: what a simple scraper sees. Status, response headers and body were saved.
3. **Sample.** 2,000 pages drawn at random (fixed seed), leaving out the few pages whose verdict had changed while
   0.3 was being written. Even ids were used to look for mistakes and fix rules; **only the odd ids are scored here,
   and no rule was written from them.**
4. **Label.** Every page was labelled from its status, title and visible text, without any tool's verdict, by three
   independent automatic reviewers (two from one vendor, one from another): **R** real content, **A** anti-bot block,
   **O** other refusal, **E** nothing usable. A label counts when at least two reviewers gave the same one. Of the 982
   odd-id pages, all three agreed on 581; 377 had two matching answers (the third reviewer did not answer); 16 were
   settled 2 to 1; 8 had no majority.
5. **Re-check.** The 144 hardest pages of the whole sample (split votes, pages where the reviewers agreed but falseok did not,
   and a random handful of easy ones) were judged again, by hand and on screenshots of the page as a browser shows it,
   and that label wins. In the scored half this settled the 8 split pages and changed 13 labels (8 real -> other
   refusal, most of them made-up addresses that had redirected to a home page; 2 real -> empty; 1 empty -> real,
   1 empty -> other refusal, 1 empty -> anti-bot block). All 982 odd-id pages now have a label.
6. **Freeze.** The SHA-256 of every source file and of `signatures.json` of 0.3.0 was recorded before any other tool
   was run on these pages; nothing in falseok changed afterwards. Honest about order: the three versions of falseok
   (0.1, 0.2, 0.3) had been run on these pages before the freeze, to compare them, and falseok's verdict was one of
   the reasons a page was picked for the re-check (never shown to the person judging it); no rule was changed after it.
7. **Score.** falseok counts a page as unusable when its verdict is anything but `ok`. Every other tool is run as its
   own code decides (or, for the crawling framework, its rule rebuilt from its source), on the same bytes, with the
   status and headers when it can use them.

### What the status code misses

**104 of the 326 unusable pages came back without an error status**: blocks, logins, empty shells and "not found"
pages that say so only in the text. A status check calls all of them a success.

### What keyword search costs

Searching the HTML for block words flags **507 of 656 real pages** (77%): anti-bot vendors' scripts, captcha widgets
on sign-up forms and cookie banners sit on ordinary pages. falseok uses the same words, but only counts them on pages
with little visible text.

## Pages: 0.2.0 on test7 (history)

This was the published proof for 0.2.0. 0.3 was then tuned partly on these pages, so they now count as a working set;
the numbers stay here as history and are not quoted for 0.3.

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

### Without the status code (0.2.0)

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
