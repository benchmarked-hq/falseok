"""Page check: is this "200 OK" page real content, or a block page in disguise?"""
from __future__ import annotations

import gzip
import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from importlib import resources
from typing import List, Optional, Union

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
VERDICTS = ["ok", "not_html", *PRIORITY, "http_error"]

# A rule without its own max_text only counts on pages with at most this much visible text.
# Real block pages measured so far carry 0 to ~2,000 characters; real content pages carry far more.
DEFAULT_MAX_TEXT = 3000

# Measured on 530 real pages: real content under 300 characters of text came with at most 19 scripts, while
# apps that never rendered (only their menu or footer visible) came with 24 to 52.
SHELL_TEXT = 300
SHELL_SCRIPTS = 20

_SKIP_TAGS = {"script", "style", "noscript", "template"}
_MOUNT_IDS = {"root", "app", "__next", "__nuxt", "svelte", "main-app"}
# Tags that break a line in a browser: text on both sides must not glue together.
_BLOCK_TAGS = {
    "address", "article", "aside", "blockquote", "body", "br", "button", "dd", "details", "dialog", "div", "dl",
    "dt", "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header",
    "hr", "html", "img", "input", "label", "legend", "li", "main", "nav", "ol", "option", "p", "pre", "section",
    "select", "summary", "table", "tbody", "td", "textarea", "tfoot", "th", "thead", "title", "tr", "ul",
}
# Seeing one of these inside an <svg> means the svg was never closed.
_SVG_BREAKERS = {"body", "main", "article", "section", "p", "div", "h1", "h2", "h3", "ul", "table", "footer"}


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

    @property
    def ok(self) -> bool:
        return self.verdict == "ok"

    def to_dict(self) -> dict:
        return {
            "verdict": self.verdict,
            "reason": self.reason,
            "vendor": self.vendor,
            "title": self.title,
            "text_length": self.text_length,
            "signals": [s.__dict__ for s in self.signals],
        }


class _Reader(HTMLParser):
    """Reads the page roughly as a browser shows it: the title, the visible text, a few counts."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: List[str] = []
        self.title_done = False
        self.text_parts: List[str] = []
        self.skip = 0
        self.svg = 0
        self.in_title = False
        self.scripts = 0
        self.password_inputs = 0
        self.mount_point = False

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if self.svg and tag in _SVG_BREAKERS:
            self.svg = 0
        if tag == "svg":
            self.svg += 1
        if tag == "title" and not self.svg and not self.title_done:
            self.in_title = True
        if tag == "script":
            self.scripts += 1
        if tag == "input" and a.get("type", "").lower() == "password":
            self.password_inputs += 1
        if a.get("id", "") in _MOUNT_IDS:
            self.mount_point = True
        if tag in _SKIP_TAGS:
            self.skip += 1
        if tag in _BLOCK_TAGS:
            self.text_parts.append(" ")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag == "svg" and self.svg:
            self.svg -= 1

    def handle_endtag(self, tag):
        if tag == "title" and self.in_title:
            self.in_title = False
            self.title_done = True
        if tag == "svg" and self.svg:
            self.svg -= 1
        if tag in _SKIP_TAGS and self.skip:
            self.skip -= 1
        if tag in _BLOCK_TAGS:
            self.text_parts.append(" ")

    def handle_data(self, data):
        if self.in_title:
            self.title_parts.append(data)
        elif not self.skip and not self.svg:
            self.text_parts.append(data)


_PLAIN = str.maketrans({
    "’": "'", "‘": "'", "ʼ": "'", "“": '"', "”": '"',
    " ": " ", "…": "...", "​": "",
})


def _squash(parts: List[str]) -> str:
    # Curly quotes, "…" and non-breaking spaces become plain ones, so "isn’t" matches a rule written as "isn't".
    return re.sub(r"\s+", " ", "".join(parts).translate(_PLAIN)).strip()


def decode_html(data: bytes) -> str:
    """Turn the bytes of a saved page into text: gunzip if needed, then BOM, <meta charset>, UTF-8, cp1252."""
    if data[:2] == b"\x1f\x8b":
        try:
            data = gzip.decompress(data)
        except (OSError, EOFError):
            pass
    if data[:3] == b"\xef\xbb\xbf":
        return data[3:].decode("utf-8", errors="replace")
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    m = re.search(rb"""<meta[^>]+charset=["']?([\w-]+)""", data[:4096], re.I)
    if m:
        try:
            return data.decode(m.group(1).decode("ascii"), errors="replace")
        except LookupError:
            pass
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _looks_binary(text: str) -> bool:
    head = text[:4096]
    if not head:
        return False
    # By share, not by presence: a real page can carry a stray NUL or a broken character.
    bad = sum(1 for c in head if c == "�" or (ord(c) < 32 and c not in "\t\n\r\f"))
    return bad / len(head) > 0.05


