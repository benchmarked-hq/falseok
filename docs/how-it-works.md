# How falseok works

falseok answers two questions with plain rules, no network calls and no machine learning:

1. **Is this page real content, or a block page dressed as `200 OK`?** (`falseok page`, `falseok.check_page`)
2. **Did today's dataset silently break compared to the last good one?** (`falseok data`, `falseok.compare`)

It never downloads anything and never tries to get past a block. It only looks at what you already have.

## Pages, step by step

```
bytes ──> decode ──> binary? ──> read like a browser ──> rules ──> built-in checks ──> strongest category wins
```

1. **Decode.** Raw bytes are unpacked if they are gzip (a scraper that forgot to decompress), then decoded
   using the byte-order mark, the character set the server declared (the `Content-Type` header, when you pass
   `headers`), the page's `<meta charset>`, UTF-8, and finally cp1252. Declared names are read the way browsers read
   them (`iso-8859-1` is Windows-1252, `gb2312` is GBK...), and bytes that are valid UTF-8 are UTF-8 whatever was
   declared. Without the server's character set, a page in Russian, Japanese or Thai that has no `<meta charset>`
   comes out as garbage, and no rule can read it. Text you pass in is used as-is.
2. **Binary check.** If more than 5% of the first 4 KB are control characters or broken characters, the verdict is
   `not_html` unless block headers or an error status take precedence. JSON and declared XML still get wording checks but skip raw HTML markers. An image or a compressed body saved as `.html` stops here.
3. **Read the page like a browser.** A handful of regular expressions read the page the way Python's own HTML parser
   (`html.parser`) does, with the same result on 798 saved real pages, about 6 times faster, and the same on every
   Python version. Every pattern is linear: a tag that never closes runs to the end of the page, so a hostile page
   cannot make it slow. falseok keeps:
   - the **title**: the first `<title>` that is not inside an inline `<svg>` icon;
   - the **visible text**: everything except `<script>`, `<style>`, `<noscript>`, `<template>`, comments and inline
     `<svg>`. Block tags (`<p>`, `<div>`, `<li>`...) become spaces, inline tags (`<b>`, `<span>`) do not, so
     `Acc<b>ess</b> denied` reads as `Access denied`, as on screen. Curly quotes, `…` and non-breaking spaces
     become plain characters, so a rule written as `isn't` also matches `isn’t`;
   - a few counts: scripts, password fields, and app mount points such as `<div id="root">`;
   - when a rule needs them: the first `<h1>` and `<h2>` **headings**, and the text and links inside `<main>`.

   Broken HTML does not stop it: an unclosed `<svg>` ends at the next block tag, a missing `</head>` hides nothing.
4. **Rules.** Each rule in [`signatures.json`](signatures.md) looks in the title, the text (title plus visible text),
   the headings or the raw HTML. A rule only counts when the page has little visible text: its `max_text`, or 3,000 characters
   by default. This one idea removes most false alarms: anti-bot scripts, captcha widgets on signup forms and cookie
   banners all sit on real pages too, but real pages also carry thousands of characters of content.
5. **Headers, if you pass them.** A few anti-bot services mark a blocked response in its headers
   (`cf-mitigated: challenge`, `x-dd-b`, `x-amzn-waf-action`, `x-px-blocked`). These rules are in the same file, with
   `"in": "header"`. They count on a page of any length, because the service itself is saying what it sent. Headers
   that sit on real pages too (`server: cloudflare`, cookies, cache headers) are not signals. `headers` takes a
   dict, your HTTP client's headers object, a list of pairs or the raw text; without it nothing changes.
6. **Built-in checks.** HTTP 429 means `rate_limited`; a password field on a page with under 1,500 characters means
   `login_wall`; under 150 characters of visible text means `empty_shell`, and so does a short page whose `<main>`
   holds next to no text and no link while the menu and the footer are there (a skeleton waiting for its scripts).
7. **Verdict.** When several signals fire, the strongest category wins, in this order:
   `challenge`, `captcha`, `rate_limited`, `login_wall`, `consent_wall`, `soft_block`, `soft_404`, `empty_shell`.
   If nothing fired and you passed a status of 400 or more, the verdict is `http_error`. Otherwise `ok`.

The result tells you the verdict, the first signal of that category (`reason`), the anti-bot vendor when the
page names it (`vendor`), the title, the length of the visible text, and every signal that fired.

### Why `max_text` and not a smarter model

We tried the obvious version first: search the page for block words. On 451 pages our scrapers had saved, that
flagged real pages, because the words are everywhere: a large real-estate listing carries an anti-bot vendor's
settings in its scripts, search results pages carry the address of the search engine's own "sorry" page in their
JavaScript, and the Cloudflare script `/cdn-cgi/challenge-platform/scripts/jsd/main.js` runs on ordinary pages.
What block pages share is that they are **short**: the ones we measured carry 0 to about 2,000 characters of
visible text, while the real pages next to them carry thousands. The length limit is simple, fast, and easy to
reason about when it is wrong.

## Data, step by step

```
file ──> guess format ──> rows ──> profile (per field) ──> checks ──> issues
```

1. **Read.** The format is guessed from the content, with the extension as a hint:
   - JSON: a list of objects, or an object that holds one. falseok picks the list with the most objects, up to three
     levels deep (`{"data": {"items": [...]}}`), so an `errors` list next to the real `items` does not win;
   - JSON Lines: one object per line; lines that are not objects are skipped;
   - CSV, TSV, or a `.txt` export: the separator (`,` `;` tab `|`) is detected, duplicate column names get a suffix
     (`price`, `price_2`), extra cells in a ragged row get their own columns, very large cells are allowed;
   - encodings: UTF-8 (with or without BOM), UTF-16, and cp1252 (what Excel saves on Windows). Gzip is unpacked.
2. **Profile.** For each field: how many rows have it, how many are empty (`None`, NaN, `""`, `null`, `n/a`, `-`,
   empty list or object; a missing key counts as empty), the main kind of value, and up to 50 distinct values.
   Kinds are forgiving about how scrapers write things: `"$12.00"`, `"1 234"` and `"15%"` are numbers;
   `"yes"`, `"Y"`, `"on"`, `"0"` sit next to booleans without a type change; `"1e5"` and `"Infinity"` stay text,
   because in scraped data they are usually codes.
3. **Checks.** See [data checks](data-checks.md) for each issue and its threshold.

## Exit codes

| code | meaning |
|---|---|
| `0` | everything checked is fine |
| `1` | at least one page is not `ok`, or the dataset has at least one issue |
| `2` | bad input: a file that cannot be read, a status outside 100-599, a threshold outside 0-1, a broken signatures file |
| `3` | run brake tripped, unless an input error takes precedence |

With several files, `falseok page` reports every readable file and returns the worst code. When its output is cut
short (`falseok page *.html | head -1`) it stops quietly.
