"""Loaded by `falseok run` in every Python process of the command it starts (through PYTHONPATH).

Each HTTP response the scraper reads is copied to one file in FALSEOK_RUN_DIR; the falseok process judges it there. The
scraper's own response is not touched, nothing is judged here, and an error in here never reaches the scraper.
Followed: requests, httpx, aiohttp, curl_cffi, urllib3 (PoolManager), urllib.request, impit, scrapy and playwright.
"""
import atexit
import importlib.abc
import importlib.util
import itertools
import json
import os
import re
import sys
import threading
import time

_BOX = os.environ.get("FALSEOK_RUN_DIR")
_LIMIT = 20_000_000  # shortcut: a larger body is only counted as not read, never judged
_FILES = re.compile(r"\s*(?:image|video|audio|font)/(?!svg)|\s*text/(?:css|javascript)"
                    r"|\s*application/(?:(?:x-)?javascript|octet-stream|pdf|zip|gzip|x-gzip|wasm|font)", re.I)
_NAMES = itertools.count()
_COUNT = {"opened": 0, "read": 0}


def _write(meta, body=b""):
    name = os.path.join(_BOX, "%013d-%d-0-%09d" % (time.time() * 1000, os.getpid(), next(_NAMES)))
    with open(name + ".tmp", "wb") as f:
        f.write(json.dumps(meta).encode("utf-8") + b"\n" + body)
    os.rename(name + ".tmp", name + ".rsp")


def _pairs(headers):
    """Headers as [name, value] pairs of text, from a mapping of any client (scrapy: lists of bytes)."""
    out = []
    for name, value in (headers.items() if hasattr(headers, "items") else headers or ()):
        for v in value if isinstance(value, (list, tuple)) else (value,):
            out.append([x.decode("latin-1") if isinstance(x, bytes) else str(x) for x in (name, v)])
    return out


def _wanted(method, status, headers):
    """Whether a response is one to judge: not a redirect, not one without a body, not an image or a script."""
    if str(method).upper() == "HEAD" or status in (204, 205) or not (200 <= status < 300 or status >= 400):
        return False
    return not _FILES.match(next((v for k, v in headers if k.lower() == "content-type"), ""))


def _opened(method, status, headers):
    """Count a response that starts; what is never read to its end is reported as not checked."""
    try:
        _COUNT["opened"] += _wanted(method, status, _pairs(headers))
    except Exception:
        pass


def _read(client, method, url, final, status, headers, body, sent=None):
    """Hand over a response read to its end. url: the address first asked for; sent: the request's body."""
    try:
        headers = _pairs(headers)
        if not _wanted(method, status, headers) or len(body) > _LIMIT:
            return
        if body[:2] == b"\x1f\x8b":  # urllib gives the bytes as they came
            import gzip
            body = gzip.decompress(body)
        _COUNT["read"] += 1
        _write({"client": client, "method": str(method).upper(), "url": str(url), "final_url": str(final or url),
                "status": status, "headers": headers, "sent": None if sent is None else repr(sent)[:10_000]},
               bytes(body))
    except Exception:
        pass


def _tap(chunks, done):
    """The chunks as they come; done(body) after the last one."""
    kept, size = [], 0
    for chunk in chunks:
        size += len(chunk)
        if size <= _LIMIT:
            kept.append(chunk.encode("utf-8") if isinstance(chunk, str) else chunk)
        yield chunk
    if size <= _LIMIT:
        done(b"".join(kept))


async def _atap(chunks, done):
    kept, size = [], 0
    async for chunk in chunks:
        size += len(chunk)
        if size <= _LIMIT:
            kept.append(chunk)
        yield chunk
    if size <= _LIMIT:
        done(b"".join(kept))


def _first(response):
    """The address first asked for: where the response's redirect history starts."""
    history = getattr(response, "history", None)
    return (history[0] if history else response).url


def _requests(adapters):
    build = adapters.HTTPAdapter.build_response
    chunks = adapters.Response.iter_content

    def build_response(self, req, resp):
        r = build(self, req, resp)
        _opened(req.method, r.status_code, r.headers)
        return r

    def iter_content(self, *a, **k):
        fresh, it = not self._content_consumed, chunks(self, *a, **k)
        return _tap(it, lambda body: _read("requests", self.request.method, _first(self), self.url, self.status_code,
                                           self.headers, body, self.request.body)) if fresh and self.request else it
    adapters.HTTPAdapter.build_response, adapters.Response.iter_content = build_response, iter_content


