"""check_page from an HTTP client's response object: the body, status, headers and both addresses are read from it.

Duck-typed: no client library is imported. Known shapes: requests, httpx, aiohttp (body must be passed: reading is
async), urllib.request / http.client, urllib3 and scrapy. Anything given explicitly wins over what is read.
"""
from typing import Optional

from .page import PageResult, check_page

_BYTES = (bytes, bytearray, memoryview, str)
_HOPS = 20  # .url objects followed from one address object before giving up


def _get(obj, name):
    """obj.name, or None when it is missing or reading it fails (a property may raise)."""
    try:
        return getattr(obj, name, None)
    except Exception:
        return None


def _addr(value) -> Optional[str]:
    """An address as text, from a string, bytes, a URL object (httpx, yarl) or anything with a .url (followed at most
    _HOPS times; .url objects that lead back to one already seen, or further: TypeError)."""
    seen = []
    while value is not None and not isinstance(value, (str, bytes, bytearray)):
        inner = _get(value, "url")
        if inner is None or inner is value or callable(inner):
            value = str(value)
            break
        seen.append(value)
        if len(seen) > _HOPS or any(inner is s for s in seen):
            raise TypeError(f"check_response could not read an address: its .url objects go round in a loop "
                            f"(or more than {_HOPS} deep)")
        value = inner
    if value is None:
        return None
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).decode("utf-8", "replace") or None
    return value or None


def _first(seq):
    """The first item of a non-empty list or tuple, else None."""
    return seq[0] if isinstance(seq, (list, tuple)) and seq else None


def _body(resp):
    """The response body: .content, .body or .data when they hold bytes or text, else .read() (sync only)."""
    for name in ("content", "body", "data"):
        value = _get(resp, name)
        if isinstance(value, _BYTES):
            return bytes(value) if isinstance(value, memoryview) else value
    read = _get(resp, "read")
    if callable(read):
        try:
            value = read()
        except Exception:
            value = None
        if hasattr(value, "__await__"):
            close = _get(value, "close")
            if callable(close):
                close()  # a coroutine that is never awaited would warn
            value = None
        if isinstance(value, _BYTES):
            return bytes(value) if isinstance(value, memoryview) else value
    raise TypeError("check_response could not read a body from this response; pass it as body= "
                    "(for example body=await resp.read() with aiohttp)")


def _status(resp):
    for name in ("status_code", "status", "code"):
        value = _get(resp, name)
        if value is not None and not callable(value):
            return value
    return None


def _headers(resp):
    """The headers object as is; scrapy's (name -> list of bytes values) becomes a list of pairs."""
    headers = _get(resp, "headers")
    if headers is None:
        return None
    items = _get(headers, "items")
    if not callable(items):
        return headers
    try:
        pairs = list(items())
    except Exception:
        return headers
    if not any(isinstance(p, tuple) and len(p) == 2 and isinstance(p[1], (list, tuple)) for p in pairs):
        return headers
    out = []
    for pair in pairs:
        if isinstance(pair, tuple) and len(pair) == 2:
            name, values = pair
            for value in (values if isinstance(values, (list, tuple)) else [values]):
                out.append((name, value))
    return out


def _final_url(resp):
    value = _get(resp, "url")
    if value is None or callable(value):
        geturl = _get(resp, "geturl")
        try:
            value = geturl() if callable(geturl) else None
        except Exception:
            value = None
    return _addr(value)


def _first_url(resp):
    """The address first asked for: the start of the redirect history, else the request's address."""
    first = _first(_get(resp, "history"))  # requests, httpx, aiohttp
    if first is None:
        first = _first(_get(_get(resp, "retries"), "history"))  # urllib3
    request = _get(resp, "request")
    if first is None:
        meta = _get(request, "meta")  # scrapy
        if isinstance(meta, dict):
            first = _first(meta.get("redirect_urls"))
    if first is None:
        first = _get(request, "url")  # requests, httpx, scrapy
    if first is None:
        first = _get(_get(resp, "request_info"), "url")  # aiohttp
    return _addr(first)


def response_values(resp, body=None, *, url=None, **options) -> tuple:
    """(body, check_page options) read from resp; explicit values win, a piece that is missing is left out."""
    if body is None:
        body = _body(resp)
    elif isinstance(body, memoryview):  # check_page takes bytes, bytearray or text
        body = bytes(body)
    found = {"status": _status(resp), "headers": _headers(resp),
             "url": url if url is not None else _first_url(resp), "final_url": _final_url(resp)}
    for name, value in found.items():
        if options.get(name) is None and value is not None:
            options[name] = value
    return body, {k: v for k, v in options.items() if not (k in found and v is None)}


def check_response(resp, body=None, *, url=None, **options) -> PageResult:
    """check_page for an HTTP client's response: body, status, headers, url (the address first asked for) and
    final_url (where the redirects ended) are read from resp. Works with requests, httpx, aiohttp, urllib.request,
    urllib3 and scrapy responses without importing any of them.

    body: the page, when the response cannot give it (aiohttp: body=await resp.read()). url and any check_page option
    (status, headers, final_url, min_text, ...) given here win over what is read. A missing piece is not passed.
    TypeError when no body can be found.
    """
    html, kw = response_values(resp, body, url=url, **options)
    kw = {k: list(v) if hasattr(v, "__next__") else v for k, v in kw.items()}  # read twice below
    return json_error(check_page(html, **kw), html, kw)


def json_error(result: PageResult, body, options: dict) -> PageResult:
    """result, or check_api's verdict when an "ok" body is JSON that carries an error ({"error": "rate limit"})."""
    if not result.ok or result.content_kind != "data":
        return result
    from .api import check_api
    from .page import _allowed, _names
    api = check_api(body, **{k: options[k] for k in ("status", "headers", "url", "final_url", "now") if k in options})
    off = _names(options["disable_ids"], "disable_ids") if options.get("disable_ids") is not None else ()
    allowed = _allowed(options["allow_categories"]) if options.get("allow_categories") else ()
    if api.ok or api.verdict == "invalid_payload" or api.verdict in allowed or any(s.id in off for s in api.signals):
        return result
    if result.expected is not None:
        api.expected = result.expected
    return api


def check_api_response(resp, body=None, **options) -> PageResult:
    """Apply check_api with the response fields read by check_response."""
    from .api import check_api
    data, kw = response_values(resp, body, **options)
    return check_api(data, **kw)
