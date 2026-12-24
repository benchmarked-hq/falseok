# Changelog

## 1.0.1 (2026-12-24)

### Fixed

- `check_answer`: a total you name (`total="reviewsCount"`) is read again when the part that holds it also holds a list
  (`"metadata": {"reviewsCount": 700, "reviewTags": [...]}`). 2 reviews taken where 10 were asked is `missing_rows` on 25 of
  25 answers of one site; 1.0.0 caught none. A total nobody named, in such a part, is still not read: it may count the
  other list.
- `check_answer` is faster on long pages, in both languages: accents and separators are cleaned in fewer passes, and each
  row is read once however many texts `asked` holds. The verdicts are the same.

## 1.0.0 (2026-12-24)

The names, fields, exit codes and file formats are now a promise for every 1.x release: docs/stability.md. Page rules
are those of 0.9.2: on the 4,200 pages of the 0.9 benchmark every result is identical, with and without addresses, in
both languages.

### Breaking

- `falseok data` refuses a JSON file that is one object with an empty list and no rows, such as
  `{"hotels": [], "count": 0}` (exit code 2). It used to pass as a dataset of one row. Known collection names
  (`{"items": []}`) still count as zero rows. Save a single record as a list or as JSON Lines.
- `check_response` / `checkResponse` (and `checkFetch`, and the site memory's version) read a JSON body that looked
  `ok` once more with the API rules, so `{"error": "quota"}` with status 200 is no longer `ok`. `allow_categories` and
  `disable_ids` apply to it too. `check_page` is unchanged.

### Added

- `check_answer` / `checkAnswer`: is this the answer to what you asked? Give it the rows your parser took and what you
  asked for. New verdicts: `wrong_page` (the page never names it), `wrong_rows` (the rows are elsewhere, or about
  something else) and `missing_rows` (the page announces more than you took). An empty results page that does not repeat
  the search stays `ok` with the signal `asked-not-named`. On two sets of new sites `wrong_page` caught 89 of 111 and 82 of
  108 that had ignored the search and was wrong on 12 of 954 (over our own limit of 1%) and 4 of 816 real results pages;
  a plain word check lets fewer wrong answers pass overall. Every figure and the known misses: docs/answer.md.
- `falseok data --asked TEXT` and `--place PLACE` (`compare(..., asked=, place=)`): the same question for a saved file
  that answers one search. New issue: `rows_not_asked`.
- `falseok run --keep DIR` saves the pages that were not real, with the reason.
- `falseok run <command>`: start a scraper as it is and judge every response it gets, in Python (requests, httpx,
  aiohttp, curl_cffi, urllib, urllib3, impit, Scrapy, Playwright) and Node (fetch, undici, everything on http, https and
  http2, impit, Playwright). `--data FILE` lists the rows that came from pages that were not real, `-o FILE` saves every
  result, `--fail-rate` gives exit code 3. Both packages follow both languages: docs/run.md.
- `falseok data --min-rows N` and `--require FIELD[:SHARE]` (`compare(..., min_rows=, require=)`): a run that must bring
  at least N rows, and fields that must be filled in every row or in a share of them. They need no earlier run. New
  issues: `rows_below_min` and `field_below_min`.
- The dataset check in JavaScript: `npx falseok data`, `compare`, `checkRows`, `loadRows`. Same options, issues and
  output as Python.

### Fixed

- CSV files are split by one short rule instead of Python's `csv.Sniffer`, whose answer depends on the Python version.
  When no doubled quote stood in the first 8 KB, a later `"Chicken ""wings"", hot"` was cut at its comma; one real file
  of 1,000 rows was read as 3,704. Files with old Mac line ends are read too.
- CSV files: a header such as `Price, EUR;Name` no longer splits a semicolon or tab file at its commas; blank lines and
  Excel's `sep=;` line before the header are skipped; a run of HTML comments at the top no longer stalls the reader.
- `falseok data` never takes the `errors` list of an answer for rows: `{"items": [], "errors": [{...}]}` is an empty
  dataset, and a file with nothing but errors is refused.
- `check_api`: a record with a numeric `code` field is not an error when it says `success: true` or carries only a
  title; an answer sent as `application/problem+json` is one even without a `status` in the body.
- An empty page sent with status 202 (accepted, not ready) gets the action `retry`, not `drop`.

## 0.9.2 (2026-12-19)

One release for everything since 0.8.2. Read "Breaking" before you upgrade: the JSON shape of the CLI changed.

### Breaking

- Python result dictionaries and JavaScript results include the boolean `ok`.
- CLI JSON now has one shape for page, API and data checks. Read `results` and `errors` as arrays alongside
  `schema_version` (1), `falseok_version` and `summary`. Input errors (2) take precedence over a tripped brake (3).
- API checks return `invalid_payload` for broken JSON, XML, binary data and ordinary HTML. HTML block verdicts remain.
  Block headers and HTTP 429 count across body formats. JSON and declared XML skip page markup rules.
- Memory files require the version 1 schema. Invalid files stop the CLI with exit code 2.
- Data checks reject HTML and malformed JSON files and count empty collection envelopes as zero rows.
- The JavaScript CLI no longer accepts the unused `--jobs` option.
- HTML reports hide query values by default. Use `--show-query` to include them.
  Report summaries include kind counts and recoveries.
- Python wildcard imports omit the experimental `compare_rendered`. Explicit imports still work.

### Fixes and additions

- Memory writes replace the file atomically. API history needs evidence of items and distinguishes object requests.
- Both ports handle long character references, rule exclusions on binary bodies, iterator exclusions, text totals,
  JSONP null and case-insensitive backreferences. Short challenge markers need vendor context.
- A healthy qualifying host window prevents a whole-run brake. RunStats can track kinds and finalize retries by ID.
- Data comparison uses whole values and exact counts at the empty-share threshold. Empty grouped scrapes report
  lost rows. Path objects and damaged gzip inputs are handled.
- Python accepts decimal strings for `min_text`, epoch milliseconds for `now` and `jobs=0` for all cores.
  `--brake-rate` also works as a name for `--fail-rate`.
- Added API response adapters, inline Python CLI headers, API batches and expectation flags, page `--min-text`
  and CLI controls for both remaining data thresholds. JavaScript response adapters accept byte views.

### Detection

- More soft 404s caught when you pass the address you asked for (`url`) and the address you reached
  (`final_url` in Python, `finalUrl` in JavaScript): misplaced or invented addresses answered with a normal page.
  The new `lost-slug` signal has low confidence. Check the result before dropping a page if your site identifies
  content by a numeric ID.
- A redirect to a home page can pass when the requested name matches the landing page title or the new host.
- A full page with substantial visible paragraphs and no signs of failure can return `ok` with low confidence
  behind a 5xx status. The reason includes the status code. CDN errors in the 52x range stay flagged.
- An exact Radware block title with a matching gate or vendor resource gives a high-confidence captcha verdict.

## 0.8.2 (2026-12-12)

Verdict fixes from real runs, the same in both languages.

- An error status (400 and up) with an empty body is now `http_error` ("HTTP status 404"), not `empty_shell`
  ("the response is empty"): the status speaks first. The action is unchanged for 404 (drop) and 5xx (retry);
  an empty 401/403/407/451 now gets `stop`, the usual action for those statuses.
- New rule `banned-access` (soft_block): the short "The owner of this website has banned your access / IP" page,
  sent as 403 with no anti-bot header, was named `empty_shell`.
- `kasada` now needs Kasada's script (`ips.js?`) or its `KPSDK` object in code (`KPSDK.x`, `window.KPSDK`): the five
  letters alone matched random tokens on good pages.
- Regression tests: a PerimeterX block page (`px-captcha`) stays `challenge`; a Cloudflare challenge sent as 403
  with `cf-mitigated: challenge` stays `challenge`.

## 0.8.1 (2026-12-10)

Fixes to the data check and a new report look. Page verdicts are unchanged in both languages.

- The data check (`falseok data`, `check_rows`) no longer calls a row fake because a
  block phrase sits deep inside a long free-text value (a description or review over 400 characters); the phrase still
  counts when it opens the text, in a short value, or inside stored markup. Short codes and bare numbers ("530", "503")
  never matched and a test now pins that. Python only (the data check has no JavaScript twin); page verdicts unchanged.
- `falseok data --group <field>` (and `compare(..., group=)`): a field equal on every row of a run that read one input
  (a hotel on its reviews) is no longer `field_constant`; it still is when the run read two or more inputs and the value
  is the same across them. With no `--group`, the usual input-echo fields (search, query, keywords, input, startUrl ...)
  are tried; with none found the old behaviour stays.
- A field empty in all rows with no `--vs` run to compare is now a note (`DataReport.notes`, "note:" lines in the text
  output, `"notes"` in the JSON), not a break: `ok` and the exit code ignore it. With a baseline where the field was
  filled it stays a `field_emptied` break.
- `falseok report` has a new look: the ghost logo and wordmark, a usable-share tile, four number cards, labelled bars
  per verdict, verdict / signal / action chips in the not-usable table (rows past the first 50 folded under one
  "more pages" button), a small identity block, and light and dark following the system setting. Same numbers, same
  JSON, same flags and badge; the page still loads nothing from the internet and needs no JavaScript. Python and
  JavaScript still write the same bytes. Long page names and URLs wrap inside their column.

## 0.8.0 (2026-12-09)

Fewer false captcha alarms on normal pages, and more error pages served as `200` caught. Same results as 0.7.0 in
both languages on every page these changes do not touch (218 of 41,664 stored unlabelled pages differ, most of them
Cloudflare error pages now caught).

- Captcha widgets (reCAPTCHA, hCaptcha, Turnstile) count only when they sit in the page's real markup: a tag, with the
  widget's exact class name. A widget address inside a cookie-banner vendor list, a script's JSON, a stylesheet or
  plain text no longer makes a normal page `captcha` (the case that started it: a contact page whose cookie-consent
  settings named hCaptcha).
- A captcha inside a form the visitor fills in (contact, comment, newsletter, signup) guards that form, not the page:
  the page stays `ok`. A captcha beside a login form on a short page is now `login_wall` (it was `captcha`).
- New rules for error pages served with `200`: Cloudflare 5xx (`cf-error-5xx`) and 1xxx (`cf-error-1xxx`) error
  pages, F5 "The requested URL was rejected" (`f5-url-rejected`, also by its support ID), Fortinet "Web Page Blocked"
  (`fortinet-web-blocked`). Verdict `soft_block`.
- The Akamai "Access Denied" rule needs all four parts of its "Reference #" line.
- A body that cannot be read as a page (binary, PDF) still gets the header rules, and a status of 400 or more makes
  it `http_error`.
- `disable_ids` / `allow_categories` (JS `disableIds` / `allowCategories`) now apply before the "not rendered" test,
  so a rule you turned off no longer hides an empty page.

On the three public benchmark sets (HTML only; they also helped choose between candidate rules, so not a fresh-set
proof): wrong verdicts 6.34% -> 5.93%, false alarms 56 -> 54, other
refusals dressed as pages missed 543 -> 494. With the status code and headers given, as in the README table, most of
these pages were already caught by their error status: that table is the same with 0.8.0, and on the harder set 2
fewer real pages are flagged (18 -> 16 of 2,657).

## 0.7.0 (2026-12-08)

A block that answers with a valid, empty API result (`200`, well-formed JSON, zero results for every request). Without
the new options every result is the same as 0.6.0, pages and API answers, in both languages (one message text aside,
below).

- `check_api(..., expect_more=True)` (JS `expectMore`): the previous page said there was more; an `ok` answer with no
  items becomes `empty_shell`, `low` confidence, action `retry`, signal `api-empty-after-more`.
- `SiteMemory.check_api(body, url=..., request=...)` (JS `memory.checkApi`): per endpoint (host + path), after it
  answered with items, 4 different requests in a row answered with no items make each further empty answer
  `empty_shell`, `low` confidence, signal `api-empty-run`. Not saved with the memory. Each different URL query or
  `request` is a different request, cursors and page numbers included (a blocked list paged on is caught); a request
  over 256 characters is kept as a hash.
- An answer counts as "no items" only when every part of it was read: JSON nested deeper than 6 objects is never
  treated as empty.
- JavaScript: a `Map` given to `checkApi` (the shape the package's own JSON reader gives) keeps a float as a float, so
  `{"count": 0.0}` shows as `0.0` in a reason, as in Python (0.6.0 showed `0`).
- README: the control-query recipe with `expect=`.

## 0.6.0 (2026-12-07)

Without the new options, 1,047 of 44,244 stored results differ from 0.5.2: `action` alone in 1,043 (the two `action`
changes below), and 4 pages newly `empty_shell` by the placeholder rule below. Every other result is the same, field
for field, in both languages.

- New option `expect` (both languages, and the command line): say what a good page must contain, as a text, a list
  of texts (any of them), a compiled pattern, or `{"all", "any", "pattern", "keys"}` (`keys`: dotted paths that must
  exist and not be null in a JSON body). An `ok` page without it becomes the new verdict `missing_content` (confidence
  `high`, action `drop`, signal `expect-missing`); any other verdict stays. New result field `expected` (`True` /
  `False`), present in `to_dict()` only when `expect` was given. Also in `check_api` / `checkApi`, `check_pages`,
  `SiteMemory` (a `missing_content` page is not remembered as good). CLI: `falseok page --expect TEXT`,
  `--expect-all TEXT`, `--expect-pattern REGEX`; `falseok api --expect TEXT`, `--expect-keys a.b,c`. Without
  `expect` nothing changes. See `docs/expect.md`.
- New probe in `SiteMemory` (both languages): `probe_url(url)` / `probeUrl` makes an address of the site that cannot
  exist, the caller fetches it, `register_probe(...)` / `registerProbe` keeps the answer (`honest`, `soft`, `redirect`
  or `unknown`). A later deep page the core calls `ok` that is the same "not found" page (the same fingerprint as the
  probe's answer), or that ended where the probe was sent, becomes `soft_404` (confidence `high`, signal
  `probe-not-found`); make the probe next to the pages you fetch. Saved with the memory (a new `probes` key, only
  when used; 0.5 files load). falseok still never touches the network. Without a probe nothing changes. See
  `docs/probe.md`.
- Probe guards: a probe answered with the very page it was made next to (new kind `same-as-page`, or that page checked later) is dropped, and the page asked for at a stored redirect target is never flagged (new `anchor=` / `{ anchor }`).
- New `RunStats` (both languages): ok / not-ok counts per site over the last pages and for the whole run, with
  `tripped(limit)`. CLI: `falseok page ... --fail-rate 0.3 [--fail-rate-min 20]` prints one line per site over the
  limit to stderr and exits with the new code 3. Without the flag nothing changes. See `docs/run-brake.md`.
- New `check_response(resp)` (Python) and `checkResponse(res)` / `checkFetch(res)` (JavaScript), plus
  `SiteMemory.check_response` / `checkResponse`: pass your HTTP client's response and the body, status, headers and
  both addresses are filled in (requests, httpx, aiohttp, urllib, urllib3, scrapy; fetch, undici, axios, got). Same
  result as `check_page` with the same values; no new dependency. See `docs/adapters.md`.
- `action` for a site that is down for now: a `soft_block` page whose only `soft_block` signals are
  `server-error-code`, `under-maintenance`, `php-fatal-error`, `something-went-wrong` or `unavailable-title` now says
  `retry` (`backoff` when the server sent `Retry-After`) instead of `stop`. Any other `soft_block` signal on the page
  (access denied, automated access, geo block, ...) keeps `stop`. Stored results: 58 of 44,244 (56 `retry`, 2
  `backoff`).
- `action` for an `empty_shell` page with no `<script>` at all: a browser would show the same page, so it no longer
  says `render_js`. It says `retry` (`backoff` with `Retry-After`) when the status is 408, 425, 429 or 5xx, else
  `drop` (an empty response included). Stored results: 901 `drop`, 84 `retry`. Pages with a script keep `render_js`.
- One rule changed (both languages): a page under 3,000 characters of text, with 4 or more scripts, that shows two or
  more unfilled `{{placeholders}}` is `empty_shell` (signal `not-rendered`, "unfilled {{template}} placeholders") when
  the text left once the placeholders are taken out is under 500 characters. Before, the page's whole text had to be
  under 500 characters, so a page made mostly of long unfilled placeholders passed as `ok`. Stored results: 4 of
  44,244 change verdict.
- JavaScript: `checkPage` is about a third faster on stored real pages, with the same result in every field (44,244
  stored results compared).
- Memory: a Python result that has not read `text_length` / `script_count` yet held the whole page several times
  over (10,000 results of real pages: 6.9 GB). It now holds only the part of the page not read yet (1.6 GB); the
  values are still measured only when read, and are the same.
- Memory (JavaScript): `title`, `canonical_url` and `meta_refresh` were pieces cut from the page string, and in V8
  such a piece keeps the whole page alive (10,000 results: 2.5 GB). They are now their own strings (42 MB).

## 0.5.2 (2026-12-06)

Page verdicts, rules and signatures are unchanged. New are the sharing tools in JavaScript and a new badge.

- New badge in both languages: the falseok brand badge (dark card, the ghost, "false**ok**", a divider, then
  "checked" or "1,240 pages · 97% usable"), 32 pixels high, 170 wide when plain. It uses only the reader's system
  fonts and places and sizes every word itself, so it looks the same whatever font draws it. Same function, command
  and `aria-label` as before; the old green/orange/red right half is gone.
- JavaScript: `falseok report` and `buildReport()` / `writeReport()` / `summary()`: the same HTML report as Python,
  byte for byte, for the same results.
- JavaScript: `falseok badge` and `badgeSvg()` / `badgeMarkdown()`: the same SVG and README line as Python.
- JavaScript: the one hint line after a run of 100 pages or more on a terminal, with the same text and conditions as
  Python (`FALSEOK_QUIET=1` hides it).
- Only the dataset check (`falseok data`) is still Python-only.
- JavaScript command: a memory file that is not a falseok memory file is reported with its path and the same words as
  in Python (`FILE: not a falseok memory file (JSONDecodeError)`); it used to print the JSON parser's message.

## 0.5.1 (2026-12-06)

Fixes only. Verdicts on real pages are unchanged: the 44,244 stored results are identical to 0.5.0, in Python and in
JavaScript. Calls that worked in 0.5.0 work the same way; the inputs now treated differently are the broken ones
listed here.

- JavaScript: stripping whitespace was quadratic on long runs of spaces. A page of 90 KB of spaces took 5.3 s in Node,
  now 0.04 s.
- A huge `<title>`: the title rules now look at the first 10,000 characters of a title; the `title` field stays whole.
  A 1 MB title: Python 0.58 s -> 0.05 s, Node 0.14 s -> 0.05 s.
- Very deeply nested JSON no longer raises. `check_page` on a JSON body, `check_api`, `load_rows`, `SiteMemory.load`
  and the command line treat it as unreadable JSON, with no traceback.
- `SiteMemory(per_host < 1)` is an argument error at construction (it was a KeyError in Python and an endless loop in
  JavaScript).
- Options of the wrong type give a clear `TypeError` instead of a raw one.
- Corrupt memory files: JavaScript is now as strict as Python.
- Retry-After and retry values that are not finite, are huge or are not ASCII are treated as unreadable.
- An address that cannot be parsed is treated as missing, with no exception.
- A host in square brackets that is not an IPv6 address (`http://[zz]/`) is unreadable on every Python version; early
  3.10 patch releases used to accept it, so the same call could give two answers.
- Only ASCII digits count as numbers; a status of `404.0` is 404.
- The command-line exit code is now the same in both languages on too-deeply nested JSON.
- How it was found: 35,800 hostile inputs, and the installed packages checked on Python 3.10 to 3.14 and Node 18, 20,
  22 and 24.
- Tests: 2,764 in Python, 339 in JavaScript.

## 0.5.0 (2026-12-05)

Page verdicts are the same as in 0.4.0, apart from four new rules: on 4,199 fresh labelled pages 7 verdicts changed,
all on pages both versions already flagged (an anti-bot page now `challenge` instead of `rate_limited` or
`empty_shell`). Wrong verdicts, pages flagged, confidence and speed are unchanged (1.62 ms a page for 0.4.0, 1.63 for
0.5.0). New are the tools around the single page.

- Site memory: `SiteMemory`, `check_pages_with_memory()`, `falseok page --memory FILE` with `--url` or `--urls FILE`
  (the address of each file). A deep address that shows the site's home page (`same-as-home`) or a page already seen
  at two other paths (`same-as-other-pages`) becomes `soft_404`. On sites it had seen pages of, 2,154 deep addresses
  each answered with the site's home page: still `ok` with `high` confidence in 242 without memory, 2 with it; 0 of
  2,452 real deep pages flagged; made-up addresses answered with status 200 caught 273 of 326 (254 without). The
  thresholds were chosen on one half of the sites, these numbers come from the other half. About 1 ms more a page.
  See `docs/memory.md`.
- JavaScript package `falseok` on npm (`js/`): zero dependencies, Node 18+, the page check, the site memory and the
  API check, with `falseok page` and `falseok api` on the command line. The same result, field by field, as the Python
  package on 44,244 stored results and on the 4,200 new pages with and without addresses (0 differences); memory
  files are read and written the same way by both. One documented exception, in an encoding no stored page declares.
  The dataset check, `report` and `badge` are Python only for now.
- API response check: `check_api()` and `falseok api FILE`, for answers from JSON endpoints (problem details, JSON:API
  and GraphQL `errors`, JSend `status`, `error` / `success` / `ok` / numeric `code` envelopes, an HTML page where JSON
  was expected, cut-off or empty answers). Same verdicts and result fields as `check_page`. It follows documented
  conventions and is unit-tested; it is not benchmarked, because no labelled set of real API answers exists. See
  `docs/api.md`.
- Report and badge: `falseok report results.json -o report.html` writes one self-contained HTML page that loads
  nothing from the network; `falseok badge` writes an SVG badge and prints its README line. In Python:
  `build_report`, `write_report`, `summary`, `badge_svg`, `badge_markdown`. Nothing is written into your data. After
  100 pages or more on a terminal, `falseok page` prints one hint line on stderr; `FALSEOK_QUIET=1` hides it. See
  `docs/sharing.md`.
- `compare_rendered(html, rendered_html, ...)`: plain facts about a fetched page next to the same page after a browser
  ran its scripts (both verdicts, both text lengths, one `outcome`). It never changes a verdict or a confidence:
  measured on 1,853 pages, a rendered second look did not make verdicts more accurate (see `docs/limits.md`). The
  library never opens a browser.
- New rules `checking-browser-text`, `captcha-title`, `hosting-default-page` and `unavailable-title`, each worded as
  on saved pages.
- The new modules are imported only when one of their functions is first used.
- Tests: 2,745 in Python, 280 in JavaScript.

## 0.4.0 (2026-12-05)

Verdicts are the same as in 0.3.0, except one case (a search that found nothing, below). What changed is how sure
falseok says it is.

- Confidence recalibrated on labelled pages: `high` now covers more pages and is wrong less often. On 4,198 fresh
  labelled pages, with `url` and `final_url`: sure on 79.7% of pages (0.3.0: 66.9%), wrong 5 times in 3,347 when
  sure, 1.5 in 1,000 (0.3.0: 14 in 2,810, 5.0 in 1,000). A page's own "not found" words and "access denied" are now
  `high`; a vendor's marker found only in the markup of a page with text is `medium` unless a second signal agrees;
  `redirect-home` is `low`; an `ok` page under 3,000 characters is `high` when its paragraphs show real content.
- Address-aware doubts (only with `url` / `final_url`): a sure `ok` drops to `medium` when the page does not look like
  the one asked for: the words of a deep address missing from the title and from the page's own text (outside links
  and buttons), a redirect or canonical link to another path with none of those words, a canonical link to the home
  page, or a sign-in form.
- A search address needs visible results: the term shown more than once, a count beside it, or a "nothing found"
  line. A search that only echoes its term (the results are drawn later by scripts) is `ok` with `medium`, not `high`.
- A search that found nothing is `ok`, not `soft_404`, when the address shows it was a search for a term the page
  names (without the address: a search box filled with a term the title names); `medium` at most. An error status, a redirect away or a block signature still wins.
- A nearly empty page (under 40 characters of text) that still carries a link or an image is `empty_shell` with `low`
  confidence, not `high`: a short real page looks the same.
- Speed: without the address the same as 0.3.0; with `url` and `final_url` given, a page takes about 2% longer
  (the address checks).
- An explicit character range in one regular expression.
- The test workflow runs with read-only permissions.

## 0.3.0 (2026-12-05)

- Many pages on every CPU core: `falseok.check_pages(items, jobs=None)` and `falseok page ... --jobs N` (0 = all cores); results and order are the same as one by one.
- Addresses as input (`url=` and `final_url=` in Python, `--url` and `--final-url` on the command line): a redirect
  to a sign-in, consent, error, home, captcha or challenge page, or a search that lost its words, is now a signal.
  Six new signal ids, all in the existing verdicts. Without the addresses every result is the same as before.
- What to do next: every page result now also has `action` (`keep`, `render_js`, `retry`, `backoff`, `drop`,
  `decompress`, `stop`), `confidence` (`high`, `medium`, `low`) and `retry_after` (seconds, from the `Retry-After`
  header). In `--json` and on the text line; verdicts and reasons are unchanged.
- Page facts: every page result now also has `content_kind` (`html`, `document`, `data`, `compressed`, `binary`,
  `empty`), `canonical_url`, `meta_refresh` (the address a `<meta http-equiv="refresh">` sends to) and `script_count`.
  In `--json`; verdicts and reasons are unchanged.
- Adjust the rules without replacing `signatures.json`: `load_signatures(extra_signatures=..., disable_ids=...)` adds
  your own rules (one with an existing id replaces it) or leaves rules out; `check_page(disable_ids=...,
  allow_categories=...)` ignores signal ids, built-in ones too, or whole categories you expect (such as `login_wall`)
  before the verdict is chosen. On the command line: `--extra-signatures FILE`, `--disable`, `--allow`. Without them
  every result is the same as before.
- New built-in check `frame-only`: a short page with scripts whose header, menus and footer arrived with next to
  nothing between them, and no `<main>` to say so, is `empty_shell`.
- New rules, each worded as on saved pages: the Anubis and CrowdSec bot checks (any language), edge error pages that
  print a request id, default web-server welcome pages, parked domains, age gates, a cookie-question wall, and more
  wording for outdated-browser, maintenance, region-block, robot-refusal and "page not found" pages.
- Fewer false alarms: a sign-in link in a real page's menu (`sign-in-to-continue` now only on short pages), and a
  script named like `tooltips.js` taken for an anti-bot one.
- Fewer false alarms: a search page whose `<main>` says it found nothing is no longer `main-empty`, and the Imperva
  script on a short real page is no longer a challenge (`imperva` now only on near-empty pages; the check page itself
  has its own rule, `imperva-challenge-resource`).
- More empty pages caught: skeleton-loader placeholders (a lone zero-width joiner) are no longer counted as text,
  "skip to content" links count as part of the frame in `frame-only`, and `not-rendered` also fires on a loading
  note of a bundled app (one or two scripts and a mount point) and on rows of dot placeholders.
- New wording: cookie notices in Portuguese, Spanish, French, German, Dutch and Italian (short pages only), a Persian
  "page not found" sentence (`not-found-text-fa`), and the JBoss welcome page.
- The fallback text inside `<iframe>`, `<noembed>` and `<noframes>` no longer counts as visible text (browsers do
  not show it); a frameset page is now `empty_shell`, its content lives in other addresses.
- "Loading..." in Portuguese and Arabic, and on slightly longer pages under many scripts, counts as a page that
  never rendered.
- New rule `under-maintenance`: a whole site down for maintenance that answers with status 200 (English and
  Japanese wording). More wording for region blocks (English, Greek), outdated-browser pages (German) and parked
  domains (Persian); a redirect to a Turkish member-login path (`/uyegirisi`) is `redirect-login`; a French search
  page that found nothing is no longer `main-empty`.
- New rules `link11-captcha`, `bunkerweb-challenge` and `php-fatal-error` (a crashed server printing its error with
  status 200). More wording, each from saved pages: the newer nginx welcome page and a hosting panel's default page,
  an "under construction" host page and a disabled site, a Persian security-check title, Czech and Spanish
  bot-refusal notices, Russian "something went wrong", German "Anmelden" sign-in titles, and "page not found" in
  Serbian, Croatian and Bulgarian. A redirect to `/page_error.*` or `/error_page` is `redirect-error`.
- Fewer false alarms: a captcha inside a login box beside the page's own content no longer makes the page `captcha`.
- `not-rendered` also fires on a short page that still shows two unfilled `{{template}}` placeholders.

## 0.2.0 (2026-12-04)

- Faster page checks: under 2 ms a page on the 5,071 benchmark pages, about 1.3 times faster than the most used
  JavaScript anti-bot detector on the same pages.
- Response headers as input (`headers=` in Python, `--headers FILE` on the command line): the anti-bot service's own
  block marker is read and the vendor named.
- "Page not found", "access denied" and similar wording in 44 languages, each phrase taken from a page that really
  came back.
- New rules: short real-looking pages with an empty `<main>`, error headings, long titles that are only the error,
  and fewer false alarms on very short real pages.
- A whole PDF or office document (recognised by its first bytes) is no longer flagged as `not_html`.
- Two more block signatures, both worded as on saved block pages.
- Site chrome stripping: an unclosed tag no longer stops the rest of the page, a menu inside a menu is cut whole,
  and a header or footer inside an `<article>` stays content.
- Headings that carry a long inline SVG are read correctly.
- `deflate` bodies are unpacked; short valid JSON or XML bodies (status below 400) are no longer `empty_shell`.
- A `<form>` that wraps a whole page is no longer taken for a login box.
- "Error 500/502/503/504" pages served with status `200` are caught.
- Script-rendered pages that show only "Loading..." are `empty_shell`.
- New benchmark: 5,071 fresh pages in 38 languages, fetched and labelled before the code freeze, unread and with no
  tool run on them until then, 12 tools on the same bytes. falseok: 2.5% wrong verdicts, the next best tool 8.2%.
  See `docs/benchmark.md`.
- Tests: 1,875.

## 0.1.0 (unreleased)

First release.

- `falseok page`: verdicts `ok`, `not_html`, `challenge`, `captcha`, `rate_limited`, `login_wall`, `consent_wall`,
  `soft_block`, `soft_404`, `empty_shell`, `http_error`; names the anti-bot vendor when the page shows it.
- `falseok data`: rows dropped, fields missing, emptied or constant, type changes, duplicates, block-page text in
  values. Reads JSON, JSON Lines, CSV/TSV (separator detected), UTF-8, UTF-16, cp1252 and gzip.
- Signatures from block pages real scrapers received, in `signatures.json`; documented in `docs/signatures.md`.
- Python API: `check_page`, `compare`, `check_rows`, `load_rows`, `decode_html`, `load_signatures`.
- Standard library only, Python 3.10+.
- The page reader uses regular expressions, not `html.parser`: same title and text on 798 real pages, about 6 times
  faster, identical on every Python version. Rules that look in the raw HTML first check for a word they need.
- New built-in check `main-empty`: a short page whose `<main>` holds next to no text and no link, while the menu and
  the footer are there, is `empty_shell` (skeleton pages of script-rendered sites). On 798 real pages it caught 7 such
  pages that passed before and changed no other verdict.
- `check_page(..., headers=...)` and `falseok page --headers FILE`: optional response headers. Six rules read the
  anti-bot service's own block marker (`"in": "header"` in `signatures.json`). On 134 responses with saved headers: 22
  carried a marker, all 22 were blocks, and one block that had no name got its vendor.
- Languages: "page not found" in about 35 languages and the search engine's "trouble accessing" page in 27, every
  phrase taken from a page that really came back. On 168 refused responses from sites in 42 languages, the page
  alone (no status) is flagged 154 times, up from 86.
- New rule places: `"in": "heading"` (the first `<h1>`/`<h2>`), used by `not-found-heading` and `error-404-heading`;
  `not-found-title-long` reads a title that is nothing but the error on pages of up to 20,000 characters.
- `decode_html(data, charset)`: the server's character set (from the `Content-Type` header you pass in `headers`)
  now decides before `<meta charset>`, names are read as browsers read them, and valid UTF-8 always wins. Pages in
  Russian, Japanese, Korean, Chinese, Thai, Greek... without a `<meta charset>` are no longer read as garbage.
- Title and text rules skip a page that lacks every word they need (as HTML rules already did): same results on
  1,055 saved pages, and the 16 new rules cost no time.
- `compare` about 5 times faster (6,000 rows in under half a second): columns are profiled in one pass and each
  distinct value is judged once. Same reports on 275 real day pairs.
