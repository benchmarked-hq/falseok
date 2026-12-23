# falseok run: put it in front of your scraper

```bash
falseok run python scraper.py
falseok run --data products.json scrapy crawl shop
npx falseok run --data products.json node scraper.js
```

The scraper runs as it always does: same output, same files, same exit code, nothing to change in its code. falseok
reads every response it gets and prints a report on stderr when it ends:

```text
60 rows saved, no errors

falseok run: 64 responses from 1 site, 9 not the page although the status said OK
  shop.example: 64 responses, 9 false OK (7 soft_block, 2 challenge [Akamai]), the first at response 3, 3.8 s into the run
  9 addresses never gave the page:
    https://shop.example/s?k=phone%20stand  challenge [Akamai]
    https://shop.example/s?k=yoga%20mat  challenge [Akamai]
    https://shop.example/dp/B0G3Y6559R  soft_block
    https://shop.example/dp/B0D41XL87F  soft_block
    https://shop.example/dp/B0BKT611XR  soft_block
    ... and 4 more (-o FILE has them all)
products.json: 7 of 60 rows came from a page that was not real
    row 2: https://shop.example/dp/B0G3Y6559R  soft_block; empty here: price, rating, brand
    row 24: https://shop.example/dp/B0D41XL87F  soft_block; empty here: price, rating, brand
    ...
```

This is the real report of a 25-line scraper on a large shop; only the shop's name is changed. The first line is all the
scraper had to say. Two of its four searches were blocked, so their products are missing without a trace, and 7 of the
rows it saved are block pages. An eighth broken row came from a page that had the shop's menu and no product: falseok
took that one for real.

## Reading the report

- **False OK**: the status said success (below 400) and the body was not the page.
- **With an error status**: the scraper could see these itself. They are counted, not listed.
- **Never gave the page**: addresses whose last answer was a false OK. One that was blocked and came back good on a
  later try is not here.
- **Rows**: with `--data FILE`, the rows that hold the address of such a page, or its title as a value, and the fields
  that are empty there and filled in at least 80% of the other rows. A row that holds neither cannot be tied to a page.
  FILE is `.json`, `.jsonl`, `.csv`, or a folder with one JSON file per row.

## Options

| Option | What it does |
|---|---|
| `--data FILE` | the rows the scraper writes: list the ones that came from pages that were not real |
| `-o FILE` | every result as JSON; `falseok report FILE` turns it into a page to share |
| `--keep DIR` | save the pages that were not real as they came, at most 5 per site and verdict, 1 MB each; `kept.jsonl` in DIR gives the address, the verdict and the reason of each. Request and response headers are not saved |
| `--fail-rate 0.3` | exit with code 3 when more than this share of a site's last 50 addresses never gave the page |
| `--fail-rate-min 20` | addresses a site needs before `--fail-rate` judges it |
| `--allow login_wall` | accept a category |
| `--disable ID` | ignore a signal |

Options go before the command. The exit code is the command's own; when that is 0, it is 3 if `--fail-rate` tripped and
2 if the `--data` file is missing or older than the run.

## What it follows

| | |
|---|---|
| Python | requests, httpx, aiohttp, curl_cffi, urllib, urllib3, impit, Scrapy, Playwright |
| Node | fetch, undici, axios, got, got-scraping, node-fetch, superagent, impit, Playwright, anything on `http`, `https` or `http2` |

Both commands follow both languages, and the processes the scraper starts. Not followed: Selenium, Puppeteer, other
languages, a scraper in a container (run falseok inside it), and `python -I`, `-E` or `-S`.

- **Redirects, images, scripts and downloads** are not judged. A body over 20 MB, or one the scraper did not read to the
  end, is counted as not checked.
- **In a browser**, falseok judges the last main document of each page when the scraper leaves it, so a challenge the
  browser passed is not an alarm. It is the document as the site sent it: a block that a script draws later is not seen.

## How it works

`falseok run` starts the command with two environment variables (`PYTHONPATH` and `NODE_OPTIONS`) that load a small hook.
The hook copies each response to a private temporary folder; falseok, a separate process, judges it and deletes it. No
address, body or count leaves your machine. When the hook cannot do its job it stays silent and the scraper goes on.

On our test machine, 200 pages took up to half a second longer than without it.
