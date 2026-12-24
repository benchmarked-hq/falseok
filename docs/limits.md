# Known limits

falseok is a set of rules, so it is predictable and it can be wrong in predictable ways. These are the ones we know.

**A dead address served as a normal page.** Many sites answer an address that no longer exists with their home page
or another normal page, status 200, no redirect. From the page alone this cannot be known: the page is real, just not
the one you asked for. Pass `url` and `final_url`: falseok checks whether the page carries the words of the
address. Strong mismatches can trigger a low-confidence `soft_404` with the `lost-slug` signal. Valid aliases,
translated names and sites that use only a path ID can give false alarms. It still misses some: on 1,068 real deep addresses each answered with its
own site's home page, 0.4.0 called 12% of them (about 1 in 8) `ok` with high confidence (0.3.0: 23%). Without the
address, measured on the 4,199 labelled pages of the 0.5 benchmark set, a sure verdict was wrong 6.3 times in 1,000;
with it, 1.5. On sites it has already seen pages of, the [site memory](memory.md) closes most of the rest: 2 of 2,154
such pages still got a sure `ok`, against 242 without it. On a site it has not seen, it cannot help.

**The right site, the wrong page, at the right address.** A travel search we follow answered some of its search addresses
with its own start page: status 200, no redirect, and the same `og:url` as the real results page. Nothing on the page
says it is the wrong one, so `check_page` says `ok`. You know what you asked for:
`check_answer(html, url=url, rows=0, asked=["JFK", "LHR"])` calls the start page `wrong_page` and keeps the results page `ok`. It is
not sure either: on two sets of new sites it caught 89 of 111 and 82 of 108 that had ignored the search, and called 12 of 954 and 4
of 816 real results pages wrong. Without `url` it does no better than looking for the word in the page. See [answer](answer.md#measured).

**Rows from the wrong place, rows left behind.** `check_answer` judges a place mostly by its country, so a bare city name is weak:
handed rows from another country, it caught 90% when the place was written `Austin, TX` and 48% when it was only `Oslo`. It reads a
total from JSON, not from a sentence: it found the total by itself on 9 of 259 pages that wrote one in their text. Pass `total`.

**Pages that need JavaScript.** falseok reads the HTML you give it; it runs no scripts. A page whose content is built
by its scripts arrives as a menu and a footer: falseok calls it `empty_shell` with `action: render_js` when it can tell;
a heavy page of menus with no paragraph is at most a `medium` `ok`; other cases can pass as `ok`. If your scraper already drives a browser, give falseok the
rendered HTML.

**Pages whose data sits in a script.** Some sites send every row as JSON inside the page and draw the text later. Such a page
reads as empty, so `check_page` and `falseok run` can call it `empty_shell` although your parser gets everything: 5 of 5
search pages of one large rental site. `check_answer` with your `rows` keeps it `ok`; for `falseok run` pass
`--allow empty_shell`.

**A browser second look.** We measured whether running the page in a browser, and judging that copy too, would help on
the pages falseok is unsure or wrong about: 1,853 of them. It did not. The best rule we found raised the confidence on
about 11% of the unsure pages, but was wrong about 11 times in 1,000 when it did, against 1.5 in 1,000 for a normal
`high`; wrong verdicts did not drop. A plain headless browser was itself blocked on about 12% of its visits, and
falseok does not get around blocks. So falseok never uses a rendered page to change a verdict or a confidence.
The experimental Python helper `compare_rendered(html, rendered_html, ...)` only reports what it sees: both verdicts and confidences, both text
lengths, and one `outcome` (`same`, `grew_after_scripts`, `browser_blocked`, `differs`). You bring the rendered HTML
from your own browser; the library never opens one and never fetches anything.

**JSON APIs are not benchmarked.** The [API check](api.md) follows documented error conventions and is unit-tested,
but there is no labelled set of real API answers to measure it on, so we quote no accuracy for it.

**A block that answers with a valid, empty result.** Some APIs answer a client they have blocked with `200` and
well-formed JSON holding zero results. One such answer is indistinguishable from a real search with no results, and
falseok does not guess: alone it stays `ok` (low confidence, signal `api-empty-result`). Only context helps: a control
query that always has results, checked with `expect=` (the reliable way), the previous page's "there is more"
(`expect_more=True`), or `SiteMemory.check_api` noticing several different requests in a row come back empty from an
endpoint that answered with items before. The memory rule needs a few lost requests before it speaks, and a run of
searches that really find nothing can look the same; both rules only lower trust (`empty_shell`, low confidence).
"No items" means no list with an element and no count above 0, so on an endpoint that returns single records (`?id=5`)
a few records in a row whose lists are all empty look like a quiet block: use the memory rule on list and search
endpoints only.

**Very short real pages.** A splash page with a logo and one link, or a real page of a few lines, looks like an empty
shell. falseok may flag it; when such a page still carries a link or an image, the verdict is `low` confidence, not
`high`, so you can send it for a second look instead of dropping it.

**Content that lives in hidden data.** Some sites send almost no visible text and keep the content in a JavaScript
data blob. falseok counts visible text, so a page with under 150 characters is `empty_shell` even if your parser
reads the blob. Pages slightly above 150 characters pass as `ok`: a large video site's home page came back with
only its footer (192 characters in 1 MB) and was judged `ok`. If you parse embedded JSON, judge your parsed result
with `falseok data` instead, or pass a higher `min_text`.

**Skeleton pages are caught through `<main>` only.** A page that arrives with its menu and footer but an empty
content area is `empty_shell` when that area is a `<main>` element (`main-empty`). The same skeleton built from plain
`<div>`s, or marked only with `role="main"`, is not recognised: on the pages we measured, that variant added no catch.
Like every empty-shell verdict it is about visible text, so a parser that reads the embedded data may still succeed
on such a page.

**A login page you asked for is a login page.** A site's home page that is a sign-in form ("Continue with phone,
Email or username") is reported `ok`: falseok cannot know you wanted something else. The password-field check only
fires on short pages.

**Words have more than one meaning.** "Access Denied" is also a film, "Forbidden" a book, "Slow Down" a song.
The rules for such words need the server's wording around them ("You don't have permission to access", "Reference
#") or must be the whole page. A block page worded in a new way can slip through: please send it (see
[contributing](contributing.md)).

