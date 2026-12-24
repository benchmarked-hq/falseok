# Is it your answer? `check_answer`

A page can be real and still not be your answer. `check_page` asks "is this a block page?". `check_answer` asks three
more questions, after your parser has run:

1. **Is it your page?** You searched flights from JFK to LHR and got the site's start page, status 200.
2. **Is it what you asked for?** You searched jobs in `Milano` and got 30 jobs in Milano, Texas.
3. **Is it all of it?** The page says 24,750 reviews and your parser took 0.

```python
from falseok import check_answer

rows = parse(html)
r = check_answer(html, status=200, url=url, final_url=final_url, rows=rows, asked="engineer", place="Milano", limit=30)
if not r.ok:
    print(r.verdict, r.reason, r.action)
```

```text
wrong_rows 30 of 30 rows are in another country than "Milano", e.g. "Rockdale, TX" drop
```

```js
const { checkAnswer } = require("falseok");
const r = checkAnswer(html, { status: 200, url, finalUrl, rows, asked: ["JFK", "LHR"], limit: 20 });
// wrong_page: the page never names "JFK" or "LHR" -> retry
```

It runs `check_page` first (same options) and gives that verdict when the page is not `ok`. Everything you leave out is
not asked. **Pass `url` and `final_url`:** without them the first question is no better than looking for the word
in the page ([measured](#measured)).

| Option | What it is |
|---|---|
| `rows` | what your parser took from the answer, **before your own filters**: the list of rows, or only how many |
| `asked` | what you asked for, one text or a list: a search, an id, a name. A real page names every one, or its rows do |
| `place` | where the rows must be, in any language: `Deutschland`, `Berlin, Germany`, `Austin, TX`. Needs the rows |
| `limit` | how many rows you wanted; needed to tell a short list |
| `total` | how many rows there are, when you know; or the name of the JSON key that says it: `"reviewCount"` |

| Verdict | Means | Action |
|---|---|---|
| `wrong_page` | the page never names what you asked for, and is not an empty results page falseok can read as one | `retry` |
| `wrong_rows` | the rows are somewhere else, or neither they nor the page name the search | `drop` (asking again gives the same: ask in other words) |
| `missing_rows` | the page announces more rows than you took | `drop` (with 0 rows, look at your parser first) |

## 1. Is it your page?

A results page repeats the search, and so does a page that found nothing: "No results for ...". Another page of the site
does not. Accents, HTML entities, JSON escapes and capitals make no difference, and the page's own address does not
count. Of a longer text, the start of one word of 4 letters or more is enough: `software engineers` is named by
"Engineering jobs".

Some empty results pages say "nothing found" and never repeat the word. So with 0 rows taken, a page that
says it found nothing stays `ok` and only carries the signal `asked-not-named`, when all of this is true:

- **It answers at the address of the search:** the text of `asked` is in `url` (and in `final_url`, if you give it), and
  that is not the address of the start page. Without `url` there is no note, only the verdict.
- **Nothing shows another page:** its canonical address has the same path, its search box does not hold another word, and
  it does not say "nothing found" for another word in quotation marks.
- **It says it found nothing:** in its markup (`class="search-no-results"`, the same in every language), with a count
  (`0 products`), or in words, in about 30 languages.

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
  key you name may also stand in a part of its own (`"rating": {"reviewCount": 500}`), or in a part about the list that
  holds a list itself (`"metadata": {"reviewsCount": 700, "reviewTags": [...]}`).
- **In a page** it is read from the JSON inside it. A name that comes with different values is no total. When you took 0
  rows and the page says "No results", it is not read, unless you name the key.
- **Reviews, ratings, offers:** such a count often belongs to one row of a list, so it is read only when you name it:
  `total="reviewCount"`. Name it too when your site has a name of its own for the total.
- **Page by page:** ask it of the whole list, or of its first page. The empty page after the last one is no fault: when
  `url` says it is a later page (`page=7`, `/page/7`, `offset=100`, `cursor=...`), the total is not read.
- **Capped lists:** many sites announce more than they serve: 128,377 reviews, of which you can page through 200. So a
  list that stops after 40 rows or more stays `ok` and only carries the signal `rows-short`.

## Measured

### Is it your page? Two sets of sites it had never seen

Set 1: `bicycle` searched on 1,196 sites in 34 languages. Set 2: `umbrella` on 1,026 sites in 33 languages. One search on each
site, 0 rows taken, `url` and `final_url` given. The word check is `"bicycle" in html`. The words, the limit (at most 1 real results page in 100
called `wrong_page`) and the code were fixed before each download. Two automatic reviewers from two vendors labelled every page
and a third settled their disagreements; none saw a verdict. Both sets ran on exactly the rules of this release; set 2 was drawn to test
another version of the rule, and this one was scored next to it, unchanged.

| | set 1: falseok | set 1: word check | set 2: falseok | set 2: word check |
|---|---:|---:|---:|---:|
| real results pages called wrong, empty ones included | **12 of 954 (1.3%)** | 16 (1.7%) | **4 of 816 (0.5%)** | 9 (1.1%) |
| the site ignored the search: caught | **89 of 111 (80%)** | 60 (54%) | **82 of 108 (76%)** | 55 (51%) |
| its home page handed over: caught | 1,158 of 1,196 | **1,183** | 987 of 1,026 | **1,009** |
| its answer to another search handed over: caught | 1,120 of 1,196 | **1,184** | 949 of 1,026 | **1,011** |
| wrong answers that pass, of the three kinds together | 136 of 2,503 (5.4%) | **76 (3.0%)** | 142 of 2,160 (6.6%) | **85 (3.9%)** |

- **Set 1 missed our limit** (95% interval 0.7 to 2.2%), set 2 met it (0.2 to 1.3%). Together 16 of 1,770, 0.9%. About half of the 12
  were empty pages whose "nothing found" falseok does not read; the others were lists or frames that never name the search.
- **The plain word check lets fewer wrong answers pass.** It loses where the site itself ignores the search, because such a page
  often repeats your address in a link or a script; falseok takes the address out first. When 0 rows is already suspect to you, run both.
- **Without `url`** falseok cannot take the address out, and does no better than the word check: 16 of 954 and 12 of 816 real pages
  called wrong, 62 of 111 and 57 of 108 caught.
- **`missing_rows` on the same real pages:** 10 of 954 and 4 of 816. 11 of the 14 did list results, which is what the verdict is for;
  3 were wrong: the page had found nothing.
- **Results loaded by scripts** (125 and 101 sites): 36 and 34 are called `wrong_page`, the others `ok`. Counted in no rate above.

An earlier version of the rule missed the same limit on 1,240 other sites; it was corrected on them, so they prove nothing here.

### Is it what you asked for? Is it all of it?

- **416 searches with a place in 53 countries**, none used to write the rule (rows of our own scrapers, 13 sites, 246 of the
  searches in the US): 0 called `wrong_rows`. The same rows handed over for a place in another country: 90% caught when the place is written in full
  (`Austin, TX`), **48% when it is a bare name** (`Oslo`). Looking for the name in the rows catches 99% of both, with 14 false alarms. Of
  5 searches that a site had really answered from elsewhere, 2 were caught.
- **259 results pages that write their total in the text** ("437 results"): falseok found it by itself on **9**. It reads JSON, not
  sentences, so on ordinary pages pass `total`.
- **34 other sets of rows from 19 countries**, asked for in several languages: no false alarm; 1,031 of 1,067 wrong pairs caught, before
  the rules learned `Sydney NSW`, written without a comma.
- **Every city of the world above 15,000 people**, written the way sites write it (`Salvador, Bahia`, `Salvador, BR`, city and region in
  fields of their own ...), asked for its own country: 376,914 rows, 156 false alarms (0.04%). This list was used to correct the
  rules, so expect a little more elsewhere.

### The answers the rules were written on

What our own scrapers got on 23 December 2026, and the runs where these faults cost us. Good figures here are no proof:

| | caught | false alarms |
|---|---:|---:|
| start page in place of a flight search | 32 of 32 | 2 of 436 real pages (0.5%) |
| jobs from the wrong place | 9 of 9 searches | 0 of 20 searches |
| rows of about 25 other scrapers | | 0 of 82 runs |
| a page with 24,750 reviews, none taken (`total="ratingCount"`) | yes | 0 of 13 searches that truly found nothing |
| 2 reviews taken where 10 were asked (`total="reviewsCount"`) | 25 of 25 (0 in 1.0.0) | 0 of 25 whole answers |

Both false alarms were a search for `nurse` in Norway: the site had translated it by itself. On the lists of 17 sites the total is
found by itself on 9.

## Limits

- **Results pages that never name the search:** on new sites, 16 of 1,770 were called `wrong_page` although they were right. With 0 rows
  taken, look at the page once before you trust the verdict.
- **A wrong page can pass:** 22 of 111 and 26 of 108 sites that ignored the search stayed `ok`. So does another page that says
  "nothing found" at the address of your search; look for `asked-not-named` in `signals`.
- **A total in a part that also holds another list** (`"info": {"totalCount": 700, "offers": [...]}`) is not read by itself: it may
  count that list. Name its key, or pass the number yourself.
- **A setting read as a total:** 3 of 1,770 real results pages, all of which had found nothing, were called `missing_rows` for a number
  that belongs to something else on the page.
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
