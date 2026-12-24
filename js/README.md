# falseok for JavaScript

**Your scraper didn't fail. It succeeded at saving a captcha.**

`falseok` tells you when a scraped page that came back `200 OK` is really a block, a login wall or an empty shell.
This is the JavaScript package: everything the [Python package](https://pypi.org/project/falseok/) does (pages, API
answers, datasets, site memory, run brake, report and badge), with the same answers, checked field by field.

Zero dependencies, Node 18 or newer, works with whatever fetches your pages. It recognises blocks. It never tries to
get around them.

```bash
npm install falseok
```

## Use it

CommonJS:

```js
const { checkPage } = require("falseok");

async function get(url) {
  const res = await fetch(url);
  const html = Buffer.from(await res.arrayBuffer());
  const r = checkPage(html, { status: res.status, headers: Object.fromEntries(res.headers), url, finalUrl: res.url });
  if (r.verdict !== "ok") throw new Error(`${r.verdict}: ${r.reason} -> ${r.action}`);
  return html;
}
```

ESM:

```js
import { checkPage, checkPages } from "falseok";

const r = checkPage("<html><title>Just a moment...</title></html>");
console.log(r.verdict, r.confidence);  // challenge high
const all = checkPages([pageA, { html: pageB, status: 404 }], { url: "https://example.com/" });
```

Pass the raw bytes when you have them (the charset is read from the headers and the page), the status code, the
response headers, and `url` and `finalUrl`: a dead address answered with a normal page cannot be told from the page
alone.

The result has the same keys as in Python: `ok`, `verdict`, `reason`, `vendor`, `title`, `text_length`, `signals`, `action`
(`keep`, `render_js`, `backoff`, `retry`, `stop`, `drop`, `decompress`), `confidence` (`high`, `medium`, `low`),
`retry_after`, `content_kind`, `canonical_url`, `meta_refresh`, `script_count`. Types are included.

Options: `status`, `headers` (raw `Name: value` lines, an object, a `Map` or pairs; for a fetch `Headers`, pass `Object.fromEntries(headers)`), `url`, `finalUrl`,
`minText`, `signatures` (from `loadSignatures`), `disableIds`, `allowCategories` (e.g. `["login_wall"]` when you
scrape behind a login).

### Site memory

A dead deep address that answers `200` with the site's home page looks real on its own. `SiteMemory` remembers the
pages it called "ok" per site and turns such a page into `soft_404`. Its saved file is the Python package's format.

```js
const { SiteMemory } = require("falseok");

const mem = SiteMemory.load("memory.json");  // or new SiteMemory()
const r = mem.checkPage(html, { status: 200, url: "https://shop.example.com/p/123" });
if (r.verdict === "soft_404") console.log(r.reason);  // same-as-home (...)
mem.save("memory.json");
```

`checkPagesWithMemory(items, { memory })` checks a batch so that the order of the pages does not matter.

### JSON APIs

