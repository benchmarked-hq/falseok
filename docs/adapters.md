# Checking a response object

`check_page` only knows what you pass it. Most callers pass just the body, and then a redirect to a sign-in, error or
home page goes unseen. `check_response` (Python) and `checkResponse` (JavaScript) take your HTTP client's response and
fill in the body, status, headers, the address you asked for (`url`) and the address you ended at (`final_url`).

The result is what `check_page` / `checkPage` returns for the same five values, with one addition: a JSON body that looks
`ok` is read once more with the [API rules](api.md), so `{"error": "quota"}` with status 200 is not `ok`. Nothing is imported from the
client: the response is read by its attributes. Anything you pass yourself wins (`body`, `url`, `status`, `headers`,
`final_url` / `finalUrl`, `min_text` / `minText`, ...); `None` / `undefined` / `null` means "read it from the
response". A piece the response does not carry is simply not passed. When no body can be found you get a `TypeError`
saying what to pass. In Python an address object is followed through its `.url` (httpx, yarl); `.url` objects that go
round in a loop (or more than 20 deep) are a `TypeError` too. In JavaScript an address object with no text form (a
null-prototype object) counts as missing.

## Python

```python
from falseok import check_response, SiteMemory

# requests
r = requests.get(url)
result = check_response(r)

# httpx
r = httpx.get(url, follow_redirects=True)
result = check_response(r)

# aiohttp: reading is async, so pass the body
async with session.get(url) as r:
    result = check_response(r, await r.read())

# urllib.request: keeps no redirect history, so give the first address to see redirects
with urllib.request.urlopen(url) as r:
    result = check_response(r, url=url)        # reads r: use result, not r.read(), afterwards

# urllib3
r = urllib3.request("GET", url)
result = check_response(r)

# scrapy, in a spider callback
def parse(self, response):
    result = check_response(response)

# with the site memory
memory = SiteMemory()
result = memory.check_response(r)
```

| Client | body | status | headers | url (first asked) | final_url |
|---|---|---|---|---|---|
| requests | `content` | `status_code` | `headers` | `history[0].url`, else `request.url` | `url` |
| httpx | `content` | `status_code` | `headers` | `history[0].url`, else `request.url` | `url` |
| aiohttp | passed by you | `status` | `headers` | `history[0].url`, else `request_info.url` | `url` |
| urllib.request | `read()` | `status` | `headers` | passed by you | `url` |
| urllib3 | `data` | `status` | `headers` | `retries.history[0].url` | `url` (often only a path: read against the first address) |
| scrapy | `body` | `status` | `headers` | `request.meta["redirect_urls"][0]`, else `request.url` | `url` |

## JavaScript

```js
const { checkResponse, checkFetch, SiteMemory } = require("falseok");

// fetch: checkFetch reads a copy, so you can still read the body
const res = await fetch(url);
const result = await checkFetch(res, { url });   // fetch keeps no first address: pass it
const html = await res.text();

// or, when you already read the body
const result2 = checkResponse(res, html, { url });

// undici.request: when undici follows redirects (maxRedirections, or the redirect interceptor), context.history
// holds the addresses; without redirects followed, pass { url } as for fetch
const r = await request(url);
const result3 = checkResponse(r, await r.body.text());

// axios
const a = await axios.get(url);
const result4 = checkResponse(a);

// got
const g = await got(url);
const result5 = checkResponse(g);

// with the site memory
const memory = new SiteMemory();
const result6 = memory.checkResponse(g);
```

| Client | body | status | headers | url (first asked) | finalUrl |
|---|---|---|---|---|---|
| fetch | passed by you (or `checkFetch`) | `status` | `headers` | passed by you | `url` |
| undici.request | passed by you | `statusCode` | `headers` | `context.history[0]` | last of `context.history` |
| axios | `data` (parsed JSON is turned back into text) | `status` | `headers` | `config.baseURL` + `config.url` | `request.res.responseUrl` (browser: `request.responseURL`) |
| got | `rawBody` | `statusCode` | `headers` | `requestUrl` | `url` |

Repeated headers given as arrays (scrapy, undici, got) are joined with ", ", as `check_page` does for raw headers.

Use `check_api_response(resp)`, `checkApiResponse(res)` or `await checkFetchApi(res)` for JSON endpoints.
They use the corresponding page adapter's response fields and accept API check options.
A Python adapter that falls back to `.read()` consumes that stream. Pass the saved body if you need it again.
