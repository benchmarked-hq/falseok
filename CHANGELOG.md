# Changelog

## 0.1.0 (unreleased)

First release.

- `falseok page`: verdicts `ok`, `not_html`, `challenge`, `captcha`, `rate_limited`, `login_wall`, `consent_wall`,
  `soft_block`, `soft_404`, `empty_shell`, `http_error`; names the anti-bot vendor when the page shows it.
- `falseok data`: rows dropped, fields missing, emptied or constant, type changes, duplicates, block-page text in
  values. Reads JSON, JSON Lines, CSV/TSV (separator detected), UTF-8, UTF-16, cp1252 and gzip.
- Signatures from block pages real scrapers received, in `signatures.json`; documented in `docs/signatures.md`.
- Python API: `check_page`, `compare`, `check_rows`, `load_rows`, `decode_html`, `load_signatures`.
- Standard library only, Python 3.10+.