def _httpx(httpx):
    send, asend = httpx.Client.send, httpx.AsyncClient.send
    chunks, achunks = httpx.Response.iter_bytes, httpx.Response.aiter_bytes

    def done(r):
        return lambda body: _read("httpx", r.request.method, _first(r), r.url, r.status_code, r.headers, body,
                                  getattr(r.request, "_content", None))

    def followed(r):  # a response made by hand has no request; one already read gives its body again
        return getattr(r, "_request", None) is not None and not hasattr(r, "_content")

    def iter_bytes(self, *a, **k):
        fresh, it = followed(self), chunks(self, *a, **k)
        return _tap(it, done(self)) if fresh else it

    def aiter_bytes(self, *a, **k):
        fresh, it = followed(self), achunks(self, *a, **k)
        return _atap(it, done(self)) if fresh else it

    def client_send(self, request, **k):
        r = send(self, request, **k)
        _opened(request.method, r.status_code, r.headers)
        return r

    async def async_send(self, request, **k):
        r = await asend(self, request, **k)
        _opened(request.method, r.status_code, r.headers)
        return r
    httpx.Client.send, httpx.AsyncClient.send = client_send, async_send
    httpx.Response.iter_bytes, httpx.Response.aiter_bytes = iter_bytes, aiter_bytes


def _aiohttp(module):
    response = module.ClientResponse
    start, read = response.start, response.read

    async def started(self, *a, **k):
        r = await start(self, *a, **k)
        _opened(self.method, self.status, self.headers)
        return r

    async def whole(self):
        fresh = self._body is None
        body = await read(self)
        if fresh:
            _read("aiohttp", self.method, _first(self), self.url, self.status, self.headers, body)
        return body
    response.start, response.read = started, whole


def _whole(client, r, method, url, sent):
    """A curl_cffi or impit response that came with its whole body."""
    asked = getattr(getattr(r, "request", None), "url", None) or url
    _opened(method, r.status_code, r.headers)
    _read(client, method, asked, r.url, r.status_code, r.headers, r.content, sent)


def _sent(k):
    return [k.get(name) for name in ("data", "json", "content")] if k.get("data") or k.get("json") or k.get("content") \
        else None


def _curl_cffi(module):
    def follow(r, method, url, k):
        if k.get("stream"):
            _opened(method, r.status_code, r.headers)
            r._falseok = (method, url, _sent(k))
        elif not k.get("content_callback"):
            _whole("curl_cffi", r, method, url, _sent(k))
        return r
    send, asend = module.Session.request, module.AsyncSession.request

    def request(self, method, url, *a, **k):
        return follow(send(self, method, url, *a, **k), method, url, k)

    async def arequest(self, method, url, *a, **k):
        return follow(await asend(self, method, url, *a, **k), method, url, k)
    module.Session.request, module.AsyncSession.request = request, arequest
    response = module.Response
    chunks, achunks = response.iter_content, response.aiter_content

    def done(r):
        method, url, sent = r.__dict__.pop("_falseok")
        return lambda body: _read("curl_cffi", method, url, r.url, r.status_code, r.headers, body, sent)

    def iter_content(self, *a, **k):
        it = chunks(self, *a, **k)
        return _tap(it, done(self)) if hasattr(self, "_falseok") else it

    def aiter_content(self, *a, **k):
        it = achunks(self, *a, **k)
        return _atap(it, done(self)) if hasattr(self, "_falseok") else it
    response.iter_content, response.aiter_content = iter_content, aiter_content


def _impit(module):
    def wrap(cls, name, method):
        call = getattr(cls, name)

        def request(self, *a, **k):
            r = call(self, *a, **k)
            how, url = (method, *a[:1]) if method else (a + (k.get("method"), k.get("url")))[:2]
            _whole("impit", r, how, url or k.get("url"), _sent(k))
            return r

        async def arequest(self, *a, **k):
            r = await call(self, *a, **k)
            how, url = (method, *a[:1]) if method else (a + (k.get("method"), k.get("url")))[:2]
            _whole("impit", r, how, url or k.get("url"), _sent(k))
            return r
        setattr(cls, name, arequest if cls is module.AsyncClient else request)
    for cls in (module.Client, module.AsyncClient):
        for name in ("get", "post", "put", "patch", "delete", "options"):
            wrap(cls, name, name.upper())
        wrap(cls, "request", None)


def _urllib3(module):
    manager, inside = module.PoolManager, threading.local()
    send = manager.urlopen

    def urlopen(self, method, url, *a, **k):  # calls itself for every redirect: only the outer call counts
        outer, inside.on = not getattr(inside, "on", False), True
        try:
            r = send(self, method, url, *a, **k)
        finally:
            if outer:
                inside.on = False
        if outer:
            _opened(method, r.status, r.headers)
            if k.get("preload_content", True):
                _read("urllib3", method, url, r.geturl(), r.status, r.headers, r.data, k.get("body"))
        return r
    manager.urlopen = urlopen


