"""Page check: is this "200 OK" page real content, or a block page in disguise?"""
from __future__ import annotations

import gzip
import json
import math
import os
import re
import sys
import threading
import unicodedata
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
from html import unescape as _unescape
from importlib import resources
from typing import List, Optional, Union
import ipaddress
from urllib.parse import parse_qsl, unquote
from urllib.parse import urljoin as _stdlib_urljoin
from urllib.parse import urlsplit as _stdlib_urlsplit

_LONG_ENTITY = re.compile(r"&#(x[0-9a-f]{13,}|[0-9]{13,});?", re.I)


def unescape(text):
    """Bound integer conversion while preserving zero-padded character references."""
    def shorten(match):
        value = match[1]
        base = 16 if value[0] in "xX" else 10
        digits = (value[1:] if base == 16 else value).lstrip("0") or "0"
        return "\ufffd" if len(digits) > 12 else f"&#{int(digits, base)};"
    return _unescape(_LONG_ENTITY.sub(shorten, text) if "&#" in text else text)


# When several signals fire, the strongest category wins.
PRIORITY = [
    "challenge",
    "captcha",
    "rate_limited",
    "login_wall",
    "consent_wall",
    "soft_block",
    "soft_404",
    "empty_shell",
]
VERDICTS = ["ok", "not_html", "invalid_payload", *PRIORITY, "http_error", "missing_content",
            "wrong_page", "wrong_rows", "missing_rows"]  # the last three only from check_answer (answer.py)

# A rule without its own max_text only counts on pages with at most this much visible text.
# Real block pages measured so far carry 0 to ~2,000 characters; real content pages carry far more.
DEFAULT_MAX_TEXT = 3000

# Title and text rules read only the first TITLE_SCAN characters of the title. The longest title in ~22,000 stored
# real pages has 743; a 1 MB title read whole cost seconds (every text rule runs on a page whose text is short).
# Beyond the cap the title is read as if it ended there: a phrase past it is not seen, and a pattern that wants the
# title's end ($) can match at the cut. The result's title field stays whole.
TITLE_SCAN = 10000

# Measured on 530 real pages: real content under 300 characters of text came with at most 19 scripts, while
# apps that never rendered (only their menu or footer visible) came with 24 to 52.
SHELL_TEXT = 300
SHELL_SCRIPTS = 20
# ... but a pile of scripts alone is no proof: on 438 more real pages three small ones (176 to 284 characters, 24 to 33
# scripts) were complete. Above min_text the page also has to show that its content is missing (_Page.not_rendered):
# the shells measured kept at most 89 characters outside header, menus and footer, the three real pages 176+.
SHELL_FRAME_TEXT = 120
# A short page under heavy markup: under SHELL_TEXT characters of text, SHELL_MARKUP+ characters of
# markup, FRAME_SCRIPTS+ scripts and not one paragraph of SURE_PARAGRAPH_TEXT characters. Tuning set: 8 unusable pages,
# no real one; on the untouched half it flagged 2 real pages for 1 catch, so it is only a doubt (_ok_doubt), no verdict.
SHELL_MARKUP = 60000
# A login box beside the page's own content is not a login wall: on 438 real pages a home page carried 1,405
# characters outside its forms, the login-only pages at most 284.
LOGIN_SIDE_TEXT = 800
# The same failure with a menu and a footer around it: the page passes the text test only thanks to them, while its
# <main> holds next to no text and not one link. On 798 real pages every such page under MAIN_PAGE_TEXT characters was a skeleton waiting for its scripts (room,
# search and home pages of two travel sites, 694 to 1,744 characters); real pages that leave <main> empty carried 4,474+.
MAIN_PAGE_TEXT = 3000
# Content can also sit beside <main>: on 962 pages of 39 languages the skeletons carried at most 461 characters
# outside <main>, the page header, menus and footer (an app-install notice); a real home page with its weather
# report there, 804.
SIDE_TEXT = 600
# The same skeleton without a <main> to point at: header, menus and footer, and next to nothing between them. On the
# labelled sets the skeletons kept 0 to 23 characters outside that frame and the frame was mostly menu labels; a real
# page with an empty middle carried its own prose in the header (more than half of its text outside links and buttons).
FRAME_ONLY_TEXT = 25
# Unfilled {{placeholders}}: at least two, and under this much text once they are taken out (the 0.5 cap on the whole
# text, now on the text the placeholders leave). On 26,322 labelled pages the real pages full of placeholders left 605+.
TEMPLATE_LEFT_TEXT = 500
# Confidence (measured on 3,637 labelled pages). An empty-shell verdict under this much text was never
# wrong on 171 pages (the real pages it missed carried 60 to 98 characters).
SURE_EMPTY_TEXT = 40
# An "ok" page below DEFAULT_MAX_TEXT is still sure when its content shows: at least SURE_TEXT characters and
# SURE_PARAGRAPHS paragraphs of SURE_PARAGRAPH_TEXT+ characters each (98 such pages, none unusable).
SURE_TEXT = 1000
SURE_PARAGRAPHS = 3
SURE_PARAGRAPH_TEXT = 120
# A long explanation of a server failure can itself have paragraphs.
_SERVER_ERROR = re.compile(r"^(?:http )?5\d\d(?:$|\s*[-:|])|\b(?:error|service (?:temporarily )?unavailable|"
                           r"bad gateway|gateway time[ -]?out|under maintenance|access denied|forbidden)\b", re.I)
# A vendor's marker found only in the markup of a page that shows this much text is its script riding along on a
# page, not its challenge: medium, unless a second signal agrees.
VENDOR_PAGE_TEXT = 50
# A sure "ok" page that may still be another page than the one asked for drops to medium (_ok_doubt). One of them:
# a heavy page (HEAVY_RATIO bytes of markup per character of text, HEAVY_SCRIPTS+ scripts, under HEAVY_TEXT chars)
# with not one long paragraph: menus and footers around an app that never rendered.
HEAVY_RATIO = 30
HEAVY_SCRIPTS = 20
HEAVY_TEXT = 6000
FRAME_SCRIPTS = 4
# Another: a deeper address whose own words (the last path part, PATH_WORD+ letters each, compared on their first
# PATH_WORD_PREFIX letters, accents ignored) show neither in the address the server landed on or names as canonical
# (when that is another path), nor anywhere on a page written in Latin letters (LATIN_SHARE of its first letters):
# a dead address answered by some other page. A Latin slug on a page in another script is a transliteration: skipped.
PATH_WORD = 4
PATH_WORD_PREFIX = 5
LATIN_SHARE = 0.5
# "Nowhere on the page" became "in the title at most PATH_TITLE_THIRDS thirds of the words and in the text
# outside links and buttons at most PATH_TEXT_THIRDS thirds": a front page served at a dead address names its own
# articles in links, and one common slug word in its text no longer clears it. Measured on saved pages (two halves of sites,
# design and confirmation): 1,068 deep addresses answered by their site's home page still "ok high" 23% -> 12%, 2,301 real
# deep pages losing "high" 3.5% -> 4.9%.
PATH_TITLE_THIRDS = 1
PATH_TEXT_THIRDS = 2
# Another: a search address whose term the page echoes only once, with no number within RESULT_COUNT_GAP characters
# of it and no "nothing found" line: the results were left to scripts (tuning set: 13 real pages lost, 0 wrong).
RESULT_COUNT_GAP = 40
# A query value made of words (the term on a search path whose key is not in _SEARCH_KEYS: /search?phrase=laptop).
_QUERY_WORDS = re.compile(r"[^\W\d_][\w -]*")
# "Not found" phrase rules that a search with no results also says ("no pages were found"): on a search address that
# the page answers (its term shown), they are the answer, not a missing page (_search_answered). A "404" is not.
_NOT_FOUND_WORDS = {"not-found-short", "not-found-text", "not-found-heading", "not-found-title", "not-found-title-long"}
# An <input> tag's name and quoted value (the tag: _INPUT_TAG below): a search box filled with the term, for a page
# checked without its address.
_INPUT_NAME = re.compile(r"""\bname[\t\n\r\f ]*=[\t\n\r\f ]*["']?([\w-]+)""", re.I)
_INPUT_VALUE = re.compile(r"""\bvalue[\t\n\r\f ]*=[\t\n\r\f ]*(["'])(.*?)\1""", re.I | re.S)
# An empty-shell verdict on a status-200 page with some text (under SURE_EMPTY_TEXT) that still shows an image or a
# link is not sure on that alone: a short real page (a splash, a logo and "enter") looks the same.
_WAY_ON = re.compile(r"<(?:img|a[\t\n\r\f ][^>]*href)\b", re.I)

# The page is read with a few regular expressions, not an HTML parser: same text, about 5 times faster, and the same
# result on every Python version (the standard library parser changed its rules for <script> and friends in 2025).


# Python 3.11 brought atomic groups and possessive quantifiers ("never give back what you matched"). Older versions get
# the same behaviour from a lookahead + backreference: the same matches, about a fifth slower on the tag passes.
_ATOMIC = sys.version_info >= (3, 11)


def _attrs(name: str) -> str:
    """A tag's attributes, up to its ">". Quotes count only after "=" (a quoted value may hold ">"), like a browser.
    The value match is atomic: no slow backtracking on a tag that never closes."""
    if _ATOMIC:
        return r"""[^>=]*+(?:=[\t\n\r\f ]*+(?>"[^"]*"|'[^']*'|)[^>=]*+)*+"""
    return r"""[^>=]*(?:=[\t\n\r\f ]*(?=(?P<%s>"[^"]*"|'[^']*'|))(?P=%s)[^>=]*)*""" % (name, name)


def _anycase(names: str) -> str:
    """Tag names as [sS][cC][rR]... instead of re.I: about a third faster, and HTML tag names are ASCII anyway."""
    return re.sub(r"(?<!\\)[a-z]", lambda m: f"[{m.group(0)}{m.group(0).upper()}]", names)


# Elements whose content is never read as tags; a browser shows the text of the last five but not of script/style.
_RAW = ("script", "style", "xmp", "iframe", "noembed", "noframes", "textarea", "title")
# Every tag pattern below also ends at the end of the page (\Z): a tag that never closes runs to the end, as in a
# browser, and the search never restarts from each "<" (a page of 10,000 unclosed tags would take minutes).
# The first pass also finds noscript/template tags: their content is never shown (they nest: web components put
# templates in templates).
# (The names are written as a tree behind a first-letter check: this pattern is tried at every "<" of the page. A
# first gate turns away <div>, <a>, <p>... in one step; the three branches never match at the same place, so their
# order does not matter.)
# A comment is matched whole, up to its first "--!?>" (or the end of the page): the dash loop stops at each "-", so
# the end found is the first one after "<!--", as a separate search for it would find. One search less per comment.
_OPEN = re.compile(r"<(?=[/!sStTiInNxX])(?:(?=[/nNtT])(?P<end>/?)(?=[nNtT])(?P<skip>%s)(?=[\s/>])[^>]*(?:>|\Z)"
                   r"|(?=[sSxXiInNtT])(?P<raw>%s)(?=[\s/>])%s(?:>|\Z)|!--%s(?:--!?>|\Z))"
                   % (_anycase("noscript|template"),
                      _anycase(r"s(?:cript|tyle)|xmp|iframe|no(?:embed|frames)|t(?:extarea|itle)"), _attrs("a"),
                      r"(?:[^-]++|-(?!-!?>))*+" if _ATOMIC else r"(?:[^-]+|-(?!-!?>))*"))
_CLOSE = {t: re.compile(r"</%s(?=[\s/>])[^>]*(?:>|\Z)" % _anycase(t)) for t in _RAW}
# Never shown either: an <svg> up to its end, or up to a page tag when it was never closed (atomic again).
# A self-closed <svg .../>: its first ">" right after a "/" (= the lazy [^>]*?/>, which cannot pass a ">" either; the
# "/" cannot come before the attributes, a "g" stands there), about a tenth faster on the svg pass.
_SVG = re.compile(
    (r"<%s(?=[\s/>])(?:[^>]*+(?<=/)>|(?:[^<]++|<(?!/%s|(?:%s)[\s/>]))*+(?:</%s[^>]*(?:>|\Z))?)" if _ATOMIC else
     r"<%s(?=[\s/>])(?:[^>]*(?<=/)>|(?=(?P<s>(?:[^<]+|<(?!/%s|(?:%s)[\s/>]))*))(?P=s)(?:</%s[^>]*(?:>|\Z))?)")
    % (_anycase("svg"), _anycase("svg"), _anycase("body|main|article|section|p|div|h1|h2|h3|ul|table|footer"), _anycase("svg")))
# Tags that break a line in a browser (written as a tree for speed): text on both sides must not glue together.
# A first-letter gate, the most frequent names first (a name followed by its delimiter matches one way only, so the
# order does not change a match), and a bare ">" taken before the attribute loop: about a tenth faster, same matches.
_BLOCK_TAG = re.compile(r"</?(?=[dDlLpPtTiIhHbBuUsSfFaAnNoOmM])(?:%s)(?:>|[\t\n\r\f /]%s(?:>|\Z))" % (_anycase(
    r"d(?:iv|d|t|l|etails|ialog)|l(?:i|abel|egend)|p(?:re)?|t(?:d|r|h(?:ead)?|able|body|itle|foot|extarea)|i(?:mg|nput)"
    r"|h(?:[1-6]|eader|r|tml)|b(?:r|utton|ody|lockquote)|ul|s(?:ection|elect|ummary)|f(?:ooter|orm|ig(?:ure|caption)"
    r"|ieldset)|a(?:rticle|side|ddress)|nav|o(?:ption|l)|main"), _attrs("a")))
