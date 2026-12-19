# Site memory

Many sites answer an address that no longer exists with their home page, status 200, no redirect. One response alone
cannot show this: the page is real, only not the one asked for. After seeing other pages of the same site, it can. The
site memory remembers the pages falseok called `ok`, per site, and turns a deep address that shows one of them into
`soft_404`:

- `same-as-home`: the page is the site's home page;
- `same-as-other-pages`: the very page was already seen under two other paths (a catch-all page).

```bash
falseok page pages/*.html --urls urls.tsv --memory site-memory.json
falseok page page.html --url https://shop.example.com/p/123 --memory site-memory.json
```

`--urls` gives the address of each file: lines `file<TAB>address[<TAB>final address]`, or a JSON object
`{"a.html": "https://..."}` (or `[address, final address]`). The memory file is made if it is missing and saved after
the run. `--memory` needs `--url` or `--urls`, and checks in one process.

```python
mem = falseok.SiteMemory.load("site-memory.json")   # or falseok.SiteMemory()
r = mem.check_page(html, url=asked_url, final_url=resp.url)
mem.save("site-memory.json")

results = falseok.check_pages_with_memory(items)   # a batch: the order of the pages does not matter
```

`check_pages_with_memory` runs two passes: the first runs the page check and remembers every `ok` page, the second
judges each deep page against all the others. `SiteMemory.check_page` takes the same arguments as `check_page` and
remembers the pages it leaves `ok` as it goes.

## Measured

A paired check that needs no labels: deep addresses each answered with its own site's home page (the way a site answers
an address that no longer exists), real deep pages, and made-up addresses that came back with status 200, on sites
the memory had already seen pages of.

| | without memory | with memory |
|---|---:|---:|
| deep address answered with the home page, still `ok` with `high` confidence | 242 of 2,154 | 2 of 2,154 |
| deep address answered with the home page, still `ok` at any confidence | 2,154 of 2,154 | 12 of 2,154 |
| real deep pages flagged | | 0 of 2,452 |
| made-up addresses answered with status 200, caught | 254 of 326 | 273 of 326 |

The thresholds were chosen on one half of the sites (about 1,200 real sites in all); the figures above come from the
other half, opened once. It costs about 1 ms more per page.

## What it can and cannot know

- It only helps on sites it has already seen: a home page, or the same page at other paths. A new site gets the page
  check alone.
- Two pages are "the same" only with the same title, a near fingerprint of their text (a 64-bit simhash) and a similar
  text length. Pages with little text (under 500 characters) are never matched: a short app shell looks the same on
  every route.
- A single-page app that serves its home HTML for every route is flagged on purpose: whoever reads the raw HTML did
  not get the page asked for.
- `high` confidence only for a near-exact copy of the home page with its title, or for a match with a registered
  probe ([the probe](probe.md), since 0.6); `medium` otherwise.
- Per site it keeps at most 200 records (`per_host`), so a check costs at most that many comparisons; past that the
  oldest are forgotten, and in a very large batch a page is compared only with the last 200 pages of its site.
- It lives in one process. `save()` and `load()` share it between runs.

## The file

Plain JSON: `{"version": 1, "per_host": 200, "hosts": {host: [records]}}`. Each record is a folded path, whether it is
the home page, the text length and two fingerprints; no page text is stored. A memory with probes (since 0.6) adds a
`"probes"` key (per host: the probe paths, at most 3 fingerprints and 3 redirect targets); a memory without probes is
saved exactly as before, and files without the key load as before. The JavaScript package reads and writes
the same file, so a memory made in one language works in the other.

Since 0.9, a file must contain version 1, a positive integer `per_host` and a `hosts` object of record arrays.
The CLI exits 2 on invalid memory. Saving writes a temporary file in the same directory and replaces the destination
only after the write succeeds.
