# API check

Is this `200 OK` JSON answer the data, or an error, a block page or nothing at all? `check_api()` judges one response
from a JSON endpoint and returns the same result as `check_page()`, with the same verdict names, `action`,
`confidence` and `retry_after`.

```bash
falseok api answer.json --status 200
curl -s -D headers.txt -o answer.json https://api.example.com/v1/items && falseok api answer.json --headers headers.txt --json
```

```python
r = falseok.check_api(resp.content, status=resp.status_code, headers=resp.headers)
if not r.ok:
    print(r.verdict, r.reason, r.action)   # rate_limited api-error-field (...) backoff
```

`body` may be bytes, text, or JSON you already parsed (a dict or a list). Exit codes as for `falseok page`.

## How far to trust it

It follows documented conventions and is unit-tested. It is **not benchmarked**: unlike the page check, it has not
been measured on a labelled set of real API answers, because no such set exists. There are no accuracy figures for it
in this repository, and we do not quote any.

## What it reads

Only near the top: the top-level object, and one level down in an envelope key (`response`, `result`, `meta`,
`status`, `header`, `body`). It never walks the data rows, so a large answer costs one JSON parse and a few lookups.

Explicit block headers and HTTP 429 take precedence, including on binary, empty or parsed bodies.
HTML pages go through the page rules. For other JSON answers the order is

1. **An error envelope**, by the documented conventions:
   - problem details (RFC 9457 / 7807): a `status` of 400 or more with `title`, `type` or `detail`, or the
     `application/problem+json` content type (`api-problem-details`, `high`);
   - JSON:API and GraphQL `errors` (`api-errors`; `low` when real data sits beside the errors, else `medium`);
   - an `error` field that is a number, `true`, a text or an object (`api-error-field`);
   - `success: false` or `ok: false` (`api-success-false`, `api-ok-false`); `high` when an error field sits beside it;
   - JSend `status: "error"` or `"fail"` (`api-status-error`);
   - a numeric `code` of 400 to 599 in a small envelope with no data beside it (`api-error-code`).
2. **An error status** you passed, read together with the body's own words.
3. **An empty answer**: `null`, `{}`, `[]`, `{"data": []}`, `{"results": [], "total": 0}` and the like. By default it
   is `ok` with the signal `api-empty-result` and `low` confidence (an empty search is a real answer);
   `--empty-is-error` (`empty_is_error=True`) makes it `empty_shell` with `action: retry`.

The error's code and words then pick the closest page verdict: captcha or challenge wording, `429` or rate-limit
wording (`rate_limited`, `backoff`), `401`/`407` (`login_wall`), `403` (`login_wall` or `soft_block` by its words),
`404`/`410` (`soft_404`), otherwise `http_error`. A `retry_after` field in the body, or the `Retry-After` header, fills
`retry_after`.

Not JSON at all:

- an HTML page where JSON was expected is judged by the page check, with the signal `api-html-not-json`; a page with no
  block sign gives `invalid_payload` with `low` confidence and `drop`;
- XML or other markup is `invalid_payload`; binary or packed bytes are `invalid_payload` with `drop` or `decompress`;
- JSON cut off before its end is `invalid_payload` with `api-truncated` and `action: retry`; other broken JSON is
  `api-not-json`;
- an empty body is `empty_shell` (`api-empty-body`), except status `204`.

Input it accepts on purpose: a UTF-8 or UTF-16 byte order mark, gzip or zlib bytes, the anti-hijacking prefixes
`)]}'`, `while(1);` and `for(;;);` (dropped), a JSONP wrapper `callback({...});` (unwrapped), and `NaN` / `Infinity`,
which common servers write (read as numbers).

## In JavaScript

`checkApi(body, { status, headers, url, finalUrl, emptyIsError })` in the npm package gives the same result. One
known difference: for an object you already parsed in JavaScript, a number such as `0.0` can show as `0` in the
detail text; with text or bytes as input the result is the same.

`--expect-more` flags a hollow response following a promise of more results.
Unsigned decimal count strings such as `"125"` count like numbers.
Site memory needs an observed nonempty list before it reports a run of empty answers.
An object request is identified by its JSON with keys sorted recursively.
The CLI accepts several files, `--header 'Name: value'`, `--final-url`, `--expect-all` and `--expect-pattern`.