_ANY_TAG = re.compile(r"<(?:/?[a-zA-Z]|[!?])%s(?:>|\Z)|</(?![a-zA-Z])[^>]*(?:>|\Z)" % _attrs("a"))
# <input> tags, then their attributes one by one (name, optional value), the way a browser reads them.
_INPUT_TAG = re.compile(r"<%s(?=[\t\n\r\f />])(%s)(?:>|\Z)" % (_anycase("input"), _attrs("a")))
_MAIN_OPEN = re.compile(r"<%s(?=[\t\n\r\f />])%s(?:>|\Z)" % (_anycase("main"), _attrs("a")))
_MAIN_CLOSE = re.compile(r"</%s(?=[\t\n\r\f />])[^>]*(?:>|\Z)" % _anycase("main"))
# The page's frame around its content: header, menus, footer.
_FRAME_OPEN = re.compile(r"<(%s)(?=[\t\n\r\f />])%s(?:>|\Z)" % (_anycase("header|nav|footer"), _attrs("a")))
_FRAME_CLOSE = {t: re.compile(r"</%s(?=[\t\n\r\f />])[^>]*(?:>|\Z)" % _anycase(t)) for t in ("header", "nav", "footer")}
_PAGE_LANDMARK = re.compile(r"<(?:%s)(?=[\t\n\r\f />])" % _anycase("header|nav|footer|main|article"))
_ARTICLE_OPEN = re.compile(r"<%s(?=[\t\n\r\f />])" % _anycase("article"))
_ARTICLE_CLOSE = re.compile(r"</%s(?=[\t\n\r\f />])[^>]*(?:>|\Z)" % _anycase("article"))
# Input types that are not a field a visitor types into.
_NOT_FIELD = ("hidden", "submit", "button", "checkbox", "radio", "file", "image", "reset")
_HEADING_OPEN = re.compile(r"<[hH][12]%s>" % _attrs("a"))
_HEADING_END = re.compile(r"</[hH][1-6](?=[\t\n\r\f />])")
_LINK_TAG = re.compile(r"<[aA](?=[\t\n\r\f />])(%s)(?:>|\Z)" % _attrs("a"))
_ATTR = re.compile(r"""([^\t\n\r\f />"'=][^\t\n\r\f /=>]*)(?:[\t\n\r\f ]*=[\t\n\r\f ]*("[^"]*"|'[^']*'|[^>\t\n\r\f ]*))?""")
_MOUNT = re.compile(r"""id\s*=\s*["']?(?:root|app|__next|__nuxt|svelte|main-app)["'\s/>]""")
# Proof that a page's content never arrived: its app's mount point left empty, or a template never filled in.
_EMPTY_MOUNT = re.compile(r"""id\s*=\s*["']?(?:root|app|__next|__nuxt|svelte|main-app)["']?(?=[\s/>])[^>]*>\s*</""")
_NOT_RENDERED = re.compile(r"\{\{[^{}]{1,80}\}\}|\bloading\b", re.I)
# A loading note in the words real stuck pages used ("Loading...", Finnish "Ladataan").
_LOADING = re.compile(r"\bloading\.\.\.|\bladataan\b|\bcarregando(?: \S+){0,2}\.\.\.|جاري التحميل", re.I)
# Rows of dots an app draws where its text will go (a 77-dot line, again and again), never filled in.
_DOT_ROWS = re.compile(r"(?:^| )\.{30,}(?: \.{30,}){2,}")
# A template's {{name}} the app never filled in (Angular's {{'key' | translate}}).
_TEMPLATE = re.compile(r"\{\{[^{}]{1,80}\}\}")
# A search that found nothing, said inside <main>: the page answered, it is not an empty frame.
_NO_RESULTS = re.compile(r"nothing matched your search|\bno (?:matching )?(?:search )?results\b|\bkeine? suchergebnis|"
                         r"\baucun r[ée]sultat|\baffichage de 0 r[ée]sultat|\bsin resultados\b|\bnessun risultato\b|\bgeen (?:zoek)?resultaten\b|"
                         r"ничего не найдено|検索結果.{0,10}0件", re.I)
_LABELS = re.compile(r"<(a|button)(?=[\t\n\r\f />])[^>]*>.*?</\1[\t\n\r\f ]*>", re.I | re.S)
# A link to a place on the same page ("skip to content"): a way around the frame, not content.
_JUMP_LINK = re.compile(r"""<a\b[^>]*\bhref\s*=\s*["']#[^"']*["'][^>]*>.{0,120}?</a\s*>""", re.I | re.S)
_FORM = re.compile(r"<%s(?=[\t\n\r\f />]).*?(?:</%s[^>]*>|\Z)" % (_anycase("form"), _anycase("form")), re.S)
# Curly quotes and "…" become plain ones, so "isn’t" matches a rule written as "isn't". (\s+ already turns nbsp into a space.)
_PLAIN = {"’": "'", "‘": "'", "ʼ": "'", "“": '"', "”": '"', "…": "...", "\u200b": ""}
_PLAIN_RX = re.compile("[%s]" % "".join(_PLAIN))
_PLAIN_ITEMS = tuple(_PLAIN.items())
_BAD_CHAR = re.compile("[\x00-\x08\x0b\x0e-\x1f\ufffd]")

# The address checks (only when check_page gets an address) read lowercased paths one whole segment at a time, an
# optional file extension allowed: "/authors" is not "auth", "/errors-and-omissions-blog" is not "error".
# Sign-in pages by path segment (users/sign_in and account(s)/login end in one of these too).
_LOGIN_PATH = re.compile(r"(?:^|/)(?:log-?in|sign-?in|sign_in|logon|auth|authenticate|sso|oauth2?|authorize|uyegirisi)"
                         r"(?:\.[a-z0-9]+)?(?:/|$)")
# Sign-in words in a page title (for an "ok" page reached at a deeper address, _ok_doubt).
_LOGIN_TITLE = re.compile(r"\b(?:log ?in|sign ?in|anmelden|connexion|iniciar sesi|accedi|accesso|prisijungti|zaloguj|"
                          r"bejelentkez|войти|вход)|ログイン", re.I)
# Sign-in services on a host of their own.
_LOGIN_HOST = re.compile(r"^(?:login|auth|sso|accounts)\.")
# Consent and cookie walls on a host of their own.
_CONSENT_HOST = re.compile(r"^(?:consent|guce)\.")
# Consent and cookie walls by path segment.
_CONSENT_PATH = re.compile(r"(?:^|/)(?:consent|cookie-consent|cookies|gdpr|privacy-gate|cmp)(?:\.[a-z0-9]+)?(?:/|$)")
# Error pages by path segment or file name (404.aspx, error.html, /errors/500...).
_ERROR_PATH = re.compile(r"(?:^|/)(?:404|500|errors?|error[-_]?page|page_error|notfound|not-found|page-not-found|"
                         r"pagenotfound)(?:\.[a-z0-9]+)?(?:/|$)")
# A home page: "/", "/index.*", or a single language segment (/en/, /de-de/, /pt_br), with or without its index.
_HOME_PATH = re.compile(r"^/(?:[a-z]{2}(?:[-_][a-z]{2,4})?(?:/|$))?(?:index\.[a-z0-9]+)?$")
# A paragraph (its inner markup, bounded so an unclosed <p> costs little) and any tag inside it, for _shows_content.
_PARAGRAPH = re.compile(r"<p\b[^>]*>(.{0,4000}?)</p>", re.S | re.I)
_TAG = re.compile(r"<[^>]*>")
# Google's hosts, where /sorry/ is the "unusual traffic" captcha.
_GOOGLE_HOST = re.compile(r"(?:^|\.)google(?:\.[a-z]{2,3}){1,2}$")
# Query keys that carry what the visitor searched for.
_SEARCH_KEYS = ("q", "query", "search", "s", "k", "keyword", "keywords", "term", "text", "w")
# A file extension at the end of a path part (.html, .php...), and the letters of a text: all, and the Latin ones.
_PATH_EXT = re.compile(r"\.[a-z0-9]{1,5}$")
_ANY_LETTER = re.compile(r"[^\W\d_]")
# U+00C0-U+024F (Latin-1 Supplement to Latin Extended-B) on purpose, written as escapes; it also takes × and ÷, as before.
_LATIN_LETTER = re.compile(r"[A-Za-zÀ-ɏ]")
# Every byte but a-z and A-Z (the ASCII letters _ANY_LETTER matches), for bytes.translate to drop.
_NOT_ASCII_LETTER = bytes(b for b in range(128) if not chr(b).isalpha())
# A search results path, by segment.
_SEARCH_PATH = re.compile(r"(?:^|/)(?:search|s|find|results?|suche|recherche|buscar?|cerca|ricerca|zoeken|szukaj|"
                          r"cautare)(?:\.[a-z0-9]+)?(?:/|$)")
# <link> tags, for the page's canonical address.
_LINK_REL = re.compile(r"<%s(?=[\t\n\r\f />])(%s)(?:>|\Z)" % (_anycase("link"), _attrs("a")))
# <meta> tags, for a <meta http-equiv="refresh"> redirect, and the address in its content ("5; url='/next'").
_META_TAG = re.compile(r"<%s(?=[\t\n\r\f />])(%s)(?:>|\Z)" % (_anycase("meta"), _attrs("b")))
_REFRESH_URL = re.compile(r"""[\t\n\r\f ]*[\d.]*[\t\n\r\f ]*[;,]?[\t\n\r\f ]*(?:url[\t\n\r\f ]*=[\t\n\r\f ]*)?(["']?)(.*)""",
                          re.I | re.S)
# Redirect targets that are a wall or an error page instead of the page asked for: (id, category, host, path).
_REDIRECT_TARGETS = (
    ("redirect-login", "login_wall", _LOGIN_HOST, _LOGIN_PATH),
    ("redirect-consent", "consent_wall", _CONSENT_HOST, _CONSENT_PATH),
    ("redirect-error", "soft_404", None, _ERROR_PATH),
)

# What to do with a result. falseok never suggests how to get past a block: "stop" means the site refuses this client
# or wants a person, and that is where the advice ends.
ACTIONS = ["keep", "render_js", "retry", "backoff", "drop", "decompress", "stop"]
_VERDICT_ACTION = {
    "ok": "keep",
    "empty_shell": "render_js",
    "rate_limited": "backoff",
    "challenge": "stop",
    "captcha": "stop",
    "soft_block": "stop",
    "login_wall": "stop",
    "consent_wall": "stop",
    "soft_404": "drop",
    "missing_content": "drop",  # set by expect= (expect.py), never by _finish
}
# soft_block signals that say the site itself failed for now (maintenance, a server error, the code crashed), not
# that it refused this client: a page holding only these says retry (backoff with a Retry-After), not stop.
_TEMPORARY = frozenset({"server-error-code", "under-maintenance", "php-fatal-error", "something-went-wrong",
                        "unavailable-title"})


def _later(retry_after) -> str:
    """The action for a failure that may pass: backoff when the server said when, else retry."""
    return "backoff" if retry_after is not None else "retry"


_PACKED_START = (b"\x1f\x8b", b"\x78\x01", b"\x78\x5e", b"\x78\x9c", b"\x78\xda", b"\x28\xb5\x2f\xfd")
_PACKED_HEADER = re.compile(r"(?:^|[\s,])(?:x-)?(?:gzip|br|zstd|deflate|compress)(?:$|[\s,;])", re.I)
# How sure a verdict is, from the strongest signal of the winning category. High: the service or the protocol said it
# (a vendor named, a response header, status 429, a redirect to a block address, an empty body). Medium: a phrase rule
# or a redirect to a wall or error page. Low: a guess from the page's shape, or a redirect to the home page. Ids not
# listed here are signature rules: high with a vendor or when read from a header, else medium. Two different signals
# agreeing make a medium verdict high (see _finish). Levels measured on the labelled pages (tuning set).
_SIGNAL_CONFIDENCE = {
    "http-429": "high",
    "redirect-block": "high",
    "access-denied": "high",  # 147 pages, never wrong
    "not-found-title": "high",  # the page's own "not found" words: never wrong on 270 pages
    "not-found-title-long": "high",
    "not-found-heading": "high",
    "error-404-heading": "high",
    "not-found-short": "high",
    "not-found-text": "high",
    "password-form": "medium",
    "redirect-login": "medium",
    "redirect-consent": "medium",
    "redirect-error": "medium",
    "redirect-home": "low",  # an invented address sent home: most often the site's real home page
    "too-little-text": "low",  # high when "the response is empty" or under SURE_EMPTY_TEXT chars
    "lost-slug": "low",
    "main-empty": "low",
    "frame-only": "low",
    "not-rendered": "low",
    "search-lost": "low",
}
_CONFIDENCE_RANK = {"high": 2, "medium": 1, "low": 0}

@dataclass
class Signal:
    id: str
    category: str
    detail: str
    vendor: Optional[str] = None


@dataclass
class PageResult:
    verdict: str  # one of VERDICTS
    reason: str
    signals: List[Signal] = field(default_factory=list)
    vendor: Optional[str] = None
    title: str = ""
    text_length: int = 0
    action: str = ""  # one of ACTIONS, set by check_page
    confidence: str = ""  # "high", "medium" or "low", set by check_page
    retry_after: Optional[float] = None  # seconds, from the Retry-After response header
    content_kind: str = ""  # html, document, data, compressed, binary or empty; set by check_page
    canonical_url: Optional[str] = None  # href of the first <link rel="canonical">
    meta_refresh: Optional[str] = None  # where a <meta http-equiv="refresh"> sends the browser
    script_count: int = 0  # <script> elements on the page (0 when the body was not read as HTML)
    expected: Optional[bool] = None  # with expect=: whether the page holds what the caller said it must

    @property
    def ok(self) -> bool:
        return self.verdict == "ok"

    def to_dict(self) -> dict:
        out = {
            "ok": self.ok,
            "verdict": self.verdict,
            "reason": self.reason,
            "vendor": self.vendor,
            "title": self.title,
            "text_length": self.text_length,
            "signals": [s.__dict__ for s in self.signals],
            "action": self.action,
            "confidence": self.confidence,
            "retry_after": self.retry_after,
            "content_kind": self.content_kind,
            "canonical_url": self.canonical_url,
            "meta_refresh": self.meta_refresh,
            "script_count": self.script_count,
        }
        if self.expected is not None:  # only with expect=: results without it keep the keys of earlier versions
            out["expected"] = self.expected
        return out

    def _length_at_least(self) -> int:
        """text_length, or the part of it already measured when the rest waits to be read (always more than any
        threshold check_page compares it with)."""
        return self.__dict__.get("_text_length", 0)

    def __getstate__(self) -> dict:
        # A copy or a pickle carries the measured length and count, not the functions that measure them.
        self.text_length
        self.script_count
        return self.__dict__


def _get_text_length(self: PageResult) -> int:
    """On a long page check_page reads the text only as far as its checks need: the rest is measured on first read."""
    count = self.__dict__.pop("_count_text", None)
    if count is not None:
        self._text_length = count()
    return self._text_length


def _set_text_length(self: PageResult, value: int) -> None:
    """A length set by hand replaces the one waiting to be measured."""
    self.__dict__.pop("_count_text", None)
    self._text_length = value


def _get_script_count(self: PageResult) -> int:
    """On a long page check_page reads the markup only as far as its checks need: the rest is counted on first read."""
    count = self.__dict__.pop("_count_scripts", None)
    if count is not None:
        self._script_count = count()
    return self._script_count


def _set_script_count(self: PageResult, value: int) -> None:
    """A count set by hand replaces the one waiting to be made."""
    self.__dict__.pop("_count_scripts", None)
    self._script_count = value


# Properties over the dataclass fields: construction, equality, repr and to_dict() see the exact values as before.
PageResult.text_length = property(_get_text_length, _set_text_length)
PageResult.script_count = property(_get_script_count, _set_script_count)


