# Say what a good page contains: `expect`

The surest sign a page is good is your own: "a product page has a price". A page can pass every block rule and still
lack it (a template with no data, a region page, an A/B variant). One option says it, and such a page stops being `ok`.

```python
from falseok import check_page, check_api

r = check_page(html, expect="Add to cart")
r = check_page(html, expect=["price", "in stock"])           # any of them
r = check_page(html, expect=re.compile(r"\d+[.,]\d\d\s*(lei|€)"))
r = check_page(html, expect={"all": ["price", "sku"], "pattern": r"\d"})
r = check_api(body, expect={"keys": ["data.items", "data.items.0.id"]})
r.expected   # True / False (None when expect was not given)
```

```js
const { checkPage, checkApi } = require("falseok");

checkPage(html, { expect: "Add to cart" });
checkPage(html, { expect: ["price", "in stock"] });
checkPage(html, { expect: /\d+[.,]\d\d\s*(lei|€)/ });
checkApi(body, { expect: { keys: ["data.items", "data.items.0.id"] } }).expected;
```

```
falseok page shop/*.html --expect price --expect "in stock"      # any of them
falseok page shop/*.html --expect-all price --expect-all sku --expect-pattern '\d'   # all of them
falseok api answer.json --expect-keys data.items,data.items.0.id
```

## What `expect` can be

| `expect` value | meaning |
|---|---|
| `"Add to cart"` | this text must be in the page |
| `["price", "in stock"]` (list, tuple or set; JS: array or Set) | at least one of them |
| a compiled pattern (`re.Pattern`; JS: `RegExp`) | it must match somewhere |
| `{"all": [...], "any": [...], "pattern": p, "keys": [...]}` | every part given must hold |

- Texts are searched in the decoded page source, markup included (so `class="price"` or a JSON-LD key works),
  case-insensitively, with any run of whitespace counting as one space. Entities are not decoded: `&nbsp;` is matched
  as written.
- In the dict, `all` and `any` take one text or a list; `pattern` takes a compiled pattern or a pattern string; `keys`
  takes one dotted path or a list.
- A pattern string is read as a Python regular expression, in both languages. JavaScript translates it to a `RegExp`
  (`\d`, `\w`, `\s`, `\b` keep their Python meaning), inline flags included: `(?i)`, `(?s)`, `(?m)`, `(?x)`, `(?a)`
  at the start, scoped `(?i:...)` / `(?-i:...)`, comments `(?#...)` (also on the command line:
  `--expect-pattern '(?i)price'`). Four Python constructs cannot be matched the same way on Node 18, so JavaScript
  refuses them with a `RangeError` that names the construct: atomic groups `(?>...)`, possessive quantifiers (`a++`,
  `a*+`, `a?+`, `a{2}+`), conditional groups `(?(1)...)` and named characters `\N{...}`. Python keeps accepting them
  (atomic groups and possessive quantifiers need Python 3.11+). A few strings Python refuses are accepted in
  JavaScript (a lone `[`). Python 3.10 still accepts global flags in the middle (`a(?i)b`, with a warning); Python 3.11+
  and JavaScript refuse them.
- A pattern runs as given, on the whole page: one with catastrophic backtracking (`(a+)+$`) is as slow here as in
  your own code.
- `keys`: dotted paths (`"data.items"`, a list index too: `"items.0.id"`) that must exist and not be `null` in a JSON
  body. On a body that is not JSON, `keys` fails.
- A compiled pattern is used as you compiled it (its flags included); in JavaScript a `g` or `y` flag is ignored, the
  search always starts at the beginning.

## What it changes

- `expected`: `True` or `False`; the key is in `to_dict()` (and in the JavaScript result) only when `expect` was given,
  so results without it keep the exact keys of earlier versions.
- Content missing on a page that would be `ok`: the verdict becomes `missing_content`, confidence `high`, action
  `drop`, reason `expected content missing: none of "price", "in stock"` (what was missing, capped at 200
  characters), and a signal `expect-missing` (category `missing_content`).
- Any other verdict (`captcha`, `login_wall`, `http_error`, `not_html` ...) stays: the more specific answer wins.
  `expected` is still filled, and the signal is still added when the content is missing.
- Content found never turns a not-ok verdict into `ok`.
- A value that cannot be an expectation (`5`, an empty text, an empty list, an unknown dict key, a bad pattern) raises
  `TypeError` or `ValueError` (JS: `TypeError` or `Error`) before the page is read.
- Also accepted, with the same meaning: `check_pages` / `checkPages`, `SiteMemory.check_page` / `checkPage` (a
  `missing_content` page is never remembered as a good page of the site), `check_response` / `checkResponse`.
- Without `expect` nothing changes, and nothing extra runs.

## Cost

On the first 500 pages of a set of real pages (median check 1.6 ms), `expect="price"` added a median of 0.12 ms per
page in Python (about 12%). An ASCII text is searched in the page's bytes; a text with other letters lowers the whole
page first, which costs more on long pages (about 1 ms on a 200 KB page).
