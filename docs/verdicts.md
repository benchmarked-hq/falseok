# Verdicts

Every page gets exactly one verdict. The examples below are real cases our scrapers or our tests received; site
names and identifiers are removed.

| verdict | means | typical cause | what to do |
|---|---|---|---|
| `ok` | no block signal found | real content | save it |
| `invalid_payload` | API format mismatch | an ordinary HTML page or broken JSON | retry a truncated answer, decompress packed bytes, otherwise drop |
| `not_html` | binary or compressed data | an image saved as `.html`, a gzip body the scraper did not unpack | decompress, or check the URL |
| `challenge` | an anti-bot check page | Cloudflare "Just a moment...", DataDome, PerimeterX, Akamai, AWS WAF, Imperva | slow down, check your client; the page has no data |
| `captcha` | a captcha in place of content | "Robot Check", "Enter the characters you see below", an image grid | slow down; the page has no data |
| `rate_limited` | too many requests | HTTP 429, "Too Many Requests", "rate limit exceeded" | wait, then retry with less traffic |
| `login_wall` | content needs an account | "Sign in to continue", a password form on a short page | the data is not public from this URL |
| `consent_wall` | a consent page in place of content | "Before you continue", a consent form | the content sits behind the consent step |
| `soft_block` | a refusal or error page dressed as fine | "Access Denied ... Reference #", "Click the button below to continue shopping", "Not available in your region", "Sorry! Something went wrong!" | treat as a failed request |
| `soft_404` | the page says it does not exist | a "Page not found" title with status 200 | drop the URL, or check the ID |
| `empty_shell` | nothing usable came back | empty body, a saved "301 Moved", a JavaScript app with no rendered text, a site's menus and footer with nothing between them | render with a browser, or use the site's data endpoint |
| `http_error` | you passed a 4xx/5xx status and nothing else fired | a plain error | retry or drop |
| `missing_content` | only with `expect` (since 0.6): the page looks fine but lacks what you said a good page holds | a template with no data, another variant of the page | drop it; see [expect](expect.md) |
| `wrong_page` | only from `check_answer`: the page never names what you asked for, and is not an empty results page falseok can read as one | the site's start page in place of the results | ask again; wrong on about 1 real results page in 100, see [answer](answer.md#measured) |
| `wrong_rows` | only from `check_answer`: the rows are somewhere else, or about something else | a place name the site read as another place | ask in other words |
| `missing_rows` | only from `check_answer`: the page announces more rows than you took, in its JSON or under a key you name | a parser that no longer matches the page, a thin answer | look at your parser, then ask again |

## What to do next: `action`

Every result carries one `action`, decided from the verdict (and the status, the signals or the scripts where said):

| verdict | action |
|---|---|
| `ok` (including a whole PDF or office document) | `keep` |
| `empty_shell` with at least one `<script>` (also a search that lost its words) | `render_js`: the content needs a browser to appear |
| `empty_shell` on a page with no `<script>` at all (since 0.6) | `retry` (`backoff` with `Retry-After`) when the status is 202 (accepted, not ready), 408, 425, 429 or 5xx, else `drop`: a browser would show the same page |
| `rate_limited` | `backoff`: wait, then go slower |
| `challenge`, `captcha`, `soft_block`, `login_wall`, `consent_wall` | `stop` |
| `soft_block` whose only `soft_block` signals say the site is down for now (`server-error-code`, `under-maintenance`, `php-fatal-error`, `something-went-wrong`, `unavailable-title`; since 0.6) | `retry`, or `backoff` when the server sent `Retry-After` |
| `soft_404` | `drop` |
| `http_error` 404, 410 | `drop` |
| `http_error` 401, 403, 407, 451 | `stop` |
| `http_error` 408, 425, 429, 5xx | `retry`, or `backoff` when the server sent `Retry-After` |
| `http_error`, any other status | `drop` |
| `missing_content` (only with `expect`) | `drop` |
| `wrong_page` | `retry` |
| `ok` with the signal `asked-not-named` (only from `check_answer`: an empty results page that does not repeat the search) | `keep`; worth a look when you expected rows |
| `wrong_rows`, `missing_rows` | `drop` |
| `not_html` | `decompress` when the body arrived packed (gzip, zlib, zstd first bytes, or a `Content-Encoding` of gzip, br, zstd, deflate or compress), else `drop` |

