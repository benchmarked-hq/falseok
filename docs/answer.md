# Is it your answer? `check_answer`

A page can be real and still not be your answer. `check_page` asks "is this a block page?". `check_answer` asks three
more questions, after your parser has run:

1. **Is it your page?** You searched flights from JFK to LHR and got the site's start page, status 200.
2. **Is it what you asked for?** You searched jobs in `Milano` and got 30 jobs in Milano, Texas.
3. **Is it all of it?** The page says 24,750 reviews and your parser took 0.

```python
from falseok import check_answer

rows = parse(html)
r = check_answer(html, status=200, url=url, rows=rows, asked="python developer", place="Deutschland", limit=50)
if not r.ok:
    print(r.verdict, r.reason, r.action)
```

```text
wrong_rows 502 of 502 rows are in another country than "Deutschland", e.g. "Honolulu, HI" drop
```

```js
const { checkAnswer } = require("falseok");
const r = checkAnswer(html, { status: 200, url, rows, asked: ["JFK", "LHR"], limit: 20 });
// wrong_page: the page never names "JFK" or "LHR" -> retry
```

It runs `check_page` first (same options) and gives that verdict when the page is not `ok`. Everything you leave out is
not asked.

| Option | What it is |
|---|---|
| `rows` | what your parser took from the answer, **before your own filters**: the list of rows, or only how many |
| `asked` | what you asked for, one text or a list: a search, an id, a name. A real page names every one, or its rows do |
| `place` | where the rows must be, in any language: `Deutschland`, `Berlin, Germany`, `Austin, TX`. Needs the rows |
| `limit` | how many rows you wanted; needed to tell a short list |
| `total` | how many rows there are, when you know; or the name of the JSON key that says it: `"reviewCount"` |

| Verdict | Means | Action |
|---|---|---|
| `wrong_page` | the page never names what you asked for | `retry` |
| `wrong_rows` | the rows are somewhere else, or neither they nor the page name the search | `drop` (asking again gives the same: ask in other words) |
| `missing_rows` | the page announces more rows than you took | `drop` (with 0 rows, look at your parser first) |

## 1. Is it your page?

A results page repeats the search, and so does a page that found nothing: "No results for ...". Another page of the site
does not. Accents, HTML entities, JSON escapes and capitals make no difference, and the page's own address does not
count. Of a longer text, the start of one word of 4 letters or more is enough: `software engineers` is named by
"Engineering jobs".

A page your parser took 1 to 9 rows from (given as a list) is not asked, nor is a JSON answer with no rows: it repeats
no search.

## 2. Is it what you asked for?

Needs the rows as a list of dicts.

- **Place.** falseok reads the fields that say where a row is (`location`, `city`, `country`, `address` ...). When more
  than half of the rows it can read are in another country, that is `wrong_rows`. So is a big city that no row names. It
  knows 257 countries in 13 languages and their own, the US states, the two-letter regions of 107 countries (`Milano, MI`,
  `Shanghai, SH`), and 88 big cities whose name changes with the language, so `Köln` and `Cologne`, `Tokyo` and `東京`, or
  `Germany` and `Berlin, DE`, are the same place. A row with several places (a list, or `Berlin; Paris`) is in all of
  them. Two letters or a name that could be a place in your country are given the benefit of the doubt: Salvador is also a
  city in Brazil. For that it holds the names of 12,000 cities (GeoNames, CC BY 4.0).
- **Search.** With 10 rows or more, a text of `asked` that neither the page nor any row names. Fields that only repeat
  the input (`search`, `keyword`, `query`, `url` ...) do not count.

Fields about somebody else (`companyCountry`, `reviewerCountry`, `sellerAddress` ...) are not read, nor are a type, a
rating or a time zone inside a place (`{"type": "Point"}`).

The same check works on a saved file with the rows of one search:

```bash
falseok data jobs.json --place Deutschland --asked "python developer"
```

## 3. Is it all of it?

falseok looks for the total the answer itself announces: `totalCount`, `totalResults`, `numFound`, `resultCount` ...
You took fewer than that and fewer than your `limit`: `missing_rows`. Without `limit`, only 0 rows out of some are
reported.

