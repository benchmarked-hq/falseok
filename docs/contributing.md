# Contributing a signature

Found a block page falseok missed, or a real page it flagged? That is the most useful contribution there is.

1. **Save a small, cleaned copy** of the page in `tests/pages/`: keep the title, the visible text and the marker that
   gives it away; replace tokens, IDs, cookies and the site's name with `REDACTED` or `example.com`. Name it after
   the category: `block_<what>.html`, `soft404_<what>.html`, `shell_<what>.html`, or `ok_<what>.html` for a real page
   that was flagged.
2. **Add one entry** to `src/falseok/signatures.json`:

   ```json
   {
     "id": "short-kebab-name",
     "category": "soft_block",
     "in": "text",
     "pattern": "words that only a block page says",
     "max_text": 2000,
     "note": "where you met it, without naming the site"
   }
   ```

   - `in`: `title`, `text` (title plus visible text), `html` (raw, scripts included), `heading` (the first `<h1>`
     and `<h2>` headings) or `header` (a response header; then also give `"header": "its-name"`).
   - `regex: true` if the pattern is a regular expression. Keep it simple; the test suite runs every regex against
     long adversarial strings with a time limit.
   - `max_text`: how much visible text a page may have for the rule to count (default 3,000). Lower it for markers
     that also live on real pages (script names, widget classes, cookie wording).
   - `vendor`: only if the page itself names the anti-bot vendor.
   - `in_data: true` only if the phrase would almost never appear in real data.
3. **Add the expected verdict** for your page to `PageTests.expected` in `tests/test_falseok.py`.
4. **Regenerate the rule list** and run the tests:

   ```bash
   python scripts/make_signature_docs.py
   python -m unittest discover -s tests
   ```

The test suite includes long real-looking pages with every rule's wording injected into footers, scripts and cookie
banners; a rule that fires on them will fail the build. That is on purpose.

## Code changes

Standard library only, Python 3.10 or newer. Run the full suite before a pull request. The property tests in
`tests/stress/test_props.py` need `hypothesis` (`pip install hypothesis`) and are skipped without it.
