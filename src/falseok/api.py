"""API check: is this "200 OK" JSON answer the data, or an error, a block page or nothing at all?

check_api() judges one response from a JSON endpoint and returns the same PageResult as check_page(), with the same
verdict names. It follows documented conventions (RFC 9457/7807 problem details, JSON:API and GraphQL `errors`,
JSend `status`, the usual `error` / `success` / `ok` / numeric `code` envelopes) and is unit-tested; unlike the page
check it has not been benchmarked on a labelled set of real API responses, because none exists.

What it reads, on purpose only near the top: the top-level object and one level down in an envelope key (`response`,
`result`, `meta`, `status`, `header`, `body`), never data rows, so a large payload costs one json.loads() and a few
dictionary lookups.

Input it accepts deliberately:
- a UTF-8 or UTF-16 byte order mark, and gzip/zlib bytes (as check_page does);
- the anti-hijacking prefixes `)]}'`, `while(1);`, `for(;;);` before the JSON (dropped);
- a JSONP wrapper `callback({...});` (unwrapped);
- NaN and Infinity, which are not standard JSON but which common servers write: read as numbers, not an error.
"""
from __future__ import annotations

import json
import math
import re
from typing import List, Optional

from .page import (_LOGIN_TITLE, _PACKED_HEADER, _PACKED_START, PageResult, Signal, _decode, _headers, _looks_binary,
                   _retry_after, _status, _finish, _transport, check_page)

# Keys one level down that wrap a status, not data.
_ENVELOPE = ("response", "result", "meta", "status", "header", "body")
# Keys that hold the error's own words.
_TEXT_KEYS = ("message", "msg", "error_description", "error_message", "errorMessage", "detail", "title", "reason",
              "description", "errmsg", "error")
# Keys that say "this is an error" when they sit beside success: false (with message words, see _error_field).
_ERROR_FIELDS = ("error", "errors", "error_code", "errorCode", "error_message", "errorMessage", "message", "msg",
                 "detail", "reason")
_CODE_KEYS = ("status", "code", "statusCode", "status_code", "httpStatus", "http_status", "errorCode", "error_code")
_RETRY_KEYS = ("retry_after", "retryAfter", "retry-after", "retry_after_seconds", "retryAfterSeconds")
# Scalars allowed beside an empty list in an "empty result" object: counts, paging, and the usual success flags.
_COUNT_KEYS = {"total", "count", "total_count", "totalCount", "totalResults", "total_results", "totalItems",
               "total_items", "size", "length", "num_results", "numResults", "found", "nbHits", "hits_total"}
_PAGING_KEYS = {"page", "pages", "per_page", "perPage", "page_size", "pageSize", "limit", "offset", "start", "next",
                "previous", "prev", "cursor", "next_cursor", "nextCursor", "has_more", "hasMore", "has_next", "hasNext",
                "total_pages", "totalPages", "took", "timed_out", "query", "q", "success", "ok", "status", "message",
                "error", "errors", "code", "version", "api_version", "kind", "type", "object", "url", "self"}
_META_KEYS = {"meta", "links", "_links", "pagination", "paging", "_meta", "page_info", "pageInfo", "headers", "params"}
_COLLECTION_KEYS = {"data", "results", "result", "items", "records", "rows", "hits", "entries", "list", "objects",
                    "nodes", "edges", "value", "values", "content", "products", "docs", "documents", "elements",
                    "response", "payload"}

_HIJACK = re.compile(r"\A(?:\)\]\}'?,?|while\s*\(\s*1\s*\)\s*;|for\s*\(\s*;\s*;\s*\)\s*;)\s*")
_JSONP = re.compile(r"\A(?:/\*\*/\s*)?[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*\s*\((.*)\)\s*;?\s*\Z", re.S)
_HTML = re.compile(r"<(?:!doctype\s+html|html|head|body|title|meta|div|script|h1|p|center|pre|style|iframe|noscript)"
                   r"(?=[\s/>])", re.I)
