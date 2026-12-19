"""expect=: the caller says what a good page must contain ("a product page has a price").

prepare() checks the value once, before the page is read, and turns it into a rule; apply() fills result.expected and,
when the content is missing from a page that would be "ok", turns the verdict into missing_content.
"""
from __future__ import annotations

import json
import re

# Whitespace the same in both languages (Python's str.isspace set): a run of it counts as one space.
_WS = re.compile("[\t\n\x0b\x0c\r\x1c-\x1f \x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+")
# The same set in UTF-8 bytes, for the fast search below (non-ASCII spaces as their byte sequences).
_WS_BYTES = (rb"(?:[\t\n\x0b\x0c\r\x1c-\x1f ]|\xc2[\x85\xa0]|\xe1\x9a\x80|\xe2\x80[\x80-\x8a\xa8\xa9\xaf]"
             rb"|\xe2\x81\x9f|\xe3\x80\x80)+")
# The only characters whose lower() holds an ASCII letter without being ASCII: U+0130 and U+212A, in UTF-8.
_TO_ASCII = (b"\xc4\xb0", b"\xe2\x84\xaa")
_PATTERN = type(re.compile(""))
_KEYS = ("all", "any", "pattern", "keys")
REASON_CAP = 200
_NOT_JSON = object()
_UNPARSED = object()


def _texts(value, what: str) -> tuple:
    """One string or a list/tuple/set of strings, none empty; a tuple of (as given, folded for the search)."""
    if isinstance(value, str):
        value = [value]
    elif isinstance(value, (list, tuple, set, frozenset)):
        value = sorted(value) if isinstance(value, (set, frozenset)) and all(isinstance(v, str) for v in value) \
            else list(value)
        if not value:
            raise ValueError(f"{what} must not be an empty list")
    else:
        raise TypeError(f"{what} must be a string or a list of strings")
    out = []
    for v in value:
        if not isinstance(v, str):
            raise TypeError(f"{what} must be a string or a list of strings")
        folded = _fold(v)
        if not folded or folded == " ":
            raise ValueError(f"{what} must not hold an empty string")
        out.append((v, folded, *_fast(folded)))
    return tuple(out)


def _fast(folded: str) -> tuple:
    """(bytes, bytes pattern or None) to look for an ASCII text in the page's lowered UTF-8 bytes; (None, None) for
    a text with other characters, which takes the exact path."""
    if not folded.isascii():
        return None, None
    if " " not in folded:
        return folded.encode(), None
    return None, re.compile(_WS_BYTES.join(re.escape(w.encode()) for w in folded.split(" ")))


def _fold(text: str) -> str:
    return _WS.sub(" ", text.lower())


def _pattern(value, what: str):
    if isinstance(value, str):
        if not value:
            raise ValueError(f"{what} must not be an empty pattern")
        try:
            return re.compile(value)
        except re.error as e:
            raise ValueError(f"{what}: bad regex ({e})") from None
    if isinstance(value, _PATTERN):
        if not isinstance(value.pattern, str):
            raise TypeError(f"{what} must be a text pattern, not a bytes one")
        return value
    raise TypeError(f"{what} must be a compiled pattern or a regex string")


def _keys(value) -> tuple:
    if isinstance(value, str):
        value = [value]
    elif not isinstance(value, (list, tuple)) or not value:
        if isinstance(value, (list, tuple)):
            raise ValueError("expect keys must not be an empty list")
        raise TypeError("expect keys must be a dotted path or a list of dotted paths")
    out = []
    for path in value:
        if not isinstance(path, str):
            raise TypeError("expect keys must be a dotted path or a list of dotted paths")
        parts = path.split(".")
        if not all(parts):
            raise ValueError(f'expect keys: "{path}" is not a dotted path (an empty part)')
        out.append((path, tuple(parts)))
    return tuple(out)


def prepare(expect) -> tuple:
    """The rule for one expect= value: (any, all, pattern, keys), each None when not asked for. TypeError or
    ValueError, with a sentence naming the problem, for a value that cannot be one."""
    if isinstance(expect, str):
        return (_texts(expect, "expect"), None, None, None)
    if isinstance(expect, (list, tuple, set, frozenset)):
        return (_texts(expect, "expect"), None, None, None)
    if isinstance(expect, _PATTERN):
        return (None, None, _pattern(expect, "expect"), None)
    if isinstance(expect, dict):
        bad = sorted(str(k) for k in expect if k not in _KEYS)
        if bad:
            raise ValueError(f"expect: unknown key {', '.join(bad)}: valid ones are all, any, pattern, keys")
        if not expect:
            raise ValueError("expect must not be an empty dict: give all, any, pattern or keys")
        return (_texts(expect["any"], "expect any") if "any" in expect else None,
                _texts(expect["all"], "expect all") if "all" in expect else None,
                _pattern(expect["pattern"], "expect pattern") if "pattern" in expect else None,
                _keys(expect["keys"]) if "keys" in expect else None)
    raise TypeError("expect must be a string, a list of strings, a compiled pattern or a dict "
                    "with all, any, pattern or keys")


