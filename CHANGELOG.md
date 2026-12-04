# Changelog

## Unreleased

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