_CAPTCHA = re.compile(r"captcha|turnstile", re.I)
_CHALLENGE = re.compile(r"\bchallenge\b|\bbot (?:detection|protection)\b|verify (?:that )?you are (?:a )?human|"
                        r"are you a robot", re.I)
_RATE = re.compile(r"\brate[ _-]?limit|\bquota\b|throttl|too many requests|limit exceeded|\brequests? limit", re.I)
_AUTH = re.compile(r"unauthori[sz]ed|unauthenticated|not authenticated|\bauth(?:entication)? required|\blog ?in\b|"
                   r"\bsign ?in\b|\btoken\b|not authed|invalid auth|api[ _-]?key|credential|session (?:expired|invalid)", re.I)
_DENIED = re.compile(r"forbidden|access denied|permission|not allowed|\bblocked\b|\bbanned\b|\bdenied\b", re.I)
_NOT_FOUND = re.compile(r"not[ _-]?found|no such|does not exist|doesn't exist|unknown (?:endpoint|resource|route)",
                        re.I)
_BAD_STATUS = {"error", "fail", "failed", "failure"}


def check_api(body, *, status=None, headers=None, url: Optional[str] = None, final_url: Optional[str] = None,
              empty_is_error: bool = False, expect=None, expect_more: bool = False, now=None) -> PageResult:
    """Return a verdict for one response from a JSON endpoint.

    body: the response as bytes or text, or the JSON you already parsed (a dict or a list).
    status, headers, url, final_url: as for check_page; an error status is read together with the body's own words.
    empty_is_error: an empty answer (null, {}, [], {"data": []}, {"results": [], "total": 0} ...) is "ok" with the
        signal api-empty-result and low confidence by default; True makes it empty_shell (action "retry").
    expect: what a good answer must contain, as for check_page; {"keys": ["data.items", "items.0.id"]} asks for
        dotted paths that exist and are not null in the parsed JSON. An "ok" answer without it is missing_content.
    expect_more: the previous page said there was more (a next cursor, has_next, a total above what was read). An
        "ok" answer that holds no items (see _hollow) is then empty_shell with low confidence, action "retry", signal
        api-empty-after-more: a list that ends early is often a quiet block, but it can also be a list that shrank.
    """
    return _checked(body, None, status=status, headers=headers, url=url, final_url=final_url,
                    empty_is_error=empty_is_error, expect=expect, expect_more=expect_more, now=now)


def _checked(body, seen, *, status=None, headers=None, url=None, final_url=None, empty_is_error: bool = False,
             expect=None, expect_more: bool = False, now=None) -> PageResult:
    """check_api's whole work; seen (a dict, or None) receives the decoded text and the parsed JSON."""
    rule = None
    if expect is not None:
        from .expect import prepare
        rule = prepare(expect)
    if seen is None and (rule is not None or expect_more):
        seen = {}
    code, sent = _status(status), _headers(headers)
    if now is not None and "retry-after" in sent:
        delay = _retry_after(sent, now)
        if delay is not None:
            sent["retry-after"] = str(delay)
    result = _check_api(body, code, sent, url, final_url, empty_is_error, seen)
    # HTML has already gone through check_page. Keep API-specific error envelopes,
    # but never let parsing hide an explicit block or a status on an unreadable body.
    if not any(s.id == "api-html-not-json" for s in result.signals):
        evidence = _transport(None, sent, code)
        if evidence and (evidence.signals or result.content_kind in ("binary", "compressed", "empty")
                         or (result.verdict == "http_error" and result.signals
                             and result.signals[0].id == "api-http-status")):
            if not evidence.signals and result.content_kind == "data":
                evidence.signals.append(Signal("api-http-status", "http_error", f"status {code}"))
            evidence.text_length = result.text_length
            _finish(evidence, code, sent, False, result.content_kind)
            if result.retry_after is not None:
                evidence.retry_after = result.retry_after
                if evidence.action == "retry":
                    evidence.action = "backoff"
            result = evidence
    if expect_more and result.verdict == "ok" and "data" in seen and _hollow(seen["data"]):
        result = _quiet_empty(result, Signal("api-empty-after-more", "empty_shell",
                                             "no items, although the previous page said there were more"))
    if rule is None:
        return result
    from .expect import apply, _UNPARSED
    return apply(result, rule, seen.get("text", ""), seen.get("data", _UNPARSED))