def _has(data, parts) -> bool:
    for part in parts:
        if isinstance(data, dict):
            if part not in data:
                return False
            data = data[part]
        elif isinstance(data, list):
            if not part.isdigit() or not part.isascii() or int(part) >= len(data):
                return False
            data = data[int(part)]
        else:
            return False
    return data is not None


def parse_json(text: str):
    """The JSON value of a body, or _NOT_JSON."""
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        return _NOT_JSON


def _quoted(items) -> str:
    return ", ".join(f'"{v}"' for v in items)


def _key_word(items) -> str:
    return "keys" if len(items) > 1 else "key"


class _Haystack:
    """Is a folded text in lower(page) with runs of whitespace as one space? Exact, and fast for ASCII texts: lower()
    of a page with other characters costs ~5 ns a character, so an ASCII text is looked for in the page's UTF-8 bytes
    first (as received: found there, it is found), then in those bytes lowered (bytes.lower() changes only A-Z, as
    str.lower() does on ASCII). Only a page holding U+0130 or U+212A, whose lower() is or holds an ASCII letter, takes
    the exact path for a text not found that way."""

    def __init__(self, text: str, utf8=None) -> None:
        self.text, self.raw = text, utf8
        self.low_bytes = self.special = self.low = self.spaced = None

    def has(self, item: tuple) -> bool:
        _, folded, plain, spaced_rx = item
        if plain is not None or spaced_rx is not None:
            if self.raw is None:
                self.raw = self.text.encode("utf-8", "surrogatepass")
            if plain is not None and plain in self.raw:
                return True
            if self.low_bytes is None:
                self.low_bytes = self.raw.lower()
            if (plain in self.low_bytes) if plain is not None else spaced_rx.search(self.low_bytes):
                return True
            if self.special is None:
                self.special = any(c in self.raw for c in _TO_ASCII)
            if not self.special:
                return False
        if self.low is None:
            self.low = self.text.lower()
        if " " not in folded:
            return folded in self.low
        if self.spaced is None:
            self.spaced = _WS.sub(" ", self.low)
        return folded in self.spaced


def missing(rule: tuple, text: str, data=_UNPARSED, utf8=None) -> list:
    """What the page lacks, one phrase per failed part (empty: everything expected is there). data: the parsed JSON
    body when the caller has it already; else the text is parsed when keys are asked for. utf8: the text's exact
    UTF-8 bytes, when the caller has them (saves encoding it)."""
    want_any, want_all, pattern, keys = rule
    gaps = []
    if want_any or want_all:
        found = _Haystack(text, utf8).has
        if want_any and not any(found(t) for t in want_any):
            gaps.append(("none of " if len(want_any) > 1 else "") + _quoted(t[0] for t in want_any))
        if want_all:
            lost = [t[0] for t in want_all if not found(t)]
            if lost:
                gaps.append(_quoted(lost))
    if pattern is not None and not pattern.search(text):
        gaps.append(f"no match for /{pattern.pattern}/")
    if keys:
        if data is _UNPARSED:
            data = parse_json(text.strip())
        if data is _NOT_JSON:
            gaps.append(f"{_key_word(keys)} {_quoted(p for p, _ in keys)} (the body is not JSON)")
        else:
            lost = [p for p, parts in keys if not _has(data, parts)]
            if lost:
                gaps.append(f"{_key_word(lost)} {_quoted(lost)}")
    return gaps


def apply(result, rule: tuple, text: str, data=_UNPARSED, utf8=None):
    """Fill result.expected; an "ok" page that lacks the content becomes missing_content (high, drop); any other
    verdict stays, with the signal added. Returns the result."""
    from .page import Signal
    gaps = missing(rule, text, data, utf8)
    result.expected = not gaps
    if gaps:
        detail = "; ".join(gaps)
        if len(detail) > REASON_CAP:
            detail = detail[:REASON_CAP - 3] + "..."
        result.signals.append(Signal("expect-missing", "missing_content", detail))
        if result.verdict == "ok":
            result.verdict, result.vendor = "missing_content", None
            result.reason = f"expected content missing: {detail}"
            result.confidence, result.action = "high", "drop"
    return result
