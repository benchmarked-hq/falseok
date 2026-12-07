# Learn a site's "not found" page: the probe

Many sites answer `200 OK` with a "not found" page. One way to learn that page is to ask for an address that cannot
exist. You do the request; falseok makes the address and remembers the answer (it never touches the network).

What the probe can and cannot do:

- It matches a later page only when that page is the **same** as the answer the probe got (the same fingerprint: same
  title, nearly the same text), or ended on the same redirect target. A "not found" page that differs from the probe's
  answer (another layout, the missing address written into it, another language) is not caught by the probe.
- A site can answer differently in different places: often an honest `404` for a made-up address next to the home page,
  and a fake `200` deeper in the catalogue. So make the probe address **next to the pages you fetch**: pass
  `probe_url` one of those deep addresses (`probe_url("https://shop.example/item/123")`), not the home page. Probing
  another part of the site tells you about that part only.
- One probe answer says nothing about pages that are not the same as it. Without a match the page gets the core's
  verdict, as without a probe.

```python
from falseok import SiteMemory
import requests

mem = SiteMemory()
probe = mem.probe_url("https://shop.example/item/123")      # https://shop.example/item/<random>
resp = requests.get(probe)
mem.register_probe(probe, status=resp.status_code, body=resp.content,
                   headers=dict(resp.headers), final_url=resp.url)   # {"host": "shop.example", "kind": "soft"}

r = mem.check_page(html, url="https://shop.example/item/456")
r.verdict, r.confidence   # "soft_404", "high" when the page is that "not found" page
```

```js
const { SiteMemory } = require("falseok");

const mem = new SiteMemory();
const probe = mem.probeUrl("https://shop.example/item/123");
const res = await fetch(probe);
mem.registerProbe(probe, { status: res.status, body: Buffer.from(await res.arrayBuffer()),
  headers: Object.fromEntries(res.headers), finalUrl: res.url });
mem.checkPage(html, { url: "https://shop.example/item/456" });
```

## What the probe address looks like

Same scheme, host and directory; the last path segment replaced by a random one of similar shape (letters for letters,
digits for digits, `-` and `_` kept, any other character a lower-case letter, at most 64 characters plus the same
extension; 16 random letters and digits when the name has fewer than 12 letters and digits), no query, no fragment.
`seed=` (`{ seed }` in JavaScript) gives the same address every time, the same in both languages. An address without a
scheme and a host raises `ValueError` (JavaScript: an `Error` named `ValueError`).

## What `register_probe` keeps (per host)

| kind | when | kept |
|---|---|---|
| `honest` | status 404 or 410 | that the site is honest (no verdict changes) |
| `redirect` | ended on another address | that target |
| `soft` | 2xx (or no status) with a page of at least 500 characters of text and 60 different word triples | its fingerprint, the same one the memory keeps for pages |
| `same-as-page` | like `soft`, but the answer is the page the probe address was made next to (already checked through this memory) | nothing: this site cannot be probed there |
| `unknown` | anything else (5xx, a redirect status with no final address, too little text to tell) | nothing |

The status is read as `check_page` reads it: `"404"` and `404.0` count as 404; a value outside 100-599 or not a number
counts as no status. Addresses (the probe's and `final_url`) may be bytes: they are read as UTF-8 text, in both
`probe_url` and `register_probe`.

At most 3 fingerprints, 3 targets and 3 probe addresses per host, the oldest dropped.
The probe address itself is never remembered as a page. Probes are saved and loaded with the memory; a file without
probes (0.5) loads as before.

## What it changes

A page of that host that the core calls `ok` becomes `soft_404` (confidence `high`, signal `probe-not-found`) at a deep
address when it is the stored "not found" page (same title, at most 2 of 64 fingerprint bits apart, text length within
5%, and the same text floor as above: the memory's "same page" test), or when another address ended on the stored
redirect target. Nothing else about the page is judged by the probe.

Home addresses are never called "not found" by the probe: a site that sends every address, its home page too, to one
place has moved or sits behind a gate. The page asked for at a stored redirect target itself (its `url`, or
`final_url` when no `url` is given) is never flagged either: only pages asked for at another address that ended there.
The memory remembers which page each `probe_url` address was made next to (its anchor; up to 8 per host until
registered, or pass `anchor=` / `{ anchor }` to `register_probe`): when that page has the probe's fingerprint, at
registration or whenever it is checked later, the fingerprint is dropped for good and the page is not flagged. A site
that answers made-up addresses with a real page (`same-as-page`) cannot be probed: the probe changes nothing there. A page the core already flags keeps the core's verdict. Without a registered
probe nothing changes.

A check on stored pages of 200 real sites whose made-up address answered 2xx (each answer registered as its site's
probe; a working set, not a fresh test): the same answer at another made-up address was flagged 198 times (39 by the
probe, 159 already by the core). This only shows that the probe finds its own answer again; it is not a measure of how
many real dead pages a site has. The 200 home pages and 29 real deep pages of those sites were flagged by the probe
0 times.