def _quiet_empty(result: PageResult, sig: Signal) -> PageResult:
    """An "ok" answer turned into empty_shell (low confidence, action "retry") by a context signal; any other verdict
    only gets the signal. Never a block verdict: the context makes the empty answer suspect, it does not prove a block."""
    result.signals.append(sig)
    if result.verdict == "ok":
        result.verdict, result.action, result.confidence = "empty_shell", "retry", "low"
        result.reason = f"{sig.id} ({sig.detail})"
    return result


def _positive(val):
    if isinstance(val, str):
        return val.isascii() and val.isdigit() and bool(val.strip("0"))
    return isinstance(val, (int, float)) and not isinstance(val, bool) and val > 0


def _hollow(data) -> bool:
    return _collection_state(data) == "empty"


def _collection_state(data):
    """Only an observed item establishes history. Counts can rule out emptiness."""
    uncertain = False
    stack, saw = [(data, 0)], False
    while stack:
        v, depth = stack.pop()
        if isinstance(v, list):
            if v:
                return "populated"
            saw = True
        elif isinstance(v, dict) and v and depth >= 6:
            uncertain = True
        elif isinstance(v, dict):
            for key, val in v.items():
                if key in _COUNT_KEYS and _positive(val):
                    uncertain = True
                if isinstance(val, (list, dict)):
                    stack.append((val, depth + 1))
    return "empty" if saw and not uncertain else "unknown"


def _check_api(body, code, sent, url, final_url, empty_is_error: bool, seen) -> PageResult:
    """check_api without expect; seen (a dict, or None) receives the decoded text and the parsed JSON."""
    ctype = sent.get("content-type", "").lower()
    packed = bool(_PACKED_HEADER.search(sent.get("content-encoding", "")))
    if isinstance(body, (dict, list)):
        if seen is not None:
            seen["text"], seen["data"] = json.dumps(body, ensure_ascii=False), body
        return _judge(body, code, sent, ctype, empty_is_error, 0)
    if body is None:
        body = b""
    if isinstance(body, (bytes, bytearray)):
        body = bytes(body)
        packed = packed or body.startswith(_PACKED_START)
        text = _decode(body, sent.get("content-type"))[0]
    else:
        text = str(body)
    text = text.lstrip("﻿")
    if seen is not None:
        seen["text"] = text
    stripped = text.strip()
    if not stripped:
        if code == 204 or (code is not None and code < 300 and sent.get("content-length") == "0" and code != 200):
            return _result("ok", "no content, as the status says", [], code, sent, "empty", "keep", "medium")
        sig = Signal("api-empty-body", "empty_shell", "the response is empty")
        return _result("empty_shell", "api-empty-body (the response is empty, JSON was expected)", [sig], code, sent,
                       "empty", "retry", "medium")
    if _looks_binary(stripped):
        sig = Signal("api-not-json", "invalid_payload", "binary or compressed data")
        return _result("invalid_payload", "api-not-json (binary or compressed data, not JSON)", [sig], code, sent,
                       "compressed" if packed else "binary", "decompress" if packed else "drop", "medium")

    if stripped[:1] == "<":
        if _HTML.search(stripped[:2048]):
            return _html(body, code, sent, url, final_url, ctype)
        if code is not None and code >= 400:
            return _error(code, stripped[:300], [], sent, "data", "medium", {})
        sig = Signal("api-not-json", "invalid_payload", "XML or markup where JSON was expected")
        return _result("invalid_payload", "api-not-json (XML or markup where JSON was expected)", [sig], code, sent, "data",
                       "drop", "medium")

    cleaned = _HIJACK.sub("", stripped, count=1)
    try:
        data = _loads(cleaned)
    except ValueError as e:
        m = _JSONP.match(cleaned)
        data = _NOT_PARSED
        if m:
            try:
                data = _loads(m.group(1))
            except ValueError:
                pass
        if data is _NOT_PARSED:
            if code is not None and code >= 400:
                return _error(code, stripped[:300], [], sent, "data", "medium", {})
            pos = getattr(e, "pos", 0) or 0
            cut = cleaned[:1] in "{[\"" and pos >= len(cleaned) - 1
            detail = (f"JSON cut off at character {pos}" if cut
                      else f"not valid JSON ({str(e)[:80]})")
            sig = Signal("api-truncated" if cut else "api-not-json", "invalid_payload", detail)
            return _result("invalid_payload", f"{sig.id} ({detail})", [sig], code, sent, "data", "retry" if cut else "drop",
                           "medium")
    if seen is not None:
        seen["data"] = data
    return _judge(data, code, sent, ctype, empty_is_error, len(text))