**Languages.** Anti-bot services mostly answer in English or with markers that have no language, and those rules
work everywhere. What sites write themselves is another matter. "Page not found" is covered in about 35 languages and
the search engine's "trouble accessing" page in 27, each phrase copied from a page that really came back, none
translated by us. On 168 refused responses from sites in 42 languages, the page alone (no status given) was flagged
154 times; the 14 misses are sites that answer a missing page with their home page or with wording of their own.
Refusals worded by the site ("we need to verify that our visitors are real people") exist only where we met them:
a block page in a language we have not seen may be caught only by its size (`empty_shell`) or not at all. Send it
(see [contributing](contributing.md)).

**A title that is the error.** On pages of up to 20,000 characters a title such as "Page not found - Site" or
"Erreur 404" is a `soft_404` even when the page still carries the site's full menu. The title must start or end with
the error, so "404 Media", "HTTP 404 - Wikipedia" or "How to fix a Page Not Found error" stay `ok`; an article
titled exactly "Page not found: ..." would be flagged.

**Title rules see the first 10,000 characters.** A title longer than that is cut for the rules only; the `title`
field in the result stays whole. The longest title among our saved pages has 743 characters.

**Deeply nested JSON.** How deep JSON may nest before it is called unreadable depends on the Python version: about
1,000 levels on 3.10 and 3.11, far more from 3.12. JavaScript can read deeper at the page check, so on such a body
the two languages can differ. `check_api`, the data loaders and the command line treat too-deep JSON as unreadable in
both.

**JavaScript and one huge open tag.** A single unclosed tag with millions of attribute characters can exhaust the
regular-expression engine's stack in JavaScript (a `RangeError`). Python is not affected.

**Pages that are almost all markup.** A page with almost no text is read in linear time but slowly in Python, about
0.13 s per MB.

**`0.0` and `0` in JavaScript.** JavaScript cannot tell `0.0` from `0`, so a result that carries one can print the
other.

**Your own rules.** Patterns you add as custom rules run on the page text: keeping them fast is up to you.

**Headers only add, and only for four services.** A header rule exists where we met the header on real blocked
responses and never on a real page: Cloudflare, DataDome, AWS WAF, PerimeterX. Other services mark blocks in headers
too; we add them when someone sends a real case. A response with none of these headers is judged by its page, as
before.

**The vendor is only named when the page names it.** A block page with no vendor marker gets the right category and
`vendor: None`.

**Status codes.** falseok judges the body. Pass the status when you have it: HTTP 429 alone means `rate_limited`;
a 4xx/5xx with no other signal becomes `http_error`. In Python, a status that is not a number from 100 to 599 is
ignored, because some clients report 0 for a failed request.

**Data checks compare shapes, not truth.** A price that changed from 10 to 12 is not an issue. A price column that
went 40% empty is. Thresholds are shares; a dataset that legitimately shrinks by more than 20% (a sale ended) will
be reported until you raise `max_drop` or update your last good run.

**Size.** Comparing 1,000,000 rows x 10 fields takes about 37 seconds and 1.3 GB of memory on our test machine. A
50 MB page takes about 9 seconds.

**`falseok run` sees what the scraper's HTTP client sees.** It follows the clients listed in [falseok run](run.md) and
says so when it saw nothing. A row is tied to a page only by the page's address or title, so a row built from an API
answer that carries neither stays unlisted. It is untested on Windows.