def load_signatures(path: Optional[str] = None) -> List[dict]:
    """Load the signature list (the bundled one, or your own JSON file). Raises ValueError on a bad file."""
    if path:
        with open(path, encoding="utf-8") as f:
            try:
                raw = json.load(f)
            except json.JSONDecodeError as e:
                raise ValueError(f"{path}: not valid JSON ({e})") from None
    else:
        raw = json.loads(resources.files("falseok").joinpath("signatures.json").read_text("utf-8"))
    sigs = raw.get("signatures") if isinstance(raw, dict) else raw
    if not isinstance(sigs, list):
        raise ValueError("signatures: expected a list, or an object with a 'signatures' list")
    for n, s in enumerate(sigs):
        where = f"signature #{n + 1} ({s.get('id', 'no id') if isinstance(s, dict) else s!r})"
        if not isinstance(s, dict) or not isinstance(s.get("pattern"), str) or not s["pattern"]:
            raise ValueError(f"{where}: needs a non-empty 'pattern'")
        if s.get("category") not in PRIORITY:
            raise ValueError(f"{where}: 'category' must be one of {', '.join(PRIORITY)}")
        if s.get("in", "text") not in ("title", "text", "html"):
            raise ValueError(f"{where}: 'in' must be title, text or html")
        try:
            s["_rx"] = re.compile(s["pattern"] if s.get("regex") else re.escape(s["pattern"]), re.I)
        except re.error as e:
            raise ValueError(f"{where}: bad regex ({e})") from None
        s.setdefault("id", f"rule-{n + 1}")
    return sigs


_DEFAULT: Optional[List[dict]] = None


def _status(status) -> Optional[int]:
    if status is None:
        return None
    # Lenient on purpose: some HTTP clients report 0 or a string for a failed request; a check must not crash on it.
    try:
        code = int(str(status).strip())
    except (TypeError, ValueError):
        return None
    return code if 100 <= code <= 599 else None


def check_page(
    html: Union[str, bytes],
    status: Optional[int] = None,
    signatures: Optional[List[dict]] = None,
    min_text: int = 150,
) -> PageResult:
    """Return a verdict for one HTML page.

    html: the page, as text or as the raw bytes you received.
    status: the HTTP status you got, if you know it. Strings like "404" work; values outside 100-599 are ignored.
    min_text: below this many characters of visible text, a page counts as empty.
    """
    global _DEFAULT
    if signatures is None:
        if _DEFAULT is None:
            _DEFAULT = load_signatures()
        signatures = _DEFAULT
    status = _status(status)
    if isinstance(html, (bytes, bytearray)):
        html = decode_html(bytes(html))
    raw = html or ""

    if _looks_binary(raw):
        return PageResult("not_html", "binary or compressed data, not an HTML page")

    reader = _Reader()
    try:
        reader.feed(raw)
        reader.close()
    except Exception:  # broken markup: keep what was read so far
        pass
    title = _squash(reader.title_parts)
    text = _squash(reader.text_parts)
    tlen = len(text)

    signals: List[Signal] = []
    for s in signatures:
        if tlen > s.get("max_text", DEFAULT_MAX_TEXT):
            continue
        where = s.get("in", "text")
        hay = title if where == "title" else f"{title} {text}" if where == "text" else raw
        m = s["_rx"].search(hay)
        if m:
            detail = f'{where}: "{m.group(0)[:80]}"'
            signals.append(Signal(s["id"], s["category"], detail, s.get("vendor")))

    if status == 429:
        signals.append(Signal("http-429", "rate_limited", "status 429"))
    if reader.password_inputs and tlen < 1500:
        signals.append(Signal("password-form", "login_wall", f"password field, only {tlen} chars of text"))
    # An app that never rendered: a menu or a footer at most, under a pile of scripts.
    app_shell = tlen < SHELL_TEXT and reader.scripts >= SHELL_SCRIPTS
    if tlen < min_text or app_shell:
        if not raw.strip():
            detail = "the response is empty"
        elif reader.mount_point or reader.scripts:
            detail = f"{tlen} chars of text, {reader.scripts} scripts: an app that never rendered"
        else:
            detail = f"only {tlen} chars of visible text"
        signals.append(Signal("too-little-text", "empty_shell", detail))

    result = PageResult("ok", "no block signal found", signals, None, title, tlen)
    if signals:
        cats = {x.category for x in signals}
        top = next(c for c in PRIORITY if c in cats)
        in_top = [x for x in signals if x.category == top]
        result.verdict = top
        result.reason = f"{in_top[0].id} ({in_top[0].detail})"
        result.vendor = next((x.vendor for x in in_top if x.vendor), None)
    elif status is not None and status >= 400:
        result.verdict = "http_error"
        result.reason = f"HTTP status {status}"
    return result