_NOT_PARSED = object()


def _result(verdict: str, reason: str, signals: List[Signal], code, sent: dict, kind: str, action: str,
            confidence: str, length: int = 0, retry_after: Optional[float] = None) -> PageResult:
    """One PageResult with every field check_api sets (the page-only fields stay empty)."""
    result = PageResult(verdict, reason, signals, None, "", length)
    result.action, result.confidence, result.content_kind = action, confidence, kind
    result.retry_after = retry_after if retry_after is not None else _retry_after(sent)
    return result


def _html(body, code, headers, url, final_url, ctype: str) -> PageResult:
    """An HTML page where JSON was expected: the page check judges it, and the mismatch is noted."""
    result = check_page(body, status=code, headers=headers, url=url, final_url=final_url)
    note = f'HTML where JSON was expected{" (sent as " + ctype.split(";")[0] + ")" if ctype else ""}'
    result.signals.append(Signal("api-html-not-json", "invalid_payload" if result.ok else result.verdict, note))
    if result.verdict == "ok":
        result.verdict, result.action = "invalid_payload", "drop"
        result.reason = f"api-html-not-json ({note}; no block sign on the page)"
        result.confidence = "low"
    else:
        result.reason = f"{result.reason}; {note}"
    return result


def _judge(data, code, sent: dict, ctype: str, empty_is_error: bool, length: int) -> PageResult:
    """The verdict for a parsed JSON value: an error envelope first, then an error status, then an empty answer."""
    found = _envelope(data, ctype) if isinstance(data, dict) else None
    if found is None and isinstance(data, dict):
        for key in _ENVELOPE:
            inner = data.get(key)
            if isinstance(inner, dict):
                found = _envelope(inner, ctype)
                if found is not None:
                    found = (found[0], f"{key}.{found[1]}", *found[2:])
                    break
    if found is not None:
        sig_id, detail, inner_code, words, confidence, where = found
        use = inner_code if inner_code is not None else (code if code is not None and code >= 400 else None)
        return _error(use, words, [(sig_id, detail)], sent, "data", confidence, where, length, data)
    if code is not None and code >= 400:
        words = _words(data) if isinstance(data, dict) else ""
        return _error(code, words, [], sent, "data", "medium", data if isinstance(data, dict) else {}, length, data)
    if _empty(data, 0):
        sig = Signal("api-empty-result", "empty_shell", f"empty answer: {_short(data)}")
        if empty_is_error:
            return _result("empty_shell", f"api-empty-result ({sig.detail})", [sig], code, sent, "data", "retry",
                           "medium", length)
        return _result("ok", f"an empty answer ({sig.detail})", [sig], code, sent, "data", "keep", "low", length)
    return _result("ok", "JSON with no error sign", [], code, sent, "data", "keep", "medium", length)