class _Page:
    """The page roughly as a browser shows it: the title, the visible text, a few counts."""

    def __init__(self, raw: str, cap: Optional[int] = None) -> None:
        """cap: stop reading the visible text once it is longer than this (text_floor, cut); None reads it all. The
        first pass (comments, script/style content and hidden parts out) then also runs only as far as the text needs;
        everything that needs the whole page (shown, markup, scripts, text) finishes it on first use."""
        self.raw, self._out, self._hidden, self._used = raw, [], [], 0  # _used: hidden parts already in _shown
        self._pos, self._title, self._depth, self._first, self._scripts = 0, None, 0, 0, 0  # _pos None: pass done
        self._done, self._shown, self._markup = 0, "", None  # _done: pieces of _out already in _shown
        if cap is None:
            self._read(len(raw) + 1)
            self._extend()
            self._text, self.cut = _visible(self._shown), len(self._shown)
        else:
            self._read(_FIRST_READ)
            self._extend()
            more = self._more if self._pos is not None else None
            self._text, self.cut = _visible_upto(self._shown, cap, more)
        # partial: the text was read only up to cut (the first pass may have stopped too: cut is then inside _shown)
        self.partial = self.cut < len(self._shown)
        if self._title is None and self._pos is not None:
            self._read_all()  # no <title> yet: the first one may come later in the page
        self.title = _squash(unescape(self._title or ""))
        self.text_floor = len(self._text)  # the exact length when not partial, else a lower bound above cap

    def _read(self, until: int) -> None:
        """Run the first pass from where it stopped until it has read past raw position `until` or the page ended:
        the page as pieces in _out (markup), hidden parts in _hidden, the first title, the scripts counted."""
        raw, out, hidden = self.raw, self._out, self._hidden
        pos, n, title, depth, first, scripts = self._pos, len(raw), self._title, self._depth, self._first, self._scripts
        search, append = _OPEN.search, out.append  # local names: this loop runs hundreds of times a page
        while True:
            if pos >= until:
                break
            m = search(raw, pos)
            if not m:
                out.append(raw[pos:])
                if depth:
                    hidden.append((first, len(out)))
                pos = None
                break
            start, end = m.span()
            append(raw[pos:start])
            pos = end
            kind = m.lastgroup  # "skip" for noscript/template, "raw" for a raw element, None for a comment
            if kind == "skip":
                if not m.group("end"):
                    if not depth:
                        first = len(out)
                    depth += 1
                    append(m.group(0))
                else:
                    append(m.group(0))
                    if depth:
                        depth -= 1
                        if not depth:
                            hidden.append((first, len(out)))
                continue
            if kind is None:  # a comment, matched to its end
                continue
            tag = m.group("raw").lower()
            if tag == "script" and raw.startswith("</script>", pos):  # an external script: its end comes right away
                stop, pos = pos, pos + 9
            else:
                e = _CLOSE[tag].search(raw, pos)
                if e:
                    stop, pos = e.span()
                else:
                    stop = pos = n
            if tag == "script":
                scripts += 1
                append(m.group(0) + "</script>")
                continue
            body = raw[end:stop]
            append(m.group(0))
            if tag == "title" and title is None:
                title = body
                append(" ")
            elif tag in ("iframe", "noembed", "noframes"):
                # A fallback a browser of today never shows: the frame shows its own page, embeds and frames work.
                append(" ")
            elif tag != "style":
                # Shown as written, tags included: escaped here so the tag passes below leave it alone.
                if tag != "textarea" and tag != "title":  # raw text: its "&amp;" stays "&amp;"
                    body = body.replace("&", "&amp;")
                append(body.replace("<", "&lt;"))
            append(f"</{tag}>")
        self._pos, self._title, self._depth, self._first, self._scripts = pos, title, depth, first, scripts

    def _extend(self) -> None:
        """Add to _shown the pieces of _out that are final: all of them, except a hidden part still open."""
        out, hidden = self._out, self._hidden
        limit = self._first if self._depth and self._pos is not None else len(out)
        if self._done == 0 and self._pos is None and not hidden:
            # The whole page in one go and no hidden part: markup and shown are the same string.
            self._markup = self._shown = "".join(out)
            self._done = limit
            return
        parts, prev = [], self._done
        for a, b in hidden[self._used:]:
            parts.extend(out[prev:a])  # joined once at the end: no copy per piece
            # A hidden part still breaks the line if it holds a block tag.
            parts.append(" " if _BLOCK_TAG.search("".join(out[a:b])) else "")
            prev = b
        self._used = len(hidden)
        parts.extend(out[prev:limit])
        self._done = limit
        self._shown += "".join(parts)

    def _shed(self, at: int) -> None:
        """Keep only what finishing the pass and the text still needs (shown, scripts, text stay exact): a result whose
        text_length or script_count waits to be read holds this reader, and 10,000 of them held 6.9 GB of pages. Drops
        the markup, the pieces already in _shown (their places kept: hidden parts are counted by place), _shown before
        `at` (shown then starts there) and the page up to where the first pass stopped (all of it once the pass is done;
        positions only matter within the rest, and nothing is matched backwards). markup, head() and text are not
        exact after this; shown (from `at`) and scripts are."""
        self._markup = None
        done = self._done
        self._out[:done] = [""] * done
        self._shown, self.cut = self._shown[at:], max(self.cut - at, 0)
        if self._pos is None:
            self.raw = ""
        elif self._pos:
            self.raw, self._pos = self.raw[self._pos:], 0

    def _more(self) -> tuple:
        """Read on (a step of _FIRST_READ, a quarter more on long pages: _shown is copied at each step, so not too
        many): (the longer _shown, this function again or None when the page ended)."""
        self._read(self._pos + max(self._pos // 4, _FIRST_READ))
        self._extend()
        return self._shown, (self._more if self._pos is not None else None)

    def _read_all(self) -> None:
        """Run the first pass to the end of the page."""
        if self._pos is not None:
            self._read(len(self.raw) + 1)
            self._extend()

    @property
    def shown(self) -> str:
        """The markup a browser lays out: no comments, no script/style content, no hidden parts (the whole page)."""
        if self._pos is not None:
            self._read_all()
        return self._shown

    @property
    def scripts(self) -> int:
        """The <script> elements of the whole page."""
        if self._pos is not None:
            self._read_all()
        return self._scripts

    @property
    def any_script(self) -> bool:
        """At least one <script>: exact as soon as the part read holds one, without reading the rest."""
        return bool(self._scripts or self.scripts)

    @property
    def text(self) -> str:
        """The visible text; a page read only up to `cut` is read to its end here (same text as reading it at once)."""
        if self.cut < len(self.shown):
            self._text, self.cut = _joined(self._text, _visible(self._shown[self.cut:])), len(self._shown)
        return self._text

    @property
    def markup(self) -> str:
        """The page without comments and without script/style content (hidden parts kept)."""
        if self._markup is None:
            self._read_all()
            self._markup = "".join(self._out)
        return self._markup

    def head(self) -> str:
        """The markup before its first "<body" (or "<BODY" when there is no "<body"), all of it when neither; only
        as much of the markup is joined (and read, on a page read only partly) as finding that takes."""
        if self._markup is None:
            out, upto, partial = self._out, 64, self._pos is not None
            while upto < len(out) or partial:  # a page read partly: all of what was read is a start too
                start = "".join(out[:upto])
                at = start.find("<body")  # found in a start of the markup: the first one in all of it
                if at >= 0:
                    return start[:at]
                if upto >= len(out):
                    break
                upto *= 4
        markup = self.markup
        at = markup.find("<body")
        if at < 0:
            at = markup.find("<BODY")
        return markup[:at] if at >= 0 else markup

    @property
    def headings(self) -> List[str]:
        """The text of the page's first <h1> and <h2> headings (short ones: a heading is a line, not a paragraph).
        Found with plain string search, and only a bounded number is looked at: cheap on any page."""
        found: List[str] = []
        shown, tries = self.shown, 0
        for mark in ("<h", "<H"):
            at = shown.find(mark)
            while at >= 0 and tries < 400 and len(found) < 40:
                if shown[at + 2:at + 3] in ("1", "2") and shown[at + 3:at + 4] in ("\t", "\n", "\r", "\f", " ", "/", ">"):
                    tries += 1
                    piece = shown[at:at + 700]
                    if ("<svg" in piece or "<SVG" in piece) and not _HEADING_END.search(piece):
                        # An inline icon is not text: measured without it, the heading may still be a short line.
                        piece = _SVG.sub(_hide, shown[at:at + 20000])[:700]
                    opened = _HEADING_OPEN.match(piece)
                    start, end = (opened.end() - 1 if opened else -1), _HEADING_END.search(piece)
                    if 0 < start and end and start < end.start():
                        inner = piece[start + 1:end.start()]
                        # No "<": the three tag passes change nothing, only entities and spaces are left.
                        text = _visible(inner) if "<" in inner else _squash(unescape(inner))
                        if 0 < len(text) <= 120:
                            found.append(text)
                at = shown.find(mark, at + 2)
        return found

    @property
    def main_area(self) -> Optional[tuple]:
        """(characters of visible text, links, typing fields) inside <main>, plus the characters of visible text
        outside <main> and outside the page's header, menus and footer; None when the page has no <main>.
        From the first <main> to the last </main> (or the end of the page): a second <main> counts too."""
        found = self._main()
        if not found:
            return None
        area, rest = found
        return len(_visible(area)), _main_links(area), _main_fields(area), len(_visible(_unframed(rest)))

    def _main(self) -> Optional[tuple]:
        """(the markup inside <main>, the markup around it) as main_area reads them; None when there is no <main>."""
        start = _MAIN_OPEN.search(self.shown)
        if not start:
            return None
        end = None
        for end in _MAIN_CLOSE.finditer(self.shown, start.end()):
            pass
        stop = end.start() if end else len(self.shown)
        rest = self.shown[:start.start()] + " " + self.shown[end.end() if end else len(self.shown):]
        return self.shown[start.end():stop], rest

    def main_empty(self, min_text: int, tlen: int) -> Optional[int]:
        """main_area's test in check_page, cheapest part first and stopping at the first failed one: the characters
        of text inside an empty-looking <main> when the test holds, else None. Same answer as testing main_area,
        except a <main> that says the search found nothing: that page answered."""
        found = self._main()
        if not found:
            return None
        area, rest = found
        # The text read only until it is too long to pass (_visible_upto: the exact length below the cap + 1).
        inside = len(_visible_upto(area, min_text - 1 if type(min_text) is int else float("inf"))[0])
        if not (inside < min_text and tlen - inside >= min_text) or _main_links(area) or _main_fields(area):
            return None
        if len(_visible_upto(_unframed(rest), SIDE_TEXT - 1)[0]) >= SIDE_TEXT or (inside and _NO_RESULTS.search(_visible(area))):
            return None
        return inside

    def frame_only(self, tlen: int) -> Optional[int]:
        """The characters of text outside the page's header, menus and footer when that is (almost) nothing and the
        frame itself is mostly link and button labels (a menu, not a page told in its header), else None."""
        if not _FRAME_OPEN.search(self.shown):
            return None
        unframed = _unframed(self.shown)
        if "#" in unframed:  # "skip to content" links before the header are part of the frame too
            unframed = _JUMP_LINK.sub(" ", unframed)
        outside = len(_visible_upto(unframed, FRAME_ONLY_TEXT - 1)[0])  # exact below the threshold, read no further
        if outside >= FRAME_ONLY_TEXT:
            return None
        return outside if 2 * len(_visible(_LABELS.sub(" ", self.shown))) < tlen else None

    @property
    def password_inputs(self) -> int:
        found = 0
        for tag in _INPUT_TAG.finditer(self.markup):
            if not tag.group(0).endswith(">"):  # cut off by the end of the page: a browser drops it
                continue
            if "password" not in tag.group(1).lower():  # no such type without the word: no attribute parsing
                continue
            attrs = {m.group(1).lower(): (m.group(2) or "").strip("\"'") for m in _ATTR.finditer(tag.group(1))}
            found += attrs.get("type", "").lower() == "password"
        return found

    @property
    def mount_point(self) -> bool:
        return bool(_MOUNT.search(self.markup))

    @property
    def not_rendered(self) -> bool:
        """Positive sign that the content never arrived: an empty mount point, a "loading" note, a {{placeholder}},
        or (almost) no text outside the page's header, menus and footer."""
        return bool(_EMPTY_MOUNT.search(self.markup) or _NOT_RENDERED.search(self.text)
                    or len(_visible(_unframed(self.shown))) < SHELL_FRAME_TEXT)

    @property
    def text_outside_forms(self) -> int:
        """Characters of visible text outside the page's <form> elements: the page's own content beside a login box.
        A form wrapped around the whole page (header, menus, main...; ASP.NET's __VIEWSTATE) is the page, not a box."""
        return len(_visible(_FORM.sub(_form_box, self.shown)))


def _main_links(area: str) -> int:
    """Links inside <main>; a menu inside <main> is still the site's frame: its links are not content."""
    return sum("href" in tag.group(1).lower() for tag in _LINK_TAG.finditer(_unframed(area)))


def _main_fields(area: str) -> int:
    """Typing fields inside <main>; a disabled field waits for its scripts too: it does not count."""
    fields = 0
    for tag in _INPUT_TAG.finditer(area):
        attrs = {m.group(1).lower(): (m.group(2) or "").strip("\"'") for m in _ATTR.finditer(tag.group(1))}
        fields += attrs.get("type", "").lower() not in _NOT_FIELD and "disabled" not in attrs
    return fields


def _visible(markup: str) -> str:
    return _squash(unescape(_ANY_TAG.sub("", _BLOCK_TAG.sub(" ", _SVG.sub(_hide, markup)))))


# Reading a long page's text in slices. A slice ends just before an opening <div> tag that nothing before it
# reaches into (_open_at_end false at every pass): then each pass (svg, block tags, other tags, entities) finds the
# same matches in the slices as in the whole, the tag becomes the space that starts the next slice's text (so no
# entity or word runs across the cut, and _squash works word by word), and the whole text is the slices' texts joined
# by one space (_joined). The <svg> pass also stops at a <div>, so an <svg> left open never runs across a cut.
_SLICE = 16384  # characters of markup per slice
# Characters of the raw page the first pass reads before the text is first looked at (and per step after that).
# Exact for any value: a slice is read only once the markup holds its cut, so slices never depend on how far it got.
_FIRST_READ = 65536


def _next_cut(shown: str, at: int) -> int:
    """Where the first "<div" tag (lowercase, as nearly every page writes it) starts from `at` on, or -1. A plain
    string search: several times cheaper than a pattern stopping at every other "<"."""
    at = shown.find("<div", at)
    while at >= 0:
        after = shown[at + 4:at + 5]
        if after and after in "\t\n\r\f />":
            return at
        at = shown.find("<div", at + 4)
    return -1


def _open_at_end(s: str) -> bool:
    """True when a tag might still be open at the end of s: a "<" after the last ">", or that ">" inside a quoted
    attribute value (the last quote before it follows an "="). Errs on the side of True."""
    end = s.rfind(">")
    if s.find("<", end + 1) >= 0:
        return True
    for q in ('"', "'"):
        i = s.rfind(q, 0, end) - 1 if end > 0 else -2
        while i >= 0 and s[i] in "\t\n\r\f ":
            i -= 1
        if i >= 0 and s[i] == "=":
            return True
    return False


def _joined(text: str, more: str) -> str:
    """The text of two slices read one after the other (the second starts with a space, squashed away at its ends)."""
    return f"{text} {more}" if text and more else text or more


def _visible_upto(shown: str, cap: int, more=None) -> tuple:
    """(text, cut): the visible text of shown[:cut], read slice by slice until it is longer than cap or the page ends
    (cut == len(shown)); the same text _visible(shown) starts with, and all of it when the page ended.
    A pass that may not end its input at a cut keeps it and goes on with the next slice: no work is done twice.
    more: shown is only the start of the markup; more() returns (a longer start, the next more or None at the end).
    A slice is read only once its cut lies inside what is there (a cut found in a start is the first in the whole)."""
    n, at, prev, size = len(shown), 0, 0, -1
    texts: List[str] = []  # the slices' texts that are not empty; size = their length joined by spaces
    held0 = held1 = held2 = ""  # input waiting for the svg, block-tag and other-tag passes
    while prev < n or more is not None:
        end = _next_cut(shown, prev + _SLICE) if prev + _SLICE < n else -1
        if end < 0 and more is not None:
            shown, more = more()
            n = len(shown)
            continue
        cut = end >= 0
        if not cut:
            end = n
        s = held0 + shown[prev:end] if held0 or prev else shown[:end]
        prev, held0 = end, ""
        if cut and s.find("<", s.rfind(">") + 1) >= 0:  # the <svg> pass ignores quotes: only this half of _open_at_end
            held0 = s
            continue
        s = held1 + _SVG.sub(_hide, s)
        held1 = ""
        if cut and _open_at_end(s):
            held1 = s
            continue
        s = held2 + _BLOCK_TAG.sub(" ", s)
        held2 = ""
        if cut and _open_at_end(s):
            held2 = s
            continue
        at, piece = end, _squash(unescape(_ANY_TAG.sub("", s)))
        if piece:
            texts.append(piece)
            size += len(piece) + 1
            if size > cap:
                break
    return " ".join(texts), at


def _unframed(markup: str) -> str:
    """The markup without its <header>, <nav> and <footer> elements (one that never closes is kept: no end to cut to;
    a nested one of the same name closes inside it). The header and footer of an <article> are its own, not the site's."""
    parts, pos, at, never = [], 0, 0, set()
    articles = _article_spans(markup) if "<article" in markup or "<ARTICLE" in markup else ()
    while True:
        m = _FRAME_OPEN.search(markup, at)
        if not m:
            break
        tag = m.group(1).lower()
        if tag in never or (tag != "nav" and any(a < m.start() < b for a, b in articles)):
            at = m.end()
            continue
        e = _close_of(markup, tag, m.end())
        if not e:
            never.add(tag)  # no end further on either: no rescanning the page for each later one
            at = m.end()
            continue
        parts.append(markup[pos:m.start()])
        parts.append(" ")
        pos = at = e
    parts.append(markup[pos:])
    return "".join(parts)


def _close_of(markup: str, tag: str, at: int) -> Optional[int]:
    """Where the element opened just before `at` ends, counting nested elements of the same name; None if never."""
    depth, close = 1, _FRAME_CLOSE[tag]
    while True:
        e = close.search(markup, at)
        if not e:
            return None
        depth += sum(1 for o in _FRAME_OPEN.finditer(markup, at, e.start()) if o.group(1).lower() == tag) - 1
        if depth <= 0:
            return e.end()
        at = e.end()


def _article_spans(markup: str) -> List[tuple]:
    """(start, end) of each <article> element (one that never closes runs to the end of the page)."""
    spans, at = [], 0
    while True:
        m = _ARTICLE_OPEN.search(markup, at)
        if not m:
            return spans
        e = _ARTICLE_CLOSE.search(markup, m.end())
        spans.append((m.start(), e.end() if e else len(markup)))
        at = e.end() if e else len(markup)


def _unrendered(reader: "_Page", tlen: int) -> str:
    """What shows that the app's content never arrived on a page with enough text: a loading note on a short page
    under many scripts; "" if nothing. (Unfilled {{a.b}} templates: a real 2,988-character home page kept four of them
    in a widget; two of them with under TEMPLATE_LEFT_TEXT characters of other text are most of what a page shows.) Under a pile
    of scripts (SHELL_SCRIPTS) the note counts on a page a little longer; a bundled app has one or two scripts, so its
    mount point counts instead. Rows of dot placeholders count too."""
    if ((tlen < 600 and reader.scripts >= (4 if tlen < 300 else 10)) or (tlen < 800 and reader.scripts >= SHELL_SCRIPTS)
            or (tlen < 500 and reader.mount_point)):  # a bundled app: one or two scripts and its mount point
        m = _LOADING.search(reader.text)
        if m:
            return f'loading note "{m.group(0)}"'
    if tlen < 3000 and reader.scripts >= FRAME_SCRIPTS and "......" in reader.text and _DOT_ROWS.search(reader.text):
        return "rows of dot placeholders"
    if tlen < MAIN_PAGE_TEXT and reader.scripts >= FRAME_SCRIPTS and "{{" in reader.text:
        # The 500-character cap counts the text left once the placeholders are taken out: a page made mostly of
        # unfilled placeholders is no longer saved by their own length (one under 500 characters is unchanged).
        found = _TEMPLATE.findall(reader.text)
        if len(found) >= 2 and tlen - sum(map(len, found)) < TEMPLATE_LEFT_TEXT:
            return "unfilled {{template}} placeholders"
    return ""


def _form_box(m: "re.Match") -> str:
    """A <form> cut out as a box, unless it wraps the page itself (it holds the page's landmarks or ASP.NET state)."""
    form = m.group(0)
    return form if _PAGE_LANDMARK.search(form) or "__VIEWSTATE" in form else " "


def _hide(m: "re.Match") -> str:
    # A hidden <svg> still breaks the line if it holds a block tag (a <title>, say). Searched in place (pos, endpos =
    # the same as searching the matched text): no copy of each <svg>.
    return " " if _BLOCK_TAG.search(m.string, m.start(), m.end()) else ""


def _squash(text: str) -> str:
    text = " ".join(text.split())  # = re.sub(r"\s+", " ", text).strip() (same whitespace set, checked), 3x faster
    if not text.isascii():
        # Quotes after the spaces: the text is some ten times shorter by now. A removed zero-width space can leave
        # two spaces side by side, so that (rare) case is squashed once more.
        # = _PLAIN_RX.sub with _PLAIN, as a chain of str.replace: no output holds another key, so the order is free.
        gap = "\u200b" in text
        for old, new in _PLAIN_ITEMS:
            if old in text:
                text = text.replace(old, new)
        if gap:
            text = " ".join(text.split())
        if "‌" in text or "‍" in text or "﻿" in text or "⁠" in text:
            # A zero-width joiner alone between spaces (a skeleton loader's "&zwnj;") shows nothing; inside a word
            # (Persian, Indic scripts) it stays.
            text = " ".join(w for w in text.split() if w.strip("‌‍﻿⁠"))
    return text


# Names a server or a page may give for its character set, read the way browsers read them (the WHATWG encoding
# standard): "iso-8859-1" really means Windows-1252, "gb2312" means GBK, and so on.
_CHARSET_ALIAS = {
    "iso-8859-1": "cp1252", "iso8859-1": "cp1252", "latin1": "cp1252", "latin-1": "cp1252", "ascii": "cp1252",
    "us-ascii": "cp1252", "iso-8859-9": "cp1254", "iso-8859-11": "cp874", "tis-620": "cp874", "windows-874": "cp874",
    "gb2312": "gbk", "gb_2312-80": "gbk", "x-gbk": "gbk", "shift_jis": "cp932", "shift-jis": "cp932", "sjis": "cp932",
    "x-sjis": "cp932", "windows-31j": "cp932", "euc-kr": "cp949", "ks_c_5601-1987": "cp949", "x-euc-jp": "euc_jp",
}
_CHARSET_IN_TYPE = re.compile(r"""charset\s*=\s*["']?([\w.:-]+)""", re.I)
_META_CHARSET = re.compile(rb"""<meta[^>]+charset=["']?([\w-]+)""", re.I)


def decode_html(data: bytes, charset: Optional[str] = None) -> str:
    """Turn the bytes of a page into text: gunzip if needed, then BOM, the declared character set, UTF-8, cp1252.

    charset: what the server said (the `charset=` of its Content-Type header, or the whole header value). It comes
    before the page's own <meta charset>, as in a browser. Bytes that are valid UTF-8 are read as UTF-8 whatever was
    declared: servers and templates often announce a legacy character set they no longer use."""
    return _decode(data, charset)[0]


def _decode(data: bytes, charset: Optional[str] = None) -> tuple:
    """decode_html's work: (the text, the bytes when they are exactly its UTF-8 encoding, else None)."""
    if data[:2] == b"\x1f\x8b":
        try:
            data = gzip.decompress(data)
        except (OSError, EOFError, zlib.error):  # a gzip header over broken data raises zlib.error, not OSError
            pass
    elif data[:1] == b"\x78" and len(data) > 2 and (data[0] * 256 + data[1]) % 31 == 0:  # zlib ("deflate") header
        try:
            data = zlib.decompress(data)
        except zlib.error:
            pass
    if data[:3] == b"\xef\xbb\xbf":
        return data[3:].decode("utf-8", errors="replace"), None
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace"), None
    # Valid UTF-8 is read as UTF-8 whatever was declared (below), so the declaration is only looked for when it is not.
    try:
        return data.decode("utf-8"), data  # strict UTF-8 has one encoding per text: encoding it again gives data
    except UnicodeDecodeError:
        pass
    declared = None
    if charset and isinstance(charset, str):
        m = _CHARSET_IN_TYPE.search(charset)
        declared = m.group(1) if m else (charset.strip() if "/" not in charset and ";" not in charset else None)
    if not declared:
        m = _META_CHARSET.search(data[:4096])
        declared = m.group(1).decode("ascii") if m else None
    if declared:
        declared = declared.strip().lower()
        declared = _CHARSET_ALIAS.get(declared, declared)
        if declared in ("utf-8", "utf8"):
            return data.decode("utf-8", errors="replace"), None
    if declared:
        try:
            return data.decode(declared, errors="replace"), None
        except (LookupError, ValueError):
            pass
    return data.decode("cp1252", errors="replace"), None


def _looks_binary(text: str) -> bool:
    head = text[:4096]
    if not head:
        return False
    # By share, not by presence: a real page can carry a stray NUL or a broken character.
    return len(_BAD_CHAR.findall(head)) / len(head) > 0.05


def _is_document(text: str) -> bool:
    """A PDF or an office file (Word, Excel, OpenDocument) by its own first bytes: the file asked for, not a block.
    Only the magic bytes count, never the Content-Type: a proxy can label a block page application/pdf."""
    if len(text) < 128:
        return False
    if text.startswith("%PDF-"):
        return True
    return text.startswith("PK\x03\x04") and ("[Content_Types].xml" in text[:1024]
                                               or "mimetypeapplication/vnd.oasis" in text[:1024])


def _is_data(text: str, content_type: str) -> bool:
    """A JSON or XML answer, not an HTML page: valid JSON, or an XML body sent or declared as such."""
    body = text.strip()
    if body[:1] in ("{", "["):
        try:
            json.loads(body)
            return True
        except (ValueError, RecursionError):  # JSON nested too deep for the parser counts as not valid
            return False
    low = body[:2048].lower()
    if "<html" in low or "<body" in low or "<head" in low:
        return False
    ctype = content_type.lower()
    # Plain text is not trusted: sites answered "OK" or a two-line notice in place of their home page.
    return low.startswith("<") and ("xml" in ctype and "xhtml" not in ctype or low.startswith("<?xml"))


def _needed_words(pattern: str) -> Optional[tuple]:
    """(words, leading): lowercase ASCII words of which a match must contain at least one, and whether every match
    starts with one of them. None if no word of 3+ characters can be told.

    Searching a whole page case-insensitively is slow in Python (about 10 ns a character per rule); a plain search
    for a lowercase word in the lowercased bytes is about 50 times faster. A rule whose words are all missing is
    skipped, and a rule whose matches start with a word is searched from the first place a word appears: same
    result, a fraction of the work."""
    try:
        try:
            from re import _parser as sre  # Python 3.11+
        except ImportError:  # pragma: no cover
            import sre_parse as sre  # type: ignore
        tree = sre.parse(pattern, re.I)
    except Exception:  # pragma: no cover - any parser change just turns the shortcut off
        return None

    def literal(op, av) -> bool:
        return op == sre.LITERAL and av < 128

    def best(seq, at_start: bool):
        found, cur, leading = [], [b""], at_start
        for op, av in list(seq) + [(None, None)]:  # the sentinel closes the last run
            if literal(op, av):
                cur = [c + bytes([av]).lower() for c in cur]
                continue
            if op == sre.BRANCH and len(cur) * len(av[1]) <= 16:
                leads = []
                for branch in av[1]:
                    lead = b""
                    for op2, av2 in branch:
                        if not literal(op2, av2):
                            break
                        lead += bytes([av2]).lower()
                    leads.append(lead)
                cur = [c + lead for c in cur for lead in leads]
            if min(map(len, cur)) >= 3:
                found.append((min(map(len, cur)), cur, leading))
            cur, leading = [b""], False
        return max(found, key=lambda f: f[0])[1:] if found else None

    items = list(tree)
    if len(items) == 1 and items[0][0] == sre.BRANCH:
        per_branch = [best(branch, True) for branch in items[0][1][1]]
        if None in per_branch:
            return None
        return [w for words, _ in per_branch for w in words], all(lead for _, lead in per_branch)
    return best(items, True)


def _common_part(words) -> bytes:
    """The longest piece (6+ bytes) every word holds, b"" if none: a page without it holds none of the words."""
    first = words[0]
    for size in range(len(first), 5, -1):
        for at in range(len(first) - size + 1):
            part = first[at:at + size]
            if all(part in w for w in words):
                return part
    return b""


def _find(low: bytes, word: bytes, seen: dict) -> int:
    if word not in seen:
        seen[word] = low.find(word)
    return seen[word]


# re.I also matches these against k, s and i: a page holding one gets no shortcut.
_ODD_CHARS = ("\u212a", "\u017f", "\u0130", "\u0131")

def _read_rules(path) -> list:
    """Read a signatures JSON file (a list, or an object with a 'signatures' list); the bundled one when path is empty."""
    if path:
        with open(path, encoding="utf-8") as f:
            try:
                raw = json.load(f)
            except json.JSONDecodeError as e:
                raise ValueError(f"{path}: not valid JSON ({e})") from None
            except RecursionError:
                raise ValueError(f"{path}: not valid JSON (nested too deep)") from None
    else:
        raw = json.loads(resources.files("falseok").joinpath("signatures.json").read_text("utf-8"))
    sigs = raw.get("signatures") if isinstance(raw, dict) else raw
    if not isinstance(sigs, list):
        raise ValueError("signatures: expected a list, or an object with a 'signatures' list")
    return sigs


def _check_rule(s, n: int, default_id: str) -> None:
    """Validate rule number n (from 0) and add its compiled parts in place; raises ValueError naming the rule."""
    where = f"signature #{n + 1} ({s.get('id', 'no id') if isinstance(s, dict) else s!r})"
    if not isinstance(s, dict) or not isinstance(s.get("pattern"), str) or not s["pattern"]:
        raise ValueError(f"{where}: needs a non-empty 'pattern'")
    if s.get("category") not in PRIORITY:
        raise ValueError(f"{where}: 'category' must be one of {', '.join(PRIORITY)}")
    if s.get("in", "text") not in ("title", "text", "html", "header", "heading"):
        raise ValueError(f"{where}: 'in' must be title, text, html, header or heading")
    if s.get("in") == "header":
        if not isinstance(s.get("header"), str) or not s["header"].strip():
            raise ValueError(f"{where}: a header rule needs 'header', the name of the response header to look at")
        s["_header"] = s["header"].strip().lower()
    try:
        s["_rx"] = re.compile(s["pattern"] if s.get("regex") else re.escape(s["pattern"]), re.I)
        s["_needs"] = _needed_words(s["_rx"].pattern)
        s["_words"] = tuple(w.decode("ascii") for w in s["_needs"][0]) if s["_needs"] else ()
        s["_gate"] = _common_part(s["_needs"][0]) if s["_needs"] and len(s["_needs"][0]) > 1 else b""
    except re.error as e:
        raise ValueError(f"{where}: bad regex ({e})") from None
    s.setdefault("id", default_id)


def _names(values, option: str = "names") -> set:
    """A set of names from an iterable, or from one plain string (taken as a single name, not as its letters).
    Not iterable, or with members that cannot be hashed: TypeError naming the option."""
    if isinstance(values, str):
        return {values}
    try:
        return set(values)
    except TypeError:
        raise TypeError(f"{option} must be a string or a list of strings") from None


def load_signatures(path: Optional[str] = None, extra_signatures=None, disable_ids=None) -> List[dict]:
    """Load the signature list (the bundled one, or your own JSON file). Raises ValueError on a bad file or rule.

    extra_signatures: more rules on top, as a list of rule dicts or the path of a JSON file, in the format of
        signatures.json. They are checked like the base list and added after it; an extra rule with the id of a base
        rule replaces that rule in its place. Your dicts are copied, never changed.
    disable_ids: ids of rules to leave out of the list.
    Load once and pass the result to every check_page call as signatures=: the rules are compiled here, once.
    """
    sigs = _read_rules(path)
    for n, s in enumerate(sigs):
        _check_rule(s, n, f"rule-{n + 1}")
    if extra_signatures is not None:
        extra = _read_rules(extra_signatures) if isinstance(extra_signatures, (str, os.PathLike)) else extra_signatures
        if not isinstance(extra, list):
            raise ValueError("signatures: expected a list, or an object with a 'signatures' list")
        at = {s["id"]: i for i, s in enumerate(sigs)}
        for n, s in enumerate(extra):
            s = dict(s) if isinstance(s, dict) else s
            _check_rule(s, n, f"extra-{n + 1}")
            if s["id"] in at:
                sigs[at[s["id"]]] = s
            else:
                at[s["id"]] = len(sigs)
                sigs.append(s)
    if disable_ids is not None:
        off = _names(disable_ids, "disable_ids")
        sigs = [s for s in sigs if s["id"] not in off]
    return sigs


def _check_options(min_text, signatures, disable_ids, allow_categories) -> None:
    """Turn what used to crash inside check_page (wrong-typed options) into a TypeError naming the option, and nothing
    else: whatever 0.5 accepted stays accepted with the same result. min_text: anything that compares with a number
    (int, float, bool, NaN, infinite, Decimal, Fraction). disable_ids, allow_categories: None, one string, or any
    iterable of hashable names (list, tuple, set, dict and its views, generator, bytes). signatures: None, or the list
    (or tuple) of loaded rules; an empty collection of any kind still means "no rules"."""
    try:
        min_text <= 0
        0 < min_text
    except Exception:
        raise TypeError("min_text must be a number") from None
    if signatures is not None:
        if isinstance(signatures, (str, bytes, bytearray, dict, set, frozenset)):
            ok = not signatures  # only an empty one ran in 0.5 (it means no rules); a full one crashed
        elif isinstance(signatures, (list, tuple)):
            ok = all(isinstance(r, dict) for r in signatures)
        else:
            try:
                iter(signatures)
                ok = True
            except TypeError:
                ok = False
        if not ok:
            raise TypeError("signatures must be a list of rules")
    for name, value in (("disable_ids", disable_ids), ("allow_categories", allow_categories)):
        if value is None or isinstance(value, str):
            continue
        try:
            if iter(value) is value:  # a generator or other one-shot iterator: _names reads it, once, later
                continue
            set(value)
        except TypeError:
            raise TypeError(f"{name} must be a string or a list of strings") from None


def _allowed(allow_categories) -> set:
    """The categories a caller accepts, checked against PRIORITY; ValueError names the valid ones."""
    cats = _names(allow_categories, "allow_categories")
    bad = sorted(repr(c) for c in cats if c not in PRIORITY)
    if bad:
        raise ValueError(f"unknown category {', '.join(bad)}: valid ones are {', '.join(PRIORITY)}")
    return cats


_DEFAULT: Optional[List[dict]] = None
_DEFAULT_CAP: Optional[int] = None  # _text_cap(_DEFAULT, 0), found once


class _Handover(threading.local):
    """Per thread: when `on`, check_page leaves its page reader in `reader` (private, for the site memory)."""
    on = False
    reader = None


_HANDOVER = _Handover()


def _status(status) -> Optional[int]:
    if status is None:
        return None
    # Lenient on purpose: some HTTP clients report 0 or a string for a failed request; a check must not crash on it.
    if isinstance(status, float) and status.is_integer():  # 404.0 reads as 404 (JavaScript cannot tell them apart)
        status = int(status)
    text = str(status).strip()
    if not text.isascii():  # only the digits 0-9 count: Arabic-Indic digits or superscripts are "not a number"
        return None
    try:
        code = int(text)
    except (TypeError, ValueError):
        return None
    return code if 100 <= code <= 599 else None


def _headers(headers) -> dict:
    """Response headers as {lowercase name: value}, from whatever the HTTP client gives: a mapping (requests, httpx,
    aiohttp), a list of (name, value) pairs, or the raw text ("Name: value" lines, as `curl -D` saves them; after
    redirects the last block counts). Repeated headers are joined with ", ". Anything unreadable is skipped."""
    if not headers:
        return {}
    if isinstance(headers, (bytes, bytearray)):
        headers = bytes(headers).decode("latin-1")
    out: dict = {}
    if isinstance(headers, str):
        pairs = []
        for line in headers.splitlines():
            if line[:5].upper() == "HTTP/":  # a status line: a new response starts here
                pairs = []
            elif ":" in line:
                pairs.append(line.split(":", 1))
    else:
        items = getattr(headers, "items", None)
        try:
            pairs = list(items() if callable(items) else headers)
        except TypeError:
            return {}
    for pair in pairs:
        try:
            name, value = pair
        except (TypeError, ValueError):
            continue
        if isinstance(name, bytes):
            name = name.decode("latin-1")
        if isinstance(value, bytes):
            value = value.decode("latin-1")
        if not isinstance(name, str) or value is None:
            continue
        name, value = name.strip().lower(), str(value).strip()
        out[name] = f"{out[name]}, {value}" if name in out else value
    return out


_IPVFUTURE = re.compile(r"v[a-fA-F0-9]+\.[a-zA-Z0-9\-._~!$&'()*+,;=:]+")


def _check_host(address: str) -> None:
    """ValueError for a host in square brackets that is not an IPv6 (or IPvFuture) address. Python does this check
    itself since 3.11.4 (and late 3.10 patch releases), with small differences between versions; done here too, by the
    strictest of those rules, so every Python (and the JavaScript package) reads an address the same way."""
    netloc = _stdlib_urlsplit(address).netloc
    if "[" not in netloc and "]" not in netloc:
        return
    rest = netloc.rpartition("@")[2]
    before, opened, bracketed = rest.partition("[")
    if not opened:
        raise ValueError("Invalid IPv6 URL")
    host, _, port = bracketed.partition("]")
    if before or (port and not port.startswith(":")):
        raise ValueError("Invalid IPv6 URL")
    if host[:1] == "v":
        if not _IPVFUTURE.fullmatch(host):
            raise ValueError("IPvFuture address is invalid")
    elif isinstance(ipaddress.ip_address(host), ipaddress.IPv4Address):
        raise ValueError("An IPv4 address cannot be in brackets")


def urlsplit(address: str):
    """urllib's urlsplit, with the bracketed-host check on every Python (_check_host)."""
    parts = _stdlib_urlsplit(address)
    if "[" in address or "]" in address:
        _check_host(address)
    return parts


def urljoin(base: str, address: str) -> str:
    """urllib's urljoin, with the bracketed-host check on every Python (_check_host)."""
    joined = _stdlib_urljoin(base, address)
    if "[" in base or "]" in base:
        _check_host(base)
    if "[" in address or "]" in address:
        _check_host(address)
    return joined


@lru_cache(maxsize=64)  # one page reads the same addresses in _address_signals and again in _ok_doubt (never changed)
def _parts(address: str) -> Optional[tuple]:
    """An address as (host without a leading "www.", lowercase path, query pairs, raw query, path as written);
    None if it cannot be read."""
    try:
        p = urlsplit(address)
        host = p.hostname or ""
        pairs = parse_qsl(p.query, keep_blank_values=True)
    except ValueError:
        return None
    if host.startswith("www."):
        host = host[4:]
    path = p.path or "/"
    return host, path.lower(), pairs, p.query, path


def _shown(parts: tuple, other: tuple) -> str:
    """An address as a signal shows it: path and query, with the host when the other address is on another host."""
    host = f"//{parts[0]}" if parts[0] != other[0] else ""
    return (host + parts[4] + (f"?{parts[3]}" if parts[3] else ""))[:80]


def _is_target(rule: tuple, parts: tuple) -> bool:
    """Whether an address (from _parts) is the wall or error page a _REDIRECT_TARGETS rule looks for."""
    sid, _, host_rx, path_rx = rule
    if path_rx.search(parts[1]) or (host_rx is not None and host_rx.match(parts[0])):
        return True
    return sid == "redirect-error" and any(k.lower() == "aspxerrorpath" for k, _ in parts[2])


def _term_kept(term: str, parts: tuple) -> bool:
    """Whether a search term still shows in an address (from _parts), moved into the path or into another query value:
    case ignored, url-encoding undone, spaces possibly turned into -, + or _."""
    term = " ".join(term.lower().split())
    if not term:
        return True
    where = [unquote(parts[4]).lower()] + [v.lower() for _, v in parts[2]]
    forms = {term, term.replace(" ", "-"), term.replace(" ", "+"), term.replace(" ", "_")}
    return any(f in w for f in forms for w in where)


def _canonical_url(markup: str, page: str) -> Optional[str]:
    """The canonical address a page names in its first <link rel="canonical"> (read against the page's own address),
    or None."""
    for tag in _LINK_REL.finditer(markup):
        if "canonical" not in tag.group(1).lower():  # stylesheets, icons...: no attribute parsing
            continue
        attrs = {m.group(1).lower(): (m.group(2) or "").strip("\"'") for m in _ATTR.finditer(tag.group(1))}
        if "canonical" not in attrs.get("rel", "").lower().split() or not attrs.get("href", "").strip():
            continue
        try:
            return urljoin(page, unescape(attrs["href"]).strip())
        except ValueError:
            return None  # only the first canonical link counts, as for search engines
    return None


def _meta_refresh(markup: str, page: str) -> Optional[str]:
    """The address the first <meta http-equiv="refresh"> sends to (read against the page's own address), or None when
    there is no such tag or it only reloads the page. Not used by any signal."""
    for tag in _META_TAG.finditer(markup):
        if "refresh" not in tag.group(1).lower():  # no refresh without the word: no attribute parsing
            continue
        attrs = {}
        for m in _ATTR.finditer(tag.group(1)):
            value = m.group(2) or ""
            attrs[m.group(1).lower()] = value[1:-1] if value[:1] in "\"'" else value
        if attrs.get("http-equiv", "").strip().lower() != "refresh":
            continue
        m = _REFRESH_URL.match(unescape(attrs.get("content", "")))
        target = m.group(2)
        if m.group(1) and m.group(1) in target:
            target = target[:target.index(m.group(1))]
        target = target.strip()
        if not target:
            return None
        try:
            return urljoin(page, target)
        except ValueError:
            return None
    return None


def _address_signals(url, final_url) -> List[Signal]:
    """Signals read from the page's addresses: where a redirect landed (needs both url and final_url).
    Only called when an address is given."""
    found: List[Signal] = []
    try:
        if url and final_url:
            final_url = urljoin(str(url), str(final_url))
        page = str(final_url or url)
    except ValueError:
        return found
    at = _parts(page)
    if at is None:
        return found
    was = _parts(str(url)) if url and final_url else None
    if was is not None and was != at:
        pair = f'redirect: "{_shown(was, at)}" -> "{_shown(at, was)}"'
        if was[0] != at[0] or was[1] != at[1]:  # moved to another path or host, not only another query
            for rule in _REDIRECT_TARGETS:
                if _is_target(rule, at) and not _is_target(rule, was):
                    found.append(Signal(rule[0], rule[1], pair))
            if not _HOME_PATH.match(was[1]) and _HOME_PATH.match(at[1]):
                found.append(Signal("redirect-home", "soft_404", pair))
        if at[1].startswith("/sorry/") and _GOOGLE_HOST.search(at[0]) and not was[1].startswith("/sorry/"):
            found.append(Signal("redirect-block", "captcha", pair))
        elif "__cf_chl_" in at[3] and "__cf_chl_" not in was[3]:
            found.append(Signal("redirect-block", "challenge", pair, "Cloudflare"))
        if _SEARCH_PATH.search(at[1]):
            asked = {k.lower(): v for k, v in was[2]}
            kept = {k.lower(): v for k, v in at[2]}
            for key in _SEARCH_KEYS:
                if asked.get(key, "").strip() and not kept.get(key, "").strip() and not _term_kept(asked[key], at):
                    found.append(Signal("search-lost", "empty_shell", f'search "{key}" lost, {pair}'))
                    break
    return found


def _retry_after(sent: dict, now=None) -> Optional[float]:
    """Seconds to wait from the Retry-After header (a number of seconds or an HTTP date, never below 0); None if absent
    or unreadable."""
    value = sent.get("retry-after", "").strip()
    if not value.isascii():  # only ASCII counts, dates written with other digits included
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", value, re.ASCII):
        seconds = float(value)
        return seconds if math.isfinite(seconds) else None
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError, OverflowError):
        return None
    if when is None:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    current = datetime.now(timezone.utc) if now is None else datetime.fromtimestamp(now / 1000, timezone.utc)
    return float(max(0, round((when - current).total_seconds())))


# The captcha widget rules (a box a visitor may meet on a normal page too) and the "are you human" label beside one:
# a form's captcha guards that form, it does not block the page (check_page drops only these, never a vendor's gate).
_SHORT_MARKERS = {"cf-chl-opt", "aws-waf", "akamai-bm-verify", "perimeterx", "kasada"}
_SCRIPT_BODY = re.compile(r"<script\b[^<>]*>(.*?)(?:</script\s*>|\Z)", re.I | re.S)


def _vendor_match(rule, reader, raw):
    """Look in markup and executable scripts, skipping JSON embedded in the page."""
    rx = rule["_rx"]
    for tag in re.finditer(r"<[a-zA-Z][^<>]*", reader.markup):
        match = rx.search(tag[0])
        if match:
            return match
    if rule["id"] in {"perimeterx", "akamai-bm-verify"}:
        return None
    for script in _SCRIPT_BODY.finditer(raw):
        code = script[1].lstrip()
        if code and code[0] not in '[{"':
            match = rx.search(code)
            if match:
                return match
    return None


_WIDGET_IDS = frozenset({"recaptcha-widget", "hcaptcha-widget", "turnstile-widget"})
_FORM_GUARDS = _WIDGET_IDS | {"are-you-human"}
_FORM_OPEN = re.compile(r"<%s(?=[\t\n\r\f />])" % _anycase("form"))
_FORM_END = re.compile(r"</%s(?=[\t\n\r\f />])" % _anycase("form"))
_TEXTAREA_TAG = re.compile(r"<%s(?=[\t\n\r\f />])([^>]*)>" % _anycase("textarea"))
# The widget's own class name in a match; a longer name (g-recaptcha-response, search-captcha) is another class.
_WIDGET_NAME = re.compile(r"g-recaptcha|h-captcha|cf-turnstile", re.I)
_NAME_CHAR = re.compile(r"[\w-]")


def _fill_fields(form: str) -> int:
    """Fields of a form the visitor types into, the captcha's own left out (its answer box and response fields)."""
    fields = 0
    for tag in _INPUT_TAG.finditer(form):
        low = tag.group(1).lower()
        if "captcha" in low or "turnstile" in low:
            continue
        attrs = {m.group(1).lower(): (m.group(2) or "").strip("\"'") for m in _ATTR.finditer(tag.group(1))}
        fields += attrs.get("type", "").lower() not in _NOT_FIELD and "disabled" not in attrs
    for tag in _TEXTAREA_TAG.finditer(form):
        low = tag.group(1).lower()
        fields += "captcha" not in low and "turnstile" not in low and "disabled" not in low
    return fields


def _widget_gate(rx, mk: str):
    """A captcha widget rule's first match that can be a gate, or None: inside a tag of the markup (not in script or
    style content, a comment or the page's words), the widget's own class name (not g-recaptcha-response), and none
    of its matches inside a form the visitor fills in (a typing field: the widget guards that form)."""
    first = None
    # One pass over the page for the forms, whatever the number of matches: the markup before `seen` was searched.
    seen, start, closed, judged = 0, None, False, {}  # last <form> start, closed before `seen`; start -> fill-in form
    upto, lt, gt = 0, -1, -1  # the last "<" and ">" before `upto`
    for m in rx.finditer(mk):
        at = m.start()
        lt, gt, upto = max(lt, mk.rfind("<", upto, at)), max(gt, mk.rfind(">", upto, at)), at
        if lt <= gt:
            continue  # in the page's text, not in a tag
        name = _WIDGET_NAME.search(m.group(0))
        if name:
            a, b = at + name.start(), at + name.end()
            if _NAME_CHAR.match(mk, b) or (a and _NAME_CHAR.match(mk, a - 1)):
                continue
        for f in _FORM_OPEN.finditer(mk, seen, at):
            start, closed = f.start(), False
        if start is not None and not closed:
            closed = _FORM_END.search(mk, max(start, seen), at) is not None
        seen = at
        if start is not None and not closed:
            if start not in judged:
                end = _FORM_END.search(mk, at)
                judged[start] = bool(_fill_fields(mk[start:end.start() if end else len(mk)]))
            if judged[start]:
                return None  # the page's captcha guards a form the visitor fills in
        if first is None:
            first = m
    return first


def _header_signals(signatures, sent: dict) -> list:
    """The header rules' signals alone: the service's own word, for a body that cannot be read as a page."""
    found = []
    for s in signatures:
        if s.get("in") == "header" and sent:
            value = sent.get(s.get("_header") or str(s.get("header", "")).strip().lower())
            if value is not None and s["_rx"].search(value):
                found.append(Signal(s["id"], s["category"], f'header: "{s["header"]}: {value[:80]}"', s.get("vendor")))
    return found


def _transport(signatures, sent, status, off=(), allowed=None):
    """Header and status signals in priority order for responses without HTML."""
    global _DEFAULT
    if sent and signatures is None:
        if _DEFAULT is None:
            _DEFAULT = load_signatures()
        signatures = _DEFAULT
    signals = _header_signals(signatures, sent) if sent else []
    return _response_verdict(signals, status, off, allowed)


def _response_verdict(signals, status, off, allowed):
    """Combine the available signals with the HTTP status before falling back to the body format."""
    if status == 429:
        signals.append(Signal("http-429", "rate_limited", "status 429"))
    signals = [x for x in signals if x.id not in off and (not allowed or x.category not in allowed)]
    if signals:
        first = min(signals, key=lambda x: PRIORITY.index(x.category))
        return PageResult(first.category, f"{first.id} ({first.detail})", signals, first.vendor)
    if status is not None and status >= 400:
        return PageResult("http_error", f"HTTP status {status}")
    return None


def _signal_confidence(sig: Signal, tlen: int = 0, signals: tuple = ()) -> str:
    """How sure one signal is, by the rules beside _SIGNAL_CONFIDENCE (tlen: the page's text; signals: all of them)."""
    if sig.detail.startswith('header: "'):
        return "high"
    if sig.vendor:
        if tlen >= VENDOR_PAGE_TEXT and sig.detail.startswith('html: "') and not any(
                x.vendor == sig.vendor and x is not sig for x in signals):
            return "medium"
        return "high"
    if sig.id == "too-little-text" and (sig.detail == "the response is empty" or tlen < SURE_EMPTY_TEXT):
        return "high"
    return _SIGNAL_CONFIDENCE.get(sig.id, "medium")


def _shows_content(raw: str, need: int = SURE_PARAGRAPHS) -> bool:
    """True when the markup holds `need` paragraphs of SURE_PARAGRAPH_TEXT+ visible characters each."""
    found = 0
    for m in _PARAGRAPH.finditer(raw):
        body = m.group(1)
        if len(body) >= SURE_PARAGRAPH_TEXT and len(_TAG.sub("", body).strip()) >= SURE_PARAGRAPH_TEXT:
            found += 1
            if found >= need:
                return True
    return False


def _fold(text: str) -> str:
    """Lowercase text with accents dropped (and every letter outside plain a-z with them): "Összes" -> "osszes"."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()


def _path_words(path: str) -> tuple:
    """The words of an address's last path part (file extension off), PATH_WORD+ letters each, cut to their first
    PATH_WORD_PREFIX letters: "/shop/blue-cotton-shirt.html" -> ("cotto", "shirt")."""
    last = next((s for s in reversed(unquote(path).split("/")) if s), "")
    return tuple(w[:PATH_WORD_PREFIX] for w in re.findall(r"[a-z]+", _PATH_EXT.sub("", _fold(last)))
                 if len(w) >= PATH_WORD)


def _words_missing(words: tuple, result: PageResult, reader: "_Page") -> bool:
    """True when a page written in Latin letters shows at most PATH_TITLE_THIRDS thirds of an address's (distinct)
    words in its title and at most PATH_TEXT_THIRDS thirds in its visible text outside links and buttons (_LABELS)."""
    words = tuple(dict.fromkeys(words))
    if not words:
        return False  # no word asked for: none can be missing
    title = _fold(result.title)
    if 3 * sum(w in title for w in words) > PATH_TITLE_THIRDS * len(words):
        return False
    # The text read so far is the start of reader.text (followed by a space): enough for the sample, and words found
    # in it are in the whole text too, so the rest of the page is read only when they are not.
    part = reader._text
    text = part if len(part) >= 3000 else reader.text
    sample = result.title + text[:3000]
    # Cheap first: a-z letters (Latin) are LATIN_SHARE of them plus every non-ASCII character (an upper bound on the
    # other letters): Latin enough without counting letters one by one.
    plain = sample.encode("ascii", "ignore")
    latin = len(plain.translate(None, _NOT_ASCII_LETTER))
    if not latin or latin < LATIN_SHARE * (latin + len(sample) - len(plain)):
        letters = len(_ANY_LETTER.findall(sample))
        if not letters or len(_LATIN_LETTER.findall(sample)) < LATIN_SHARE * letters:
            return False
    low = _fold(text)
    if 3 * sum(w in low for w in words) <= PATH_TEXT_THIRDS * len(words):
        full = reader.text
        if full is not text:
            low = _fold(full)
        if 3 * sum(w in low for w in words) <= PATH_TEXT_THIRDS * len(words):
            return True  # (cheap first: the whole text holds no more than the text outside links)
    outside = _fold(_visible(_LABELS.sub(" ", reader.shown)))
    return 3 * sum(w in outside for w in words) <= PATH_TEXT_THIRDS * len(words)


def _shows_results(term: str, title: str, text: str) -> bool:
    """True when a search page answered its term (lowercase title and text): the term shows more than once (the echo
    in the search box line plus a result), a number stands beside it ("63 results for"), or it says nothing matched;
    one lone echo is a page whose results are drawn later by its scripts."""
    first = text.find(term)
    if text.find(term, first + len(term)) >= 0 or _NO_RESULTS.search(text):
        return True
    near = r"\d[^.!?\n]{0,%d}%s|%s[^.!?\n]{0,%d}\d" % (RESULT_COUNT_GAP, re.escape(term), re.escape(term), RESULT_COUNT_GAP)
    return re.search(near, title) is not None or re.search(near, text) is not None


def _addresses(url, final_url) -> tuple:
    """The asked and the final address (from _parts, None when absent or unreadable) and the one to judge by: asked first."""
    was = _parts(str(url)) if url else None
    at = was
    if final_url and final_url != url:
        try:
            at = _parts(urljoin(str(url or ""), str(final_url)))
        except ValueError:
            at = was  # an address that cannot be parsed counts as absent
    return was, at, was or at


def _fragments(words, n):
    return {word[i:i+n] for word in words for i in range(len(word) - n + 1)}


def _lost_slug(url, page, canonical, reader: "_Page") -> Optional[Signal]:
    """Look for a missing page name, checking the site's own spelling in links and other markup."""
    was, at = _parts(str(url)), _parts(page)
    if not was or not at or not was[0] or was[0] != at[0] or was[3] or at[3]:
        return None
    path = was[1].rstrip("/")
    parent, _, leaf = path.rpartition("/")
    if len(leaf) > 256 or not re.fullmatch(r"[a-z0-9._+-]+", leaf):
        return None
    stem = _PATH_EXT.sub("", leaf)
    if not re.search(r"[-_+]", stem):
        return None
    if re.fullmatch("[a-f0-9._+-]+", stem) or re.search("[a-z][A-Z]", was[4].rstrip("/").rpartition("/")[2]):
        return None  # hex or mixed-case identifiers need not resemble the document's words
    words = re.findall("[a-z]+", stem)

    grams = _fragments(words, 4)
    if len(grams) < 6:
        return None  # too little spelling evidence in short names and numeric IDs
    moved = at[1].rstrip("/") != path
    target = at if moved or not canonical else _parts(canonical)
    if not target or target[0] != was[0] or target[3] or (moved and _HOME_PATH.match(target[1])):
        return None
    dest = target[1].rstrip("/")
    replaced = dest != path and (path.startswith(dest + "/") or dest.rpartition("/")[0] == parent)
    if dest != path:
        address = _fold(unquote(dest + " " + (canonical or "")))
        if any(g in address for g in grams):
            return None
    start = _fold(reader.title + " " + reader._text)
    if any(g in start for g in grams):
        return None
    if reader.partial:
        full = _fold(reader.text)
        if any(g in full for g in grams):
            return None
    # Ignore verbatim URL echoes. Related links, localized labels and image names can support a real alias.
    markup = _fold(reader.markup).replace(stem, " ")
    triples = _fragments(words, 3)
    hits = sum(g in markup for g in triples)
    if 3 * hits >= len(triples):
        return None
    if replaced and len(grams) >= 8:
        source = "redirect" if moved else "canonical link"
        return Signal("lost-slug", "soft_404", f"{source} points elsewhere and the page lacks the requested name")

    # With weaker address evidence skip sparse pages and transliterations.
    if 6 * hits > len(triples) or any(g in markup for g in grams):
        return None
    pairs = _fragments(words, 2)
    if 4 * sum(g in markup for g in pairs) > 3 * len(pairs):
        return None
    sample = reader.text[:3000]
    letters = len(_ANY_LETTER.findall(sample))
    if not letters or len(_LATIN_LETTER.findall(sample)) < LATIN_SHARE * letters:
        return None
    if len(set(re.findall(r"(?=([a-z]{2}))", markup[:65536]))) < 256:
        return None
    return Signal("lost-slug", "soft_404", "requested name absent and its spelling is unusual across the page")


def _linked_paths(reader: "_Page", page: str, host: str, requested: str) -> set:
    """Distinct paths in this document's same-host navigation, without queries or fragments."""
    paths = set()
    for tag in _LINK_TAG.finditer(reader.shown):
        attrs = {m[1].lower(): (m[2] or "").strip("\"'") for m in _ATTR.finditer(tag[1])}
        href = unescape(attrs.get("href", "")).strip()
        if not href or href[0] in "?#":
            continue
        try:
            link = _parts(urljoin(page, href))
        except ValueError:
            continue
        if link and link[0] == host and link[1].rstrip("/"):
            target = link[1].rstrip("/")
            # A sort link or a jump on this very page can copy any requested path.
            if target != requested or not (link[3] or "#" in href):
                paths.add(target)
    return paths


def _unlinked_name(url, page, reader: "_Page") -> Optional[Signal]:
    """Compare the requested leaf to actual route names, independently of script and asset spelling."""
    was, at = _parts(str(url)), _parts(page)
    if not was or not at or not was[0] or was[0] != at[0] or was[3]:
        return None
    path = was[1].rstrip("/")
    parent, _, leaf = path.rpartition("/")
    if not re.fullmatch(r"[a-z0-9._+-]{6,256}", leaf) or re.search("[a-z][A-Z]", was[4].rstrip("/").rpartition("/")[2]):
        return None
    stem = _PATH_EXT.sub("", leaf)
    dest = at[1].rstrip("/")
    moved = dest != path
    if (at[3] and not moved) or (moved and (stem in dest or _HOME_PATH.match(at[1]))):
        return None
    if leaf.isdigit():
        # A dropped ID or an index served in place of it. A normal next ID can be one digit longer.
        if leaf in reader.raw or at[3]:
            return None
        paths = _linked_paths(reader, page, was[0], path)
        peers = [p.rpartition("/")[2] for p in paths if p.rpartition("/")[0] == parent]
        ids = [n for n in peers if re.fullmatch("[0-9]+", n)]
        # A redirect to a linked sibling identifies the replacement directly.
        replaced = dest in paths and dest.rpartition("/")[0] == parent and dest.rpartition("/")[2] in ids
        if (len(ids) >= 5 or replaced) and len(leaf) >= max(map(len, ids)) + 2:
            return Signal("lost-slug", "soft_404", "requested ID absent and longer than the linked IDs under this path")
        return None
    if re.fullmatch("[a-f0-9._+-]+", stem):
        return None
    words = re.findall("[a-z]+", stem)

    triples, quads = _fragments(words, 3), _fragments(words, 4)
    if len(triples) < 5:
        return None

    def supported(text):
        return (8 * sum(g in text for g in triples) > len(triples)
                or 16 * sum(g in text for g in quads) > len(quads))

    visible = _fold(reader.title + " " + reader.text)
    # A generated title can repeat a slug with spaces. Require every triple to be
    # missing outside these exact echoes, including in the linked vocabulary.
    echo = re.sub("[-_+]", " ", stem)
    reflected = echo != stem and len(triples) >= 8 and echo in _fold(reader.title)
    if reflected:
        visible = visible.replace(echo, " ")
    if supported(visible) or any(len(w) >= 5 and w in visible for w in words):
        return None
    paths = _linked_paths(reader, page, was[0], path)
    if len(paths) < 4 or path in paths:
        return None
    # Relative links resolved below the requested path merely inherit its spelling.
    linked = " ".join(p[len(path):] if p.startswith(path + "/") else p for p in paths)
    if supported(linked) or (reflected and any(g in visible or g in linked for g in triples)):
        return None
    # Sparse navigation is a poor guide to transliterations. Require a larger sample there,
    # and keep names that have independent spelling support in the markup.
    sample = reader.text[:3000]
    latin = len(_LATIN_LETTER.findall(sample)) >= LATIN_SHARE * len(_ANY_LETTER.findall(sample))
    if not latin:
        # A long directory of codes may supply no usable spelling evidence at all.
        if len(paths) < 32 or len(_fragments(re.findall("[a-z]+", linked), 3)) < 128:
            return None
        markup = _fold(reader.markup).replace(stem, " ")
        if 3 * sum(g in markup for g in triples) >= len(triples):
            return None
    if reflected or len(paths) < 32:
        if not moved and len(triples) < 8 and sum(p.rpartition("/")[0] == parent for p in paths) < 5:
            return None
        pairs = _fragments(words, 2)
        if any(2 * sum(g in text for g in pairs) > len(pairs) for text in (linked, visible)):
            return None
    if reflected:
        return Signal("lost-slug", "soft_404", "requested name only echoed and unlike the site's linked paths")
    return Signal("lost-slug", "soft_404", "requested name missing and unlike the site's linked paths")


def _named_landing(url, final_url, title: str) -> bool:
    """A home redirect can be a named landing page or a move to a dedicated host."""
    was, at, _ = _addresses(url, final_url)
    if not was or not at or was[3] or at[3] or _SEARCH_PATH.search(was[1]):
        return False
    path = was[1].rstrip("/")
    parent, _, leaf = path.rpartition("/")
    name = re.sub("[-_]", "", leaf)
    if not re.fullmatch("[a-z]{5,100}", name):
        return False
    if was[0] != at[0] and name == at[0].split(".")[0].replace("-", ""):
        return True
    lead = re.split(r"[|:/]| - ", _fold(title), 1)[0]
    return parent == at[1].rstrip("/") and name == re.sub(r"[-_ ']", "", lead)


def _search_terms(was, at, asked) -> List[str]:
    """What a search address searched for (lowercase): the _SEARCH_KEYS values, or on a _SEARCH_PATH the word values."""
    terms = [v.strip().lower() for p in (was, at) if p for k, v in p[2] if k.lower() in _SEARCH_KEYS and v.strip()]
    if not terms and _SEARCH_PATH.search(asked[1]):
        terms = [v.strip().lower() for k, v in asked[2] if _QUERY_WORDS.fullmatch(v.strip())]  # /search?phrase=...
    return terms


def _search_answered(signals: List[Signal], raw: str, title: str, reader: "_Page", url, final_url) -> bool:
    """True when a "not found" page is a search that found nothing: every signal is _NOT_FOUND_WORDS wording (no "404"),
    and the asked address is a search whose term the title or text shows; without an address, a search box filled
    with a term that the title shows."""
    if not all(x.id in _NOT_FOUND_WORDS and "404" not in x.detail for x in signals):
        return False
    title = title.lower()
    if url or final_url:
        was, at, asked = _addresses(url, final_url)
        terms = _search_terms(was, at, asked) if asked is not None else []
        return bool(terms) and (terms[0] in title or terms[0] in reader.text.lower())
    for tag in _INPUT_TAG.finditer(raw):
        name, value = _INPUT_NAME.search(tag.group(0)), _INPUT_VALUE.search(tag.group(0))
        term = unescape(value.group(2)).strip().lower() if value else ""
        if term and name and name.group(1).lower() in _SEARCH_KEYS and term in title:
            return True
    return False


def _ok_doubt(result: PageResult, reader: "_Page", raw: str, url, final_url, content: bool = False) -> bool:
    """True when a sure-looking "ok" page may not be the page asked for: a search whose term the page never shows, a
    deeper address answered by the front page (canonical to the root), by a login form or by a page that never shows
    the address's own words (PATH_WORD), or a heavy page with menus
    and no paragraph (HEAVY_RATIO, or SHELL_MARKUP on a page under SHELL_TEXT characters).
    content: _shows_content(raw) is already known true (so is any smaller need): no paragraph test is run again."""
    if not (url or final_url):
        was = at = asked = None
    else:
        was, at, asked = _addresses(url, final_url)
    if asked is not None:
        terms = _search_terms(was, at, asked)
        if terms:
            term = terms[0]
            # The text read so far starts the whole text (lower() too: a space follows it): the term twice in it
            # already answers both tests below without reading the rest of the page.
            part = reader._text
            low = part.lower()
            first = low.find(term)
            if first < 0 or low.find(term, first + len(term)) < 0:
                text = reader.text
                if text is not part:
                    low = text.lower()
                if term not in low or not _shows_results(term, result.title.lower(), low):
                    return True
        if not _HOME_PATH.match(asked[1]):
            canonical = _parts(result.canonical_url) if result.canonical_url else None
            if canonical is not None and _HOME_PATH.match(canonical[1]) and canonical[0] == asked[0]:
                return True
            # (the words first: counting password fields reads the whole page)
            if (_LOGIN_PATH.search((at or asked)[1]) or _LOGIN_TITLE.search(result.title)) and reader.password_inputs:
                return True
            words = _path_words(asked[4]) if not asked[3] else ()  # (a query: the search test above has its say)
            if words:
                same = (asked[0], asked[1].rstrip("/"))
                elsewhere = [_fold(unquote(p[0] + p[4])) for p in (at, canonical)
                             if p is not None and (p[0], p[1].rstrip("/")) != same]
                if elsewhere and not any(w in e for e in elsewhere for w in words):
                    return True  # landed on (or names as canonical) another path with none of the asked words
                if _words_missing(words, result, reader):
                    return True
    # Cheapest test first: the text read so far is a lower bound (exact below the reading cap, which is above HEAVY_TEXT).
    least = result._length_at_least()
    if content:
        return False  # both tests below end on "no paragraph", and the page has some
    if least < SHELL_TEXT and len(raw) >= SHELL_MARKUP and reader.scripts >= FRAME_SCRIPTS and not _shows_content(raw, 1):
        return True  # SHELL_MARKUP: a short page under heavy markup (never "high" today: kept for any later promotion)
    if least >= HEAVY_TEXT or len(raw) <= HEAVY_RATIO * least or reader.scripts < HEAVY_SCRIPTS:
        return False
    tlen = result.text_length
    return tlen < HEAVY_TEXT and len(raw) > HEAVY_RATIO * tlen and not _shows_content(raw, 1)


def _finish(result: PageResult, status: Optional[int], sent: dict, packed: bool, kind: str,
            facts: tuple = (None, None, 0), now=None) -> PageResult:
    """Fill in action, confidence and retry_after from the verdict already decided, plus the page facts (content_kind;
    canonical_url, meta_refresh, script_count); nothing else is touched."""
    result.content_kind = kind
    result.canonical_url, result.meta_refresh, result.script_count = facts
    result.retry_after = _retry_after(sent, now)
    verdict = result.verdict
    if verdict == "not_html":
        result.action, result.confidence = ("decompress" if packed else "drop"), "high"
        return result
    if verdict == "http_error":
        if status in (401, 403, 407, 451):
            result.action = "stop"
        elif status in (408, 425, 429) or (status or 0) >= 500:
            result.action = _later(result.retry_after)
        else:
            result.action = "drop"  # 404, 410 and any other client error
        # A server error over a whole page of text may be a real page sent with the wrong status.
        long_5xx = (status or 0) >= 500 and result._length_at_least() > DEFAULT_MAX_TEXT
        result.confidence = "medium" if long_5xx else "high"
        return result
    result.action = _VERDICT_ACTION[verdict]
    if verdict == "soft_block" and all(x.id in _TEMPORARY for x in result.signals if x.category == "soft_block"):
        result.action = _later(result.retry_after)  # down for now, not a refusal
    if verdict == "ok":
        # No block rule looks at a page this long; with no title it may be another page (the home page) instead.
        # (A whole document is set to high by check_page, a shorter page with real paragraphs too.)
        sure = result._length_at_least() > DEFAULT_MAX_TEXT and result.title
        result.confidence = "high" if sure else "medium"
        return result
    tlen, signals = result._length_at_least(), tuple(result.signals)
    levels = {x.id: _signal_confidence(x, tlen, signals) for x in signals}
    top = max((levels[x.id] for x in signals if x.category == verdict), key=_CONFIDENCE_RANK.__getitem__)
    if top == "medium":
        # Two different signals agreeing: a partner of medium or more, or (except for a lone vendor marker) a low one
        # of the same category; a low guess of another category is no partner (a login box on a short page).
        vendor = any(x.vendor and levels[x.id] == "medium" for x in signals if x.category == verdict)
        agree = {x.id for x in signals
                 if levels[x.id] != "low" or (x.category == verdict and not vendor)}
        if len(agree) >= 2:
            top = "high"
    result.confidence = top
    return result


def _text_cap(signatures: List[dict], min_text) -> Optional[int]:
    """The most visible text any length test in check_page needs to see (title rules aside: they are settled on a
    match); None, to read all of it, when a limit is not a plain number."""
    if type(min_text) is not int:
        return None
    cap = max(DEFAULT_MAX_TEXT, MAIN_PAGE_TEXT, min_text)
    for s in signatures:
        where, limit = s.get("in", "text"), s.get("max_text", DEFAULT_MAX_TEXT)
        if where == "header":
            continue
        if type(limit) is not int:
            return None
        if where != "title":  # a heading rule is cheaper to settle by reading on than by finding every heading
            cap = max(cap, limit)
    return cap


def check_page(
    html: Union[str, bytes],
    status: Optional[int] = None,
    signatures: Optional[List[dict]] = None,
    min_text: int = 150,
    headers=None,
    url: Optional[str] = None,
    final_url: Optional[str] = None,
    disable_ids=None,
    allow_categories=None,
    expect=None,
    now=None,
) -> PageResult:
    """Return a verdict for one HTML page.

    html: the page, as text or as the raw bytes you received.
    status: the HTTP status you got, if you know it. Strings like "404" work; values outside 100-599 are ignored.
    min_text: below this many characters of visible text, a page counts as empty. A number or decimal string.
    headers: the response headers, if you have them (a dict, your HTTP client's headers object, a list of pairs or
        the raw text). Some anti-bot services mark a blocked response there, whatever the page looks like.
    url: the address you asked for, if you know it.
    final_url: the address you ended up at after redirects (relative is fine: read against url). With both, a
        redirect to a sign-in, consent, error, home, captcha or challenge page, or one that dropped the search
        words, is a signal. Without them the check is exactly what it was.
    disable_ids: signal ids to ignore, signature ids and built-in ones alike (too-little-text, password-form, ...).
        One id as a string, or any iterable of ids: list, tuple, set, dict, generator (TypeError for anything else).
    allow_categories: categories you accept, such as login_wall when you scrape behind a login: their signals are
        ignored. One name as a string, or any iterable of names (TypeError otherwise). An unknown name raises ValueError. Ignored signals are dropped before the verdict is chosen, so the
        verdict, reason, action and confidence come from the signals left (a 4xx status with none left: http_error).
    expect: what a good page must contain: a string, a list of strings (any of them), a compiled pattern, or a dict
        with all / any / pattern / keys (docs/expect.md). Sets result.expected; an "ok" page without it becomes
        missing_content. TypeError or ValueError for a value that cannot be one, before the page is read.
    """
    global _DEFAULT, _DEFAULT_CAP
    if isinstance(min_text, str) and re.fullmatch(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", min_text.strip()):
        min_text = float(min_text)
    _check_options(min_text, signatures, disable_ids, allow_categories)
    if expect is not None:
        from .expect import prepare
        expect = prepare(expect)
    off = _names(disable_ids, "disable_ids") if disable_ids is not None else ()
    allowed = _allowed(allow_categories) if allow_categories is not None else None
    if signatures is None:
        if _DEFAULT is None:
            _DEFAULT = load_signatures()
        signatures = _DEFAULT
    status = _status(status)
    sent = _headers(headers)
    # Compressed as received: by the header, or by the raw bytes before they are unpacked and decoded.
    packed = bool(_PACKED_HEADER.search(sent.get("content-encoding", "")))
    utf8 = None  # the page's bytes, when they are exactly the UTF-8 encoding of its text
    if isinstance(html, (bytes, bytearray)):
        html = bytes(html)
        packed = packed or html.startswith(_PACKED_START)
        if "deflate" in sent.get("content-encoding", "").lower() and html[:1] != b"\x78":
            try:  # "deflate" sent without its zlib header, as some servers do
                html = zlib.decompress(html, -15)
            except zlib.error:
                pass
        html, utf8 = _decode(html, sent.get("content-type"))
    raw = html or ""

    document = _is_document(raw)
    binary = not document and _looks_binary(raw)
    if document or binary:
        kind = "document" if document else "compressed" if packed else "binary"
        result = _transport(signatures, sent, status, off, allowed)
        if result is None:
            if document:
                result = PageResult("ok", "a whole document (PDF or office file), not an HTML page")
            else:
                result = PageResult("not_html", "binary or compressed data, not an HTML page")
        _finish(result, status, sent, packed, kind, now=now)
        if document and result.ok:
            result.confidence = "high"
        return result if expect is None else _expect(result, expect, raw, utf8)

    data = _is_data(raw, sent.get("content-type", ""))
    if signatures is _DEFAULT and type(min_text) is int:
        if _DEFAULT_CAP is None:
            _DEFAULT_CAP = _text_cap(_DEFAULT, 0)
        cap = max(_DEFAULT_CAP, min_text)
    else:
        cap = _text_cap(signatures, min_text)
    reader = _Page(raw, cap)
    title, tlen = reader.title, reader.text_floor
    # The title the rules read: its first TITLE_SCAN characters (all of any real title; see TITLE_SCAN).
    scanned = title if len(title) <= TITLE_SCAN else title[:TITLE_SCAN]
    # cut: the text was read only partly (more than any text threshold below looks at); tlen is then a lower bound
    cut = reader.partial
    at = reader.cut  # paired with text_floor, even if a later check reads reader.text to the end
    both = None if cut else f"{scanned} {reader._text}"

    signals: List[Signal] = []
    low: Optional[bytes] = None
    heads: Optional[List[str]] = None
    lowered: Optional[str] = None
    seen: dict = {}
    for s in signatures:
        where = s.get("in", "text")
        if data and where == "html":
            continue  # Wording still counts, but markup inside a data value is not a gate.
        if where == "header":
            # The service's own word about this response: it counts on a page of any length.
            value = sent.get(s.get("_header") or str(s.get("header", "")).strip().lower()) if sent else None
            if value is not None and s["_rx"].search(value):
                signals.append(Signal(s["id"], s["category"], f'header: "{s["header"]}: {value[:80]}"', s.get("vendor")))
            continue
        if cut and tlen <= s.get("max_text", DEFAULT_MAX_TEXT):
            # A title rule for pages longer than the text read so far (_text_cap leaves these out; any other kind
            # is read on too): only a match needs the whole text, to settle the length test and word shortcut below.
            if where == "title" and not s["_rx"].search(scanned):
                continue
            cut, both = False, f"{scanned} {reader.text}"
            tlen = len(reader.text)
        if tlen > s.get("max_text", DEFAULT_MAX_TEXT):
            continue
        if where != "html" and s.get("_words"):
            # The same shortcut for title and text rules: no needed word on the page, no need to run the pattern.
            if lowered is None:
                lowered = both.lower()
                if "\u017f" in lowered or "\u0131" in lowered or "\u0307" in lowered:  # re.I matches ſ and ı against s and i; "İ".lower() is "i" + U+0307, so "İNTERRUPTİON" would miss "interruption"
                    lowered = ""
            if lowered and not any(w in lowered for w in s["_words"]):
                continue
        if where == "heading":
            if heads is None:
                heads = reader.headings
            for head in heads:
                m = s["_rx"].search(head)
                if m:
                    signals.append(Signal(s["id"], s["category"], f'heading: "{head[:80]}"', s.get("vendor")))
                    break
            continue
        hay = scanned if where == "title" else both if where == "text" else raw
        needs, start = s.get("_needs"), 0
        if where == "html" and needs:
            if low is None:
                # Looked up in the text, not in its bytes: the same answer (lower() leaves non-ASCII bytes alone), a
                # fraction of the work, and no encoding at all for a page that holds one.
                if not raw.isascii() and any(odd in raw for odd in _ODD_CHARS):  # isascii() costs nothing on a str
                    low = b""
                else:
                    # Bytes received as valid UTF-8 are already the encoding: only lowered, not encoded again.
                    low = (utf8 if utf8 is not None else raw.encode("utf-8", "surrogatepass")).lower()
            if low:
                gate = s.get("_gate")
                # Words with a long part in common (_cf_chl / cf_chl_opt): that part missing, all are. One search.
                if gate and _find(low, gate, seen) < 0:
                    continue
                hits = [at for at in (_find(low, w, seen) for w in needs[0]) if at >= 0]
                if not hits:
                    continue
                if needs[1]:  # every match starts with a word: search from the first one
                    start = min(hits) if raw.isascii() else len(low[:min(hits)].decode("utf-8", "surrogatepass"))
        m = s["_rx"].search(hay, start)
        if m and s["id"] in _SHORT_MARKERS:
            m = _vendor_match(s, reader, raw)
        if m and s["id"] in _WIDGET_IDS:
            m = _widget_gate(s["_rx"], reader.markup)  # a hit in the raw page: read again in the markup a browser reads
        if m:
            detail = f'{where}: "{m.group(0)[:80]}"'
            signals.append(Signal(s["id"], s["category"], detail, s.get("vendor")))

    if data:
        result = _response_verdict(signals, status, off, allowed) or PageResult("ok", "no block signal found")
        result.text_length = len(reader.text)
        _finish(result, status, sent, packed, "data", now=now)
        return result if expect is None else _expect(result, expect, raw, utf8)

    if title.lower() == "radware block page" and (any(x.id == "hcaptcha-widget" for x in signals)
            or re.search(r"""\b(?:src|href)\s*=\s*["'](?:https?:)?//(?:[a-z0-9-]+\.)*radware\.com/""", reader.markup, re.I)):
        signals.insert(0, Signal("radware-block", "captcha", 'title: "Radware Block Page"', "Radware"))
    if url or final_url:
        signals.extend(_address_signals(url, final_url))
    if status == 429:
        signals.append(Signal("http-429", "rate_limited", "status 429"))
    passwords = reader.password_inputs if tlen < 1500 or any(x.category == "captcha" for x in signals) else 0
    if passwords >= 2 or (passwords and tlen >= LOGIN_SIDE_TEXT and any(x.category == "captcha" for x in signals)
                          and reader.text_outside_forms >= LOGIN_SIDE_TEXT):
        # A password and its confirmation: a sign-up form, the page the visitor asked for. Its captcha box (and the
        # "verify you're a human" label beside it) guards the form, it does not block the page. The same for a login
        # box beside the page's own content (LOGIN_SIDE_TEXT): its captcha guards the box. A vendor's gate, a header
        # or a captcha title stays.
        signals = [x for x in signals if x.id not in _FORM_GUARDS]
    elif tlen < 1500 and passwords and (tlen < LOGIN_SIDE_TEXT or reader.text_outside_forms < LOGIN_SIDE_TEXT):
        # A short login page: its captcha box guards the login form, the page is the login wall.
        signals = [x for x in signals if x.id not in _FORM_GUARDS]
        signals.append(Signal("password-form", "login_wall", f"password field, only {tlen} chars of text"))
    # An app that never rendered: a menu or a footer at most, under a pile of scripts, and a sign the content is missing.
    app_shell = (min_text <= tlen < SHELL_TEXT and reader.scripts >= SHELL_SCRIPTS and reader.not_rendered)
    # = bool(raw.strip()) (strip() removes exactly the isspace() characters), without copying a page of megabytes
    filled = bool(raw) and not raw.isspace()
    kind = "html" if filled else "empty"
    if not filled and status is not None and status >= 400:
        pass  # an error status with nothing under it: the status says it all (http_error below), not an empty page
    elif tlen < min_text or app_shell:
        if not filled:
            detail = "the response is empty"
        elif reader.mount_point or reader.scripts:
            detail = f"{tlen} chars of text, {reader.scripts} scripts: an app that never rendered"
        else:
            detail = f"only {tlen} chars of visible text"
        signals.append(Signal("too-little-text", "empty_shell", detail))
    elif tlen < MAIN_PAGE_TEXT and reader.scripts:
        # Menu and footer arrived, the content did not: <main> is there, with (almost) no text, no link and no field
        # to type into (a search box is content), and nothing but header, menus and footer around it.
        inside = reader.main_empty(min_text, tlen)
        if inside is not None:
            detail = f"only {inside} chars of text inside <main> ({tlen} on the page, {reader.scripts} scripts): the content never rendered"
            signals.append(Signal("main-empty", "empty_shell", detail))
        elif reader.scripts >= FRAME_SCRIPTS:
            # No <main> to read (or one the test above could not judge): the frame alone, with nothing inside it.
            outside = reader.frame_only(tlen)
            if outside is not None:
                detail = (f"only {outside} chars of text outside header, menus and footer ({tlen} on the page, "
                          f"{reader.scripts} scripts): the content never rendered")
                signals.append(Signal("frame-only", "empty_shell", detail))
    if signals and (disable_ids is not None or allowed):
        # What the caller turned off is gone before the test below: a disabled main-empty leaves room for not-rendered.
        signals = [x for x in signals if x.id not in off and (not allowed or x.category not in allowed)]
    if tlen >= min_text and reader.any_script and not any(x.category == "empty_shell" for x in signals):
        # The app said so itself: its "Loading..." note is still on the screen.
        note = _unrendered(reader, tlen)
        if note:
            signals.append(Signal("not-rendered", "empty_shell", f"{note}, {tlen} chars, {reader.scripts} scripts"))

    # Page facts, read from the head only (a page's body can be megabytes; scanning it all cost over 3% of the check),
    # and only when the word is there in some usual case.
    canonical = refresh = None
    head = reader.head()
    has_canonical = "anonical" in head or "ANONICAL" in head
    has_refresh = "efresh" in head or "EFRESH" in head
    # On a server error require the stronger paragraph test even for long pages.
    # Keep CDN errors and let a missing address veto recovery without changing the original error.
    full_5xx = (not signals and status is not None and status >= 500 and not 520 <= status < 530
                and bool(title) and tlen >= SURE_TEXT and _shows_content(reader.shown)
                and not _SERVER_ERROR.search(scanned) and not _SERVER_ERROR.search(reader._text[:SURE_TEXT])
                and not any(map(_SERVER_ERROR.search, reader.headings)))
    check_slug = not signals and url and (status is None or 200 <= status < 300 or full_5xx)
    if has_canonical or has_refresh or check_slug:
        try:
            page = (urljoin(str(url), str(final_url)) if url and final_url else str(final_url or url or ""))
        except ValueError:
            page = ""
        if has_canonical:
            canonical = _canonical_url(head, page)
        if has_refresh:
            refresh = _meta_refresh(head, page)
        if check_slug and page:
            lost = _lost_slug(url, page, canonical, reader) or _unlinked_name(url, page, reader)
            if lost and full_5xx:
                full_5xx = False
            elif lost:
                signals.append(lost)

    if signals and (disable_ids is not None or allowed):
        # The caller's own adjustments, in this one place: what they turned off or accept is not a signal.
        signals = [x for x in signals if x.id not in off and (not allowed or x.category not in allowed)]
    result = PageResult("ok", "no block signal found", signals, None, title, tlen)
    if cut:
        # The rest of the text is measured when text_length is read, from where reading stopped; until then the
        # result holds the reader (the page, and its markup as far as it was read; the first pass ends on that read).
        # (_shed below makes the reader's shown start at the old cut.)
        read = tlen
        result._count_text = lambda: read + len(_joined("x", _visible(reader.shown))) - 1  # = len(_joined(text, rest))
    if signals:
        cats = {x.category for x in signals}
        top = next(c for c in PRIORITY if c in cats)
        in_top = [x for x in signals if x.category == top]
        result.verdict = top
        result.reason = f"{in_top[0].id} ({in_top[0].detail})"
        result.vendor = next((x.vendor for x in in_top if x.vendor), None)
        if top == "soft_404" and (status is None or status < 400) and _search_answered(signals, raw, title, reader,
                                                                                       url, final_url):
            # The request was answered: "nothing found" for this search. The signals stay listed, for the record.
            result.verdict, result.vendor = "ok", None
            result.reason = f"a search that found nothing ({in_top[0].id} ({in_top[0].detail}))"
        elif (len(signals) == 1 and signals[0].id == "redirect-home" and url and final_url
              and (status is None or 200 <= status < 300) and _named_landing(url, final_url, title)):
            result.verdict, result.vendor = "ok", None
            result.reason = "the landing page matches the requested name"
    elif status is not None and status >= 400:
        result.verdict = "http_error"
        result.reason = f"HTTP status {status}"
    counted = reader._pos is None  # the pass may still end below (_ok_doubt): the count is then taken when read
    if counted:
        result = _finish(result, status, sent, packed, kind, (canonical, refresh, reader.scripts), now)
    else:
        result = _finish(result, status, sent, packed, kind, (canonical, refresh, 0), now)
    if full_5xx and not _ok_doubt(result, reader, raw, url, final_url, content=True):
        result.verdict, result.confidence, result.action = "ok", "low", "keep"
        result.reason = f"error status over a full page (HTTP {status})"
    content = False  # _shows_content(raw) known true
    if result.confidence == "medium" and result.verdict == "ok" and tlen >= SURE_TEXT and title and _shows_content(raw):
        result.confidence, content = "high", True  # shorter than DEFAULT_MAX_TEXT, but its paragraphs are real content
    if result.confidence == "high" and result.verdict == "ok" and (result.signals or _ok_doubt(result, reader, raw, url,
                                                                                               final_url, content)):
        result.confidence = "medium"  # (an answered search or named landing stays medium at most)
    elif (result.verdict == "empty_shell" and result.confidence == "high" and 0 < tlen < SURE_EMPTY_TEXT
          and (status is None or status < 400) and all(x.id == "too-little-text" for x in result.signals)
          and _WAY_ON.search(raw)):
        result.confidence = "low"  # too little text alone, on a page that still shows an image or a link (_WAY_ON)
    if result.verdict == "empty_shell" and not reader.any_script:
        # No script at all: a browser would show the same page. A temporary status (202: accepted, not ready): try again
        # later; else drop it.
        temporary = status is not None and (status in (202, 408, 425, 429) or status >= 500)
        result.action = _later(result.retry_after) if temporary else "drop"
    if _HANDOVER.on:
        _HANDOVER.reader = reader  # site memory reuses the text read here instead of reading the page again
    if not counted:
        result._count_scripts = lambda: reader.scripts  # the first pass stopped early: counted when script_count is read
    if cut or not counted:
        reader._shed(at if cut else len(reader._shown))  # the result holds the reader: only the part still to be read stays
    return result if expect is None else _expect(result, expect, raw, utf8)


def _expect(result: PageResult, rule: tuple, raw: str, utf8: Optional[bytes]) -> PageResult:
    """expect= applied to a finished result (expect.py); utf8: the page's bytes when they are exactly raw in UTF-8."""
    from .expect import apply
    return apply(result, rule, raw, utf8=utf8)
