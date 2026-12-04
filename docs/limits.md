# Known limits

falseok is a set of rules, so it is predictable and it can be wrong in predictable ways. These are the ones we know.

**Content that lives in hidden data.** Some sites send almost no visible text and keep the content in a JavaScript
data blob. falseok counts visible text, so a page with under 150 characters is `empty_shell` even if your parser
reads the blob. Pages slightly above 150 characters pass as `ok`: a large video site's home page came back with
only its footer (192 characters in 1 MB) and was judged `ok`. If you parse embedded JSON, judge your parsed result
with `falseok data` instead, or pass a higher `min_text`.

**A login page you asked for is a login page.** A site's home page that is a sign-in form ("Continue with phone,
Email or username") is reported `ok`: falseok cannot know you wanted something else. The password-field check only
fires on short pages.

**Words have more than one meaning.** "Access Denied" is also a film, "Forbidden" a book, "Slow Down" a song.
The rules for such words need the server's wording around them ("You don't have permission to access", "Reference
#") or must be the whole page. A block page worded in a new way can slip through: please send it (see
[contributing](contributing.md)).

**Languages.** Most rules are in English. A few are translated where we met them (page-not-found titles in eight
languages; the search engine's "trouble accessing" page in six). A block page in another language may only be
caught by its size (`empty_shell`) or not at all.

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