def _envelope(d: dict, ctype: str):
    """An error envelope in this object, by the documented conventions: (signal id, detail, code, words, confidence,
    the object holding the words), or None."""
    st = _int(d.get("status"))
    bad = st if st is not None and st >= 400 else None
    if "problem+json" in ctype or (bad and ("title" in d or "type" in d or "detail" in d)):
        return ("api-problem-details", "problem details" + (f", status {bad}" if bad else ""), bad, _words(d), "high", d)
    errors = d.get("errors")
    if errors and isinstance(errors, (list, dict)):
        first = errors[0] if isinstance(errors, list) else errors
        sub = first if isinstance(first, dict) else {"message": first}
        inner = _code(sub)
        partial = "data" in d and d["data"] is not None and not _empty(d["data"], 1)
        n = len(errors)
        detail = f"{n} error{'s' if n != 1 else ''}" + (" beside partial data" if partial else "")
        return ("api-errors", detail, inner, _words(sub) or _words(d), "low" if partial else "medium", sub)
    err = d.get("error")
    if _int(err) is not None and not isinstance(err, bool) and err != 0:
        inner = _int(err) if 400 <= _int(err) <= 599 else _code(d)
        return ("api-error-field", f"error: {err}", inner, _words(d), _pair(d, "medium"), d)
    if err is True or (isinstance(err, str) and err.strip()) or (isinstance(err, dict) and err):
        sub = err if isinstance(err, dict) else d
        inner = _code(err) if isinstance(err, dict) else None
        inner = inner if inner is not None else _code(d)
        shown = "a text" if isinstance(err, str) else ("true" if err is True else "an object")
        words = " | ".join(filter(None, (_words(sub), _words(d) if sub is not d else "")))
        return ("api-error-field", f"error field ({shown})", inner, words, _pair(d, "medium"), d)
    for key in ("success", "ok"):
        if d.get(key) is False:
            return (f"api-{key}-false", f"{key}: false", _code(d), _words(d), _pair(d, "medium"), d)
    st_text = d.get("status")
    if isinstance(st_text, str) and st_text.strip().lower() in _BAD_STATUS:
        return ("api-status-error", f"status: {st_text[:20]}", _code(d), _words(d), "medium", d)
    inner = _code(d)
    if inner is not None and inner >= 400 and d.get("success") is not True and d.get("ok") is not True:
        words = _words(d)
        # A bare number could be a field of the record (a product code): only an envelope-sized object, or one that
        # carries an error message beside it (a title is no message), counts.
        if len(d) <= 4 or _words({k: v for k, v in d.items() if k != "title"}):
            if not any(k in _COLLECTION_KEYS and v not in (None, [], {}, "") for k, v in d.items()):
                return ("api-error-code", f"code {inner} in the body", inner, words, "medium" if words else "low", d)
    return None


def _pair(d: dict, otherwise: str) -> str:
    """High for the unambiguous case: success: false (or ok: false) together with an error field; else `otherwise`."""
    if d.get("success") is False or d.get("ok") is False:
        if any(d.get(k) not in (None, "", [], {}, False, 0) for k in _ERROR_FIELDS):
            return "high"
    return otherwise


def _loads(text: str):
    """json.loads, with JSON nested too deep for the parser reported as a ValueError (as unparseable JSON)."""
    try:
        return json.loads(text)
    except RecursionError:
        raise json.JSONDecodeError("nested too deep", text, 0) from None


def _int(v) -> Optional[int]:
    """A whole number from a number or a string of digits (as JSON:API writes "404"); None otherwise, booleans too."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, str) and v.strip().isascii() and v.strip().isdigit() and len(v.strip()) == 3:
        return int(v)
    return None


def _code(d) -> Optional[int]:
    """An HTTP-like error code (400-599) from the usual keys of this object. Strings count only as `status`: a string
    `code` is an application or product code, not an HTTP one."""
    if not isinstance(d, dict):
        return None
    for key in _CODE_KEYS:
        v = d.get(key)
        if isinstance(v, str) and key != "status":
            continue
        n = _int(v)
        if n is not None and 400 <= n <= 599:
            return n
    return None


def _words(d: dict) -> str:
    """The error's own words in this object, joined (at most a few hundred characters)."""
    parts = []
    for key in _TEXT_KEYS + ("type", "code", "error_code", "errorCode", "status"):
        v = d.get(key)
        if isinstance(v, str) and v.strip():
            parts.append(v.strip()[:200])
        elif isinstance(v, dict):
            parts.extend(x.strip()[:200] for x in (v.get("message"), v.get("type"), v.get("code"), v.get("reason"))
                         if isinstance(x, str) and x.strip())
    return " | ".join(parts)[:600]


