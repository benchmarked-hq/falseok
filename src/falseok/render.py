"""Compare a fetched page with the same page after a browser ran its scripts. Facts only.

This module compares, it does not decide. In our measurements on 1,853 pages a rendered second look did not make
verdicts more accurate, so falseok never uses it to change a verdict or a confidence: the fetched page keeps the
result check_page gave it.

You bring the rendered HTML from your own browser. The library never opens a browser and never fetches anything:
same inputs, same result.

The answer is a small dict: both verdicts and confidences, both text lengths, how much the text grew, and one
`outcome` (same, grew_after_scripts, browser_blocked, differs) with a one-line `note` stating what was seen.
"""
from __future__ import annotations

from typing import Optional

from .page import check_page

# Rendered text at least this many times the fetched text counts as "grew after scripts".
GROWTH_RATIO = 3
# A fetched page under this much text that reaches RENDERED_MIN after scripts also counts as grown.
STATIC_SHORT = 200
RENDERED_MIN = 1000
# Rendered verdicts that mean the browser was turned away or got an error.
BROWSER_BLOCKS = ("block", "challenge", "captcha", "rate_limited", "soft_block", "http_error")
# Fetched verdicts treated as "fine" when deciding whether the browser alone was blocked.
FINE = ("ok",)


def compare_rendered(html, rendered_html, *, status: Optional[int] = None, headers=None, url: Optional[str] = None,
                     final_url: Optional[str] = None, rendered_status: Optional[int] = None,
                     rendered_final_url: Optional[str] = None) -> dict:
    """Experimental. Return plain facts about a fetched page and the same page after scripts ran; no verdict is changed.

    html, status, headers, url, final_url: the fetched page, as for check_page.
    rendered_html: the page's HTML from your browser (str or bytes; None or empty is read as an empty page).
    rendered_status, rendered_final_url: the browser's main response status and the address it ended at.
    """
    static = check_page(html, status=status, headers=headers, url=url, final_url=final_url)
    seen = check_page(rendered_html or "", status=rendered_status, headers=None, url=url,
                      final_url=rendered_final_url)
    s_len, r_len = static.text_length, seen.text_length
    growth = round(r_len / s_len, 2) if s_len else None
    fine_before = static.verdict in FINE
    turned_away = seen.verdict in BROWSER_BLOCKS or (rendered_status is not None and rendered_status >= 400)
    grew = (r_len >= GROWTH_RATIO * s_len and r_len > s_len) or (s_len < STATIC_SHORT and r_len >= RENDERED_MIN)
    if fine_before and turned_away:
        outcome = "browser_blocked"
        note = ("The fetched page was judged %s; the browser's copy was judged %s%s."
                % (static.verdict, seen.verdict,
                   "" if rendered_status is None else " (status %d)" % rendered_status))
    elif grew and not turned_away:
        outcome = "grew_after_scripts"
        note = "The page had %d characters of text as fetched and %d after scripts ran." % (s_len, r_len)
    elif fine_before and seen.verdict in FINE:
        outcome = "same"
        note = "Both copies were judged ok, with %d characters of text as fetched and %d after scripts ran." % (s_len, r_len)
    else:
        outcome = "differs"
        note = ("The fetched page was judged %s (%s confidence) and the browser's copy %s (%s confidence)."
                % (static.verdict, static.confidence, seen.verdict, seen.confidence))
    return {
        "static_verdict": static.verdict,
        "static_confidence": static.confidence,
        "rendered_verdict": seen.verdict,
        "rendered_confidence": seen.confidence,
        "static_text_length": s_len,
        "rendered_text_length": r_len,
        "growth": growth,
        "outcome": outcome,
        "note": note,
    }