- **In a JSON answer** the total must stand next to the list, above it or in a part about it (`pagination`, `meta`). Totals
  inside the rows, or beside another list, do not count, and when several lists could be yours each must have one. Nor does a plain `total` next to a `currency` or a `subtotal`: that
  is a sum of money. Lists of errors or filters are not taken for the rows. The smallest wins when there are several. A
  key you name may also stand in a part of its own (`"rating": {"reviewCount": 500}`).
- **In a page** it is read from the JSON inside it. A name that comes with different values is no total.
- **Reviews, ratings, offers:** such a count often belongs to one row of a list, so it is read only when you name it:
  `total="reviewCount"`. Name it too when your site has a name of its own for the total.
- **Page by page:** ask it of the whole list, or of its first page. The empty page after the last one is no fault: when
  `url` says it is a later page (`page=7`, `/page/7`, `offset=100`, `cursor=...`), the total is not read.
- **Capped lists:** many sites announce more than they serve: 128,377 reviews, of which you can page through 200. So a
  list that stops after 40 rows or more stays `ok` and only carries the signal `rows-short`.

## Measured

On answers our own scrapers got on 23 December 2026, and on the runs where these faults cost us:

| | caught | false alarms |
|---|---:|---:|
| start page in place of a flight search | 32 of 32 | 2 of 438 real pages, 14 sites (0.5%) |
| jobs from the wrong place | 9 of 9 searches | 0 of 21 searches |
| rows of about 25 other scrapers | | 0 of 81 runs |
| a page with 24,750 reviews, none taken (`total="ratingCount"`) | yes | 0 of 13 searches that truly found nothing |
| 2 reviews taken where 10 were asked (`total="reviewsCount"`) | 25 of 25 | 0 of 25 whole answers |

The total is found by itself on 9 of the 17 sites we tried. On the other 8 nothing is said, unless you name the key.

The rules were written on these answers. Both false alarms were a search for `nurse` in Norway: the site had translated it
by itself.

Then on answers they had never seen:

- **462 search pages of 462 sites**, asked for the word in their address with 0 rows taken. 69 came back `wrong_page`. We
  read them all: 38 were another page of the site, which had ignored the search; 28 held no results in their HTML, only
  the scripts that load them; 3 we could not tell (0.6%).
- **The home page of the same site in place of its search page:** 175 of 211 caught. The other 36 name the word too.
- **34 sets of rows from places in 19 countries**, asked for in several languages: no false alarm. The same rows given for
  a place in another country: 1,031 of 1,067 caught (96.6%). 33 of the other 36 asked for `Sydney NSW`, without a comma.
  It reads that too since.
- **Every city of the world above 15,000 people**, written the way sites write it (`Salvador, Bahia`, `Salvador, BR`, city
  and region in fields of their own ...), asked for its own country: 376,914 rows, 156 false alarms (0.04%), nearly all of
  them region codes that people do not write. This list was used to correct the rules, so expect a little more elsewhere.

## Limits

- **A site that translates your search** never names it as you wrote it. Pass `asked` in the site's language, or leave it
  out.
- **Results loaded by scripts** are not in the HTML, so the page names nothing and is `wrong_page`: true for your parser,
  but asking again will not help. Use the site's data endpoint, or render the page.
- **A small place** is judged only by its country. Rows without a country, state or big city cannot be judged. Two
  letters after a city can be a region of several countries (`MI` is Michigan and Milano): they count against you only
  when none of them is yours. In `place`, write the country out: `Stuttgart, Germany`, since `DE` is Delaware too.
- **A city alone** says little: `Paris` is also in Texas. Only 88 famous cities are read without a region or a country.
- **`NA`, `EG`, `KG`, `NW` and a few more after a city** are not read as countries: they are more often "not available", the
  floor of a house or the quarter of a city.
- **A place written in a way falseok does not know** ("Bay Area", "DACH", "Remote") is not judged.
- **Totals are read from JSON keys**, not from sentences such as "1,334 jobs". Pass `total` for those.
- **A filter the site ignores in its total** (only 1-star reviews, but the total counts all) makes a short list look
  incomplete: pass the right `total`, or leave out `limit`.