def _retry_field(*objs) -> Optional[float]:
    """Seconds to wait from a retry-after field of the body, if one says so."""
    for o in objs:
        if not isinstance(o, dict):
            continue
        for key in _RETRY_KEYS:
            v = o.get(key)
            n = None
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0:
                try:
                    n = float(v)
                except OverflowError:
                    n = None
            elif isinstance(v, str) and re.fullmatch(r"\d+(?:\.\d+)?", v.strip(), re.ASCII):
                n = float(v)
            if n is not None and math.isfinite(n):  # 1e999, huge integers and NaN count as absent
                return n
    return None


def _error(code, words: str, found: list, sent: dict, kind: str, confidence: str, where, length: int = 0,
           data=None) -> PageResult:
    """Map an error (its code and its words) to the closest page verdict, with its action."""
    bare_status = not found and not words
    if not found:
        found = [("api-http-status", f"status {code}" if code is not None else "error status")]
    if words:
        words = words.replace("_", " ")
    if bare_status:
        verdict, action = "http_error", "drop"  # _checked applies the shared HTTP decision
    elif _CAPTCHA.search(words):
        verdict, action = "captcha", "stop"
    elif _CHALLENGE.search(words):
        verdict, action = "challenge", "stop"
    elif code == 429 or _RATE.search(words):
        verdict, action = "rate_limited", "backoff"
    elif code in (401, 407):
        verdict, action = "login_wall", "stop"
    elif code == 403:
        verdict, action = ("login_wall" if _AUTH.search(words) and not _DENIED.search(words) else "soft_block"), "stop"
    elif code in (404, 410):
        verdict, action = "soft_404", "drop"
    elif code is None and (_AUTH.search(words) or _LOGIN_TITLE.search(words)):
        verdict, action = "login_wall", "stop"
    elif code is None and _DENIED.search(words):
        verdict, action = "soft_block", "stop"
    elif code is None and _NOT_FOUND.search(words):
        verdict, action = "soft_404", "drop"
    else:
        verdict = "http_error"
        action = "retry" if code is None or code >= 500 or code in (408, 425) else "drop"
    retry = _retry_field(where, where.get("error") if isinstance(where, dict) else None, data)
    if retry is None:
        retry = _retry_after(sent)
    if verdict == "http_error" and action == "retry" and retry is not None:
        action = "backoff"
    signals = [Signal(i, verdict, d) for i, d in found]
    head = found[0] if found else ("api-http-status", f"status {code}")
    said = f": {words[:120]}" if words else ""
    return _result(verdict, f"{head[0]} ({head[1]}{said})", signals, code, sent, kind, action, confidence, length, retry)


def _empty(v, depth: int) -> bool:
    """True for an answer that holds nothing: null, "", [], {}, or an object whose only collections are empty and
    whose other keys are counts at 0, paging or success flags (a record with an empty field is not empty)."""
    if v is None or v == "" or v == [] or v == {}:
        return True
    if not isinstance(v, dict) or depth > 2:
        return False
    saw = False
    for key, val in v.items():
        if key in _META_KEYS:
            continue
        if isinstance(val, list):
            if val:
                return False
            saw = True
        elif isinstance(val, dict):
            if not _empty(val, depth + 1):
                return False
            saw = True
        elif key in _COLLECTION_KEYS and val is None:
            saw = True
        elif key in _COUNT_KEYS:
            if _positive(val):
                return False
        elif key not in _PAGING_KEYS:
            return False
    return saw


def _short(data) -> str:
    """The empty answer as a short text, for the signal."""
    try:
        return json.dumps(data, ensure_ascii=False)[:80]
    except (TypeError, ValueError):
        return type(data).__name__