def _urllib(module):
    send = module.OpenerDirector.open

    def follow(r, request):
        if not hasattr(r, "status") or not hasattr(r, "isclosed"):
            return  # file:, data: and ftp: addresses
        url, method = (request, "GET") if isinstance(request, str) else (request.full_url, request.get_method())
        again, r._falseok_url = hasattr(r, "_falseok_url"), url
        if again:  # a redirect opens the next address from inside: the outer call knows the one first asked for
            return
        kept, read = [], r.read
        r._falseok = True
        _opened(method, r.status, r.headers)

        def reading(amt=None):
            data = read(amt)
            if amt == 0:
                return data  # says nothing about the end
            kept.append(data)
            if (amt is None or amt < 0 or not data or r.isclosed()) and r._falseok:
                r._falseok = False
                _read("urllib", method, r._falseok_url, r.geturl(), r.status, r.headers, b"".join(kept),
                      getattr(request, "data", None))
            return data
        r.read = reading

    def opened(self, fullurl, *a, **k):
        try:
            r = send(self, fullurl, *a, **k)
        except module.HTTPError as e:
            try:
                follow(e.fp, fullurl)
            except Exception:
                pass
            raise
        try:
            follow(r, fullurl)
        except Exception:
            pass
        return r
    module.OpenerDirector.open = opened


def _scrapy(module):
    enqueue = module.Scraper.enqueue_scrape

    def enqueue_scrape(self, result, request, *a, **k):
        if hasattr(result, "body"):
            asked = (request.meta.get("redirect_urls") or [request.url])[0]
            _opened(request.method, result.status, result.headers)
            _read("scrapy", request.method, asked, result.url, result.status, result.headers, result.body,
                  request.body or None)
        return enqueue(self, result, request, *a, **k)
    module.Scraper.enqueue_scrape = enqueue_scrape


def _playwright(module):
    """The last main document of each page visited, read when the scraper leaves it: a challenge the browser passed has
    been replaced by then. It comes from the network log, so nothing runs in the page and nothing can hang on it."""
    def keep(page, url):
        def on(r):
            try:
                if r.request.is_navigation_request() and r.frame == page.main_frame and not 300 <= r.status < 400:
                    if page._falseok is None:
                        _opened("GET", r.status, r.headers)
                    page._falseok = r
            except Exception:
                pass
        if not hasattr(page, "_falseok_url"):
            page.on("response", on)
        page._falseok, page._falseok_url = None, url

    def taken(page):
        r, page._falseok = getattr(page, "_falseok", None), None
        return r

    def told(page, r, body):
        _read("playwright", "GET", page._falseok_url, r.url, r.status, r.headers, body)

    def leave(page):
        r = taken(page)
        try:
            if r:
                told(page, r, r.body())
        except Exception:
            pass

    async def aleave(page):
        r = taken(page)
        try:
            if r:
                told(page, r, await r.body())
        except Exception:
            pass

    def wrap(cls, name, pages):
        own = getattr(cls, name)

        def call(self, *a, **k):
            for page in pages(self):
                leave(page)
            if name == "goto":
                keep(self, a[0] if a else k.get("url"))
            return own(self, *a, **k)

        async def acall(self, *a, **k):
            for page in pages(self):
                await aleave(page)
            if name == "goto":
                keep(self, a[0] if a else k.get("url"))
            return await own(self, *a, **k)
        setattr(cls, name, acall if module.__name__.startswith("playwright.async") else call)
    wrap(module.Page, "goto", lambda page: [page])
    wrap(module.Page, "close", lambda page: [page])
    wrap(module.BrowserContext, "close", lambda context: context.pages)
    wrap(module.Browser, "close", lambda browser: [p for c in browser.contexts for p in c.pages])


_FOLLOW = {"requests.adapters": _requests, "httpx": _httpx, "aiohttp.client_reqrep": _aiohttp,
           "curl_cffi.requests.session": _curl_cffi, "impit": _impit, "urllib3.poolmanager": _urllib3,
           "urllib.request": _urllib, "scrapy.core.scraper": _scrapy,
           "playwright.sync_api._generated": _playwright, "playwright.async_api._generated": _playwright}


class _Finder(importlib.abc.MetaPathFinder):
    """Follows a client the moment the scraper imports it; nothing is imported that the scraper does not ask for."""

    def find_spec(self, name, path, target=None):
        follow = _FOLLOW.pop(name, None)
        if follow is None:
            return None
        spec = importlib.util.find_spec(name)
        if spec is None or not hasattr(spec.loader, "exec_module"):
            return spec
        load = spec.loader.exec_module

        def exec_module(module):
            load(module)
            try:
                follow(module)
            except Exception as e:
                print("falseok run: cannot follow %s here (%s: %s)" % (name, type(e).__name__, e), file=sys.stderr)
        spec.loader.exec_module = exec_module
        return spec


def _end():
    try:
        if _COUNT["opened"] > _COUNT["read"]:
            _write({"unread": _COUNT["opened"] - _COUNT["read"]})
    except Exception:
        pass


if _BOX and os.path.isdir(_BOX):
    sys.meta_path.insert(0, _Finder())
    atexit.register(_end)

# This file hides the machine's own sitecustomize (the first one on the path wins): load that one too.
_me = sys.modules.pop("sitecustomize", None)
_here = os.path.dirname(os.path.abspath(__file__))
sys.path[:] = [p for p in sys.path if os.path.abspath(p or ".") != _here]
try:
    import sitecustomize  # noqa: E402,F401
except ImportError:
    pass
finally:
    if _me is not None:
        sys.modules["sitecustomize"] = _me