`stop` means the site refuses this client or wants a person. falseok only reports that; it never suggests how to
get past a block. When the page was given as text, not bytes, only the `Content-Encoding` header can show it was packed.

`retry_after` is the server's `Retry-After` header in seconds (a date is turned into seconds from now, never below
0), on any verdict; `None` when the header is missing or unreadable.

## Page facts

Four more fields describe what came back. The address check can use the canonical link as evidence of a soft 404.

- `content_kind`: `html` (a page read as HTML), `document` (a whole PDF or office file), `data` (a short JSON, XML
  or plain-text answer let through as data), `compressed` (`not_html` that arrived packed: the `decompress` case),
  `binary` (any other `not_html`), `empty` (a blank body).
- `canonical_url`: the `href` of the first `<link rel="canonical">`, read against `final_url` (or `url`) when given,
  else as written; `None` when there is none.
- `meta_refresh`: where a `<meta http-equiv="refresh" content="N; url=...">` sends the browser, read the same way;
  `None` when there is no such tag or it names no address.
- `script_count`: the `<script>` elements on the page; 0 for a document or binary body.

`canonical_url` and `meta_refresh` are read from the page head only (everything before `<body>`), as search
engines do for the canonical link; tags inside HTML comments are not read.

## How sure: `confidence`

`high` means you can act on the verdict without a second look; `medium` and `low` mean a second look (a browser, a
retry, a person) is worth it before you drop or keep the page. Measured with 0.5.0 on 4,199 fresh labelled pages, with
`url` and `final_url` passed ([benchmark](benchmark.md#how-far-a-sure-verdict-goes)):

| | pages | wrong |
|---|---:|---:|
| `high`, any verdict | 3,385 of 4,199 (80.6%) | 5 (1.5 in 1,000) |
| `high`, says not ok | 1,103 | 1 |
| `high`, says `ok` | 2,282 | 4 |
| `high`, without the URL | 3,497 | 22 (6.3 in 1,000) |

On the 0.4 benchmark set, an earlier fresh sample, the same version was wrong 5 times in 3,347 when sure.

Without the address, a dead address answered with a normal page looks like a real page, so pass `url` and
`final_url` when you have them ([limits](limits.md)).

A verdict that is not `ok` takes its level from the strongest signal of the winning verdict:

- `high`: a vendor named, a response header, status 429, a redirect to a captcha or challenge address, an empty
  response body or one under 40 characters of text, a page's own "not found" words, "access denied"; also every
  `http_error` (except a 5xx over a whole page of text: `medium`), `not_html`, whole document and `missing_content`.
- `medium`: another wording rule without a vendor (title, text, heading or HTML), a vendor's marker found only in the
  markup of a page that shows text, a password form, a redirect to a sign-in, consent or error page.
- `low`: a guess from the page's shape: too little text, an empty `<main>`, a "Loading..." note, a search that lost
  its words, a redirect of a deep address to the home page; also an `empty_shell` under 40 characters of text that
  still carries a link or an image.
- Two different signals that agree make a `medium` verdict `high`.

An `ok` is `high` above 3,000 characters of text with a title (no block rule looks at pages that long), or from 1,000
characters when it carries three real paragraphs; otherwise `medium`. A sure `ok` drops to `medium` when, with the
address given, the page may not be the one asked for: the words of a deep address missing from the title and from the
page's own text, a redirect or canonical link to another path without those words, a canonical link to the home page, a sign-in form, or a
search whose results do not show; also on a heavy page of menus and scripts with no paragraph, and on a search that
found nothing.

## Real examples

What falseok says about pages our scrapers and our live test received (identifiers removed):

```
challenge [DataDome]: datadome (html: "captcha-delivery.com")                 # 778 bytes, 43 chars of text
challenge [Cloudflare]: cf-just-a-moment (title: "Just a moment...")
challenge [Akamai]: akamai-bm-verify (html: "bm-verify=")                     # a refresh to a bot check, no results
challenge: security-check-title (title: "Security Check")
challenge [PerimeterX]: px-blocked-header (header: "x-px-blocked: 1")        # named from the response headers
captcha: human-check-text (text: "bots use Example too")                   # image grid, served with status 202
soft_block: continue-shopping (text: "Click the button below to continue shopping")
soft_block: access-denied (text: "Access Denied ... Reference #18....")
soft_block: geo-block (text: "Not available in your region")
soft_block: trouble-accessing (text: "probleme la accesarea")                 # the same page in Romanian
soft_block: under-maintenance (text: "is currently under maintenance")      # the whole portal down, status 200
soft_404: not-found-title (title: "nicht gefunden")         
empty_shell: redirect-body (title: "301 Moved")
empty_shell: too-little-text (0 chars of text, 18 scripts: an app that never rendered)
empty_shell: main-empty (only 47 chars of text inside <main> (697 on the page, 56 scripts): the content never rendered)
empty_shell: frame-only (only 0 chars of text outside header, menus and footer (595 on the page, 22 scripts): the content never rendered)
challenge [Anubis]: anubis-challenge (html: "id="anubis_challenge"")       # the same check page in German, Polish, Dutch...
```

## Signals from the address

Pass the requested address as `url` (`--url`). Redirect checks also need the different address you reached
as `final_url` (`--final-url`, or `finalUrl` in JavaScript). The `lost-slug` check can use `url` alone.

| signal | verdict | fires when |
|---|---|---|
| `redirect-login` | `login_wall` | the request landed on a sign-in path or host it did not ask for |
| `redirect-consent` | `consent_wall` | the request landed on a consent or cookie page or host |
| `redirect-error` | `soft_404` | the request landed on an error page (`/404`, `/error.html`, `/page_error.asp`, `aspxerrorpath=` ...) |
| `redirect-home` | `soft_404` | a deep address ended on a home page (`/`, `/index.*`, a language root like `/en/`) |
| `lost-slug` | `soft_404` | the requested page name is missing and the response points elsewhere or has very little spelling in common with the name |
| `redirect-block` | `captcha` or `challenge` | the request landed on Google's `/sorry/` page, or on a Cloudflare challenge address |
| `search-lost` | `empty_shell` | a search ended on a results path without the words it searched for |

A lone `redirect-home` signal can give a medium-confidence `ok` when the name in the path matches the leading
title at the parent root or the first label of a new host. The signal remains in the result.

The `lost-slug` check compares the last part of a query-free path with the redirect target, canonical link,
page title, visible text and markup. It looks for shared letter sequences in a name such as `vintage-saxophone`.
It can also detect a fallback that stays at the requested address. A legitimate rename or a site that uses
a numeric ID and ignores the rest of the path can fool it. Review these low-confidence results before
dropping them. To turn off just this check, pass `disable_ids=["lost-slug"]` or `disableIds: ["lost-slug"]`.

## `vendor`

When the HTML names the anti-bot vendor (a script address, a cookie name, a page title), `vendor` says which one:
Cloudflare, DataDome, PerimeterX, Akamai, AWS WAF, Imperva, Kasada. It is `None` when the page does not say, even
if the page is clearly a block.

## The strongest category wins

A Cloudflare page can carry a captcha widget and also be short enough to look empty. falseok reports the most
specific explanation, in this order: `challenge`, `captcha`, `rate_limited`, `login_wall`, `consent_wall`,
`soft_block`, `soft_404`, `empty_shell`. All signals are still listed in `signals` (and in `--json`).

Signals you turned off (`disable_ids`, `--disable`) or whose category you accept (`allow_categories`, `--allow`) are
dropped before this choice and are not listed; the verdict comes from the ones left. See
[signatures.md](signatures.md#adjust-the-rules).