`checkApi` reads one answer from a JSON endpoint: error envelopes, an error status, an HTML page instead of JSON, a
cut-off or empty answer. Same verdicts and result keys as `checkPage`. It follows documented conventions and is
unit-tested; it is not benchmarked ([docs/api.md](https://github.com/benchmarked-hq/falseok/blob/main/docs/api.md)).

```js
const { checkApi } = require("falseok");

const res = await fetch("https://api.example.com/v1/items");
const body = Buffer.from(await res.arrayBuffer());
const r = checkApi(body, { status: res.status, headers: Object.fromEntries(res.headers) });
if (r.verdict !== "ok") console.log(r.verdict, r.reason, r.action);  // e.g. rate_limited ... backoff
```

### New in 1.0: is it your answer?

A real page can still be the wrong one. Say what you asked for and what your parser took:

```js
const { checkAnswer } = require("falseok");

checkAnswer(html, { url, rows: 0, asked: ["JFK", "LHR"] });             // "wrong_page": the page never names "JFK" or "LHR"
checkAnswer(html, { url, rows, asked: "engineer", place: "Milano" });   // "wrong_rows": 30 of 30 rows are in another country
checkAnswer(html, { url, rows: [], limit: 20, total: "ratingCount" });  // "missing_rows": the page announces 24,750, 0 taken
```

On two sets of sites it had never seen, `wrong_page` caught 89 of 111 and 82 of 108 that had ignored the search, and was wrong on 12 of
954 real results pages (over the 1% we had set as our limit) and 4 of 816. Over all wrong answers a plain `html.includes(word)` lets fewer
pass (3.0% and 3.9%, against 5.4% and 6.6%). Pass `url` and `finalUrl`: without them it does no better than that. Every
figure and the known misses: [is it your answer?](https://github.com/benchmarked-hq/falseok/blob/main/docs/answer.md).

### New in 0.8: fewer false captcha alarms, more error pages caught

A captcha widget counts only in the page's real markup (a tag, the widget's exact class name), not when a cookie
banner's settings, a script or a stylesheet merely name it, and a captcha inside a form the visitor fills in guards that
form, not the page. Cloudflare 5xx and 1xxx, F5 "The requested URL was rejected" and Fortinet "Web Page Blocked" pages
served with `200` are caught. Same results as the Python package.

### New in 0.7: the block that looks like "no results"

Some APIs answer a blocked client with `200` and valid JSON holding zero results, for every request. Give it context:

```js
const { checkApi, SiteMemory } = require("falseok");

// the previous page said there was more, this one is empty: empty_shell, low confidence, api-empty-after-more
checkApi(body, { expectMore: true });

// the endpoint had items, then 4 different requests in a row came back empty: empty_shell, api-empty-run
const memory = new SiteMemory();
memory.checkApi(body, { url, request: graphqlBody });

// the strongest check: a control query that always has results
checkApi(controlBody, { expect: { keys: ["items.0"] } });  // "missing_content" if it came back empty
```

### New in 0.6: tell it about the site

```js
const { checkFetch, checkPage, SiteMemory, RunStats } = require("falseok");

// pass the response: body, status, headers and the final address are read for you
const res = await fetch(url);
const result = await checkFetch(res, { url });

// say what a good page holds: an ok page without it becomes "missing_content"
checkPage(html, { expect: ["price", "in stock"] });

// teach it the site's "not found" page: make a probe next to the pages you fetch
const mem = new SiteMemory();
const probe = mem.probeUrl("https://shop.example/item/123");
const p = await fetch(probe);
mem.registerProbe(probe, { status: p.status, body: Buffer.from(await p.arrayBuffer()), finalUrl: p.url });
mem.checkPage(html, { url: "https://shop.example/item/456" });   // "soft_404" when it is that page

// stop a run that has gone bad
const stats = new RunStats(50, 20);
stats.add(result, url);
stats.tripped(0.3);   // [[host, rate, pages], ...] for sites over the limit
```

`checkResponse` also reads undici, axios and got responses. On the command line: `--expect`, `--fail-rate 0.3` (exit
code 3). The check itself is a third faster than in 0.5 (2.67 ms down to 1.76 ms per page on 5,071 pages), and a kept
result no longer keeps its page alive. Details: [adapters](https://github.com/benchmarked-hq/falseok/blob/main/docs/adapters.md) · [expect](https://github.com/benchmarked-hq/falseok/blob/main/docs/expect.md) ·
[probe](https://github.com/benchmarked-hq/falseok/blob/main/docs/probe.md) · [run brake](https://github.com/benchmarked-hq/falseok/blob/main/docs/run-brake.md).

## In front of your scraper

`npx falseok run --data products.json node scraper.js` runs your scraper as it is, judges every response it gets and
lists the rows that came from block pages: [falseok run](https://github.com/benchmarked-hq/falseok/blob/main/docs/run.md).

## Command line

```bash
npx falseok page product.html --status 200
curl -s -D headers.txt -o page.html https://example.com/ && npx falseok page page.html --headers headers.txt --json
```

`falseok page <file|-> [--status N] [--url U] [--final-url U] [--headers FILE] [--header "Name: value"]... [--json]`,
plus `--signatures`, `--extra-signatures`, `--disable`, `--allow`, `--urls FILE` (the address of each file) and
`--memory FILE` (the site memory, made if missing, saved after).

`falseok api <file|-> [--status N] [--headers FILE] [--url U] [--empty-is-error] [--json]` checks one or more answers.
Use `--expect-more` when the previous page promised more results. Both commands accept `--header`, `--final-url`,
`--expect`, `--expect-all`, `--expect-pattern` and `--expect-keys`. JavaScript checks files serially.
JSON output has `schema_version`, `falseok_version`, `results`, `errors` and `summary`.
For a response object use `checkApiResponse(res)` or `await checkFetchApi(res)`.

The output and exit codes are those of the Python command: 0 when every page is ok, 1 when one is not, 2 on an input error and 3 when the brake trips. Input errors win.

### Share the results

```bash
npx falseok page pages/*.html --json > results.json
npx falseok report results.json -o report.html   # one HTML file, loads nothing from the network
npx falseok badge results.json                    # writes falseok-badge.svg and prints the README line
```

`falseok report <results|-> [-o FILE] [--title TITLE]` and `falseok badge [results|-] [-o FILE]`. In code:
`buildReport(results, { title, generated })`, `writeReport(results, path, options)`, `summary(results)`,
`badgeSvg(checked, usable)` and `badgeMarkdown(checked, usable, { image, link })`. The report and the badge are the
same bytes as the Python package's for the same results. After a run of 100 pages or more, in text mode on a
terminal, `falseok page` prints one line on stderr about the report; `FALSEOK_QUIET=1` hides it. Details:
[docs/sharing.md](https://github.com/benchmarked-hq/falseok/blob/main/docs/sharing.md).

## Check a dataset

```bash
npx falseok data today.json --vs yesterday.json --min-rows 100 --require price:0.9
```

```js
const { compare, loadRows } = require("falseok");
const report = compare(rowsToday, loadRows("yesterday.json"), { minRows: 100, require: { price: 0.9 } });
console.log(report.ok, report.issues);   // issues: [{ kind, field, message }]
```

Rows that silently disappeared, fields that went empty or froze on one value, duplicates, block-page text saved as data.
Reads JSON, JSON Lines, CSV and TSV. Every issue and option: [docs/data-checks.md](https://github.com/benchmarked-hq/falseok/blob/main/docs/data-checks.md).

## How well it works

The same result as the Python package, field by field: 0 differences on 12,614 stored pages and on the 4,200 pages
of the 0.9 benchmark, with and without addresses, on Node 18 and newer. A site memory file written by one package is
read by the other. One known exception: an encoding that no stored page declares.

On the 0.9 benchmark set (4,200 fresh pages on 3,378 sites in 37 languages), against eleven other tools on the same
bytes and with `url` and `finalUrl` given to falseok, it gave a wrong verdict on 1.88% of the labelled pages (79 of
4,198); the next best tool on 7.58%, the best tool built for the same job on 14.96%. From the page alone: 2.22%. It
caught 509 of 512 anti-bot blocks. Where it loses: it flagged 17 of 2,919 real pages (0.6%), where three tools flagged
none. It was sure (`high`) on 80.8% of pages and wrong 8 times in 3,393 when sure (2.4 in 1,000). On this set 0.9.2
and 0.8.2 differ by one page. With the site memory, on sites it had seen, 2 of 2,154 dead deep addresses answered with the home page still got a sure `ok`
(242 without it). The API check is unit-tested, not benchmarked.

On a harder set made for 0.6 (600 whole sites with made-up addresses) falseok gave 3.7% wrong verdicts, the next best
tool 7.6%; with a probe it flagged 59 of 76 made-up addresses answered with a 2xx status, 31 without.

The full table and what is new in 0.6 are in the
[main README](https://github.com/benchmarked-hq/falseok#readme); the method is in
[docs/benchmark.md](https://github.com/benchmarked-hq/falseok/blob/main/docs/benchmark.md).

## License

MIT
