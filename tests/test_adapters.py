"""check_response: the response objects of common HTTP clients give the same result as check_page called by hand."""
import http.server
import threading
import unittest
import urllib.error
import urllib.request
import warnings
from pathlib import Path

import falseok
from falseok import SiteMemory, check_page, check_response

PAGES = Path(__file__).parent / "pages"
ARTICLE = ("<html><head><title>Garden notes</title></head><body><main><h1>Garden notes</h1>"
           + "<p>Plant the tomatoes after the last frost and water them deeply twice a week in summer.</p>" * 8
           + "</main></body></html>")
LOGIN = ("<html><head><title>Sign in</title></head><body><form><input name=user>"
         "<input type=password name=pw><button>Sign in</button></form></body></html>")


def same(a, b):
    return a.to_dict() == b.to_dict()


class Obj:
    """A plain object with the given attributes."""

    def __init__(self, **kw):
        self.__dict__.update(kw)


class FakeRequests:
    """requests.Response: .content bytes, .status_code int, .headers CaseInsensitiveDict (a mapping), .url str,
    .history list of earlier Response objects (each with .url), .request PreparedRequest with .url."""

    def __init__(self, content, status_code, headers, url, history=(), request_url=None):
        self.content, self.status_code, self.headers, self.url = content, status_code, headers, url
        self.history = list(history)
        self.request = Obj(url=request_url or url)


class URL:
    """httpx.URL / yarl.URL: an object whose str() is the address."""

    def __init__(self, s):
        self.s = s

    def __str__(self):
        return self.s


class FakeHttpx:
    """httpx.Response: .content bytes, .status_code, .headers (mapping), .url httpx.URL, .history list of Response,
    .request httpx.Request with .url httpx.URL."""

    def __init__(self, content, status_code, headers, url, history=()):
        self.content, self.status_code, self.headers, self.url = content, status_code, headers, URL(url)
        self.history = list(history)
        self.request = Obj(url=URL(url))


class StreamReader:
    """aiohttp.StreamReader: not bytes."""


class FakeAiohttp:
    """aiohttp.ClientResponse: .status, .headers CIMultiDictProxy (mapping), .url yarl.URL, .history tuple of
    ClientResponse, .request_info with .url, .content a StreamReader, async .read()."""

    def __init__(self, status, headers, url, history=(), asked=None):
        self.status, self.headers, self.url, self.history = status, headers, URL(url), tuple(history)
        self.request_info = Obj(url=URL(asked or url), real_url=URL(asked or url))
        self.content = StreamReader()

    async def read(self):
        return b"never"


class FakeUrllib3:
    """urllib3.HTTPResponse: .data bytes, .status, .headers HTTPHeaderDict (mapping), .url (2.x) / .geturl(),
    .retries Retry with .history tuple of RequestHistory(method, url, error, status, redirect_location)."""

    def __init__(self, data, status, headers, url, history=()):
        self.data, self.status, self.headers, self.url = data, status, headers, url
        self.retries = Obj(history=tuple(Obj(method="GET", url=h, error=None, status=302, redirect_location=url)
                                         for h in history))


class ScrapyHeaders(dict):
    """scrapy.http.Headers: bytes names -> list of bytes values."""


class FakeScrapy:
    """scrapy.http.Response: .body bytes, .status, .headers (bytes -> [bytes]), .url str, .request Request with .url
    and .meta (the redirect middleware stores the earlier addresses in meta["redirect_urls"])."""

    def __init__(self, body, status, headers, url, redirect_urls=None):
        self.body, self.status, self.url = body, status, url
        self.headers = ScrapyHeaders({k.encode(): [v.encode()] for k, v in headers.items()})
        meta = {"redirect_urls": list(redirect_urls)} if redirect_urls else {}
        self.request = Obj(url=url, meta=meta)


class FakeHTTPResponse:
    """http.client.HTTPResponse as urllib.request returns it: .read(), .status, .code, .headers HTTPMessage, .url,
    .geturl(); no redirect history."""

    def __init__(self, data, status, headers, url):
        self._data, self.status, self.code, self.headers, self.url = data, status, status, headers, url

    def read(self):
        data, self._data = self._data, b""
        return data

    def geturl(self):
        return self.url


HEAD = {"Content-Type": "text/html; charset=utf-8", "Server": "nginx"}
START, LOGIN_URL = "https://shop.example/item/42", "https://shop.example/login?next=/item/42"


class Fakes(unittest.TestCase):
    def expect(self, resp, html, status, headers, url, final_url, **opts):
        by_hand = check_page(html, status=status, headers=headers, url=url, final_url=final_url, **opts)
        got = check_response(resp, **opts)
        self.assertEqual(got.to_dict(), by_hand.to_dict())
        return got

    def test_requests_redirect_to_login(self):
        first = Obj(url=START)
        resp = FakeRequests(LOGIN.encode(), 200, HEAD, LOGIN_URL, history=[first], request_url=LOGIN_URL)
        got = self.expect(resp, LOGIN.encode(), 200, HEAD, START, LOGIN_URL)
        self.assertEqual(got.verdict, "login_wall")

    def test_requests_no_redirect(self):
        resp = FakeRequests(ARTICLE.encode(), 200, HEAD, START)
        self.assertEqual(self.expect(resp, ARTICLE.encode(), 200, HEAD, START, START).verdict, "ok")

    def test_httpx(self):
        resp = FakeHttpx(LOGIN.encode(), 200, HEAD, LOGIN_URL, history=[Obj(url=URL(START))])
        self.expect(resp, LOGIN.encode(), 200, HEAD, START, LOGIN_URL)

    def test_aiohttp_needs_body(self):
        resp = FakeAiohttp(200, HEAD, LOGIN_URL, history=[Obj(url=URL(START))])
        with warnings.catch_warnings():
            warnings.simplefilter("error")  # a coroutine left unawaited would warn
            with self.assertRaisesRegex(TypeError, "body="):
                check_response(resp)
        got = check_response(resp, LOGIN.encode())
        self.assertEqual(got.to_dict(), check_page(LOGIN.encode(), status=200, headers=HEAD, url=START,
                                                   final_url=LOGIN_URL).to_dict())

    def test_aiohttp_no_history_uses_request_info(self):
        resp = FakeAiohttp(200, HEAD, LOGIN_URL, asked=START)
        got = check_response(resp, body=LOGIN)
        self.assertTrue(same(got, check_page(LOGIN, status=200, headers=HEAD, url=START, final_url=LOGIN_URL)))

    def test_urllib3(self):
        resp = FakeUrllib3(LOGIN.encode(), 200, HEAD, LOGIN_URL, history=[START])
        self.expect(resp, LOGIN.encode(), 200, HEAD, START, LOGIN_URL)

    def test_scrapy(self):
        resp = FakeScrapy(LOGIN.encode(), 200, HEAD, LOGIN_URL, redirect_urls=[START])
        self.expect(resp, LOGIN.encode(), 200, HEAD, START, LOGIN_URL)

    def test_scrapy_repeated_header(self):
        resp = FakeScrapy(b"x", 200, {}, START)
        resp.headers = ScrapyHeaders({b"Set-Cookie": [b"a=1", b"b=2"], b"Content-Type": [b"text/plain"]})
        self.expect(resp, b"x", 200, {"set-cookie": "a=1, b=2", "content-type": "text/plain"}, START, START)

    def test_http_client(self):
        resp = FakeHTTPResponse(ARTICLE.encode(), 200, HEAD, START)
        got = check_response(resp)
        self.assertTrue(same(got, check_page(ARTICLE.encode(), status=200, headers=HEAD, final_url=START)))
        self.assertEqual(resp.read(), b"")  # read() was used: nothing else holds the body

    def test_explicit_values_win(self):
        resp = FakeRequests(LOGIN.encode(), 200, HEAD, LOGIN_URL, history=[Obj(url=START)])
        got = check_response(resp, "<p>other</p>", url="https://a.example/", status=503, final_url="https://a.example/",
                             headers={}, min_text=10)
        self.assertTrue(same(got, check_page("<p>other</p>", status=503, headers={}, url="https://a.example/",
                                             final_url="https://a.example/", min_text=10)))

    def test_none_means_read_it(self):
        resp = FakeRequests(LOGIN.encode(), 200, HEAD, LOGIN_URL, history=[Obj(url=START)])
        self.assertTrue(same(check_response(resp, None, url=None, status=None, final_url=None, headers=None),
                             check_response(resp)))

    def test_missing_pieces_are_left_out(self):
        got = check_response(Obj(content=ARTICLE))
        self.assertTrue(same(got, check_page(ARTICLE)))

    def test_no_body_is_a_type_error(self):
        for resp in (object(), Obj(content=None), Obj(read=lambda: 5), Obj(read=lambda: 1 / 0), None, 42):
            with self.assertRaisesRegex(TypeError, "pass it as body="):
                check_response(resp)

    def test_raising_properties_are_missing(self):
        class Streamed:
            @property
            def content(self):
                raise RuntimeError("stream consumed")

            @property
            def status_code(self):
                raise RuntimeError("no")

            body = b"<p>hi</p>"
        self.assertTrue(same(check_response(Streamed()), check_page(b"<p>hi</p>")))

    def test_unknown_option_still_errors(self):
        with self.assertRaises(TypeError):
            check_response(Obj(content=b""), nope=1)

    def test_lazy_export(self):
        self.assertIn("check_response", dir(falseok))
        self.assertIn("check_response", falseok.__all__)
        self.assertIs(falseok.check_response, check_response)

    def test_stored_pages(self):
        """50 cases from the stored pages (19 pages x 3 response shapes), each equal to check_page by hand."""
        pages = sorted(PAGES.glob("*.html"))
        self.assertGreaterEqual(len(pages), 17)
        cases = []
        for i, path in enumerate(pages):
            raw = path.read_bytes()
            cases.append((FakeRequests(raw, 200, HEAD, START), raw, 200, HEAD, START, START))
            cases.append((FakeScrapy(raw, 200, HEAD, LOGIN_URL, redirect_urls=[START]), raw, 200,
                          {k.lower(): v for k, v in HEAD.items()}, START, LOGIN_URL))
            hdr = {"Content-Type": "text/html"}
            cases.append((FakeUrllib3(raw, 404 if i % 2 else 200, hdr, START + "/x"), raw, 404 if i % 2 else 200, hdr,
                          START + "/x", START + "/x"))
        cases = cases[:50]
        self.assertEqual(len(cases), 50)
        for resp, raw, status, headers, url, final_url in cases:
            with self.subTest(resp=type(resp).__name__):
                self.assertEqual(check_response(resp).to_dict(),
                                 check_page(raw, status=status, headers=headers, url=url, final_url=final_url).to_dict())


    def test_url_objects_in_a_loop(self):
        """.url objects that lead back to one already seen (or go on and on) are a TypeError, never a RecursionError."""
        a, b = Obj(), Obj()
        a.url, b.url = b, a
        endless = type("Endless", (), {"url": property(lambda self: type(self)())})()
        for bad in (a, endless):
            with self.assertRaisesRegex(TypeError, "could not read an address: its .url objects go round in a loop"):
                check_response(FakeRequests(ARTICLE.encode(), 200, HEAD, bad))
        deep = Obj(url=Obj(url=URL(START)))  # a few levels are fine
        self.assertEqual(check_response(FakeRequests(ARTICLE.encode(), 200, HEAD, deep, request_url=START)).to_dict(),
                         check_page(ARTICLE.encode(), status=200, headers=HEAD, url=START, final_url=START).to_dict())


class Memory(unittest.TestCase):
    def test_site_memory(self):
        a, b = SiteMemory(), SiteMemory()
        for path in ("/", "/a/b/c", "/x/y/z"):
            resp = FakeRequests(ARTICLE.encode(), 200, HEAD, "https://m.example" + path)
            self.assertEqual(a.check_response(resp).to_dict(),
                             b.check_page(ARTICLE.encode(), status=200, headers=HEAD, url="https://m.example" + path,
                                          final_url="https://m.example" + path).to_dict())
        self.assertEqual(a.to_dict(), b.to_dict())

    def test_learn_option(self):
        mem = SiteMemory()
        mem.check_response(FakeRequests(ARTICLE.encode(), 200, HEAD, "https://m.example/"), learn=False)
        self.assertEqual(len(mem), 0)


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/old":
            self.send_response(302)
            self.send_header("Location", "/login")
            self.end_headers()
            return
        body, code = {"/page": (ARTICLE, 200), "/login": (LOGIN, 200)}.get(self.path, ("<h1>Not found</h1>", 404))
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class RealClients(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_requests(self):
        try:
            import requests
        except ImportError:
            self.skipTest("requests not installed")
        with requests.Session() as s:
            s.trust_env = False
            for path, verdict in (("/page", "ok"), ("/old", "login_wall"), ("/nothing", "empty_shell")):
                resp = s.get(self.base + path)
                got = check_response(resp)
                hand = check_page(resp.content, status=resp.status_code, headers=resp.headers, url=self.base + path,
                                  final_url=resp.url)
                self.assertEqual(got.to_dict(), hand.to_dict())
                self.assertEqual(got.verdict, verdict, path)

    def test_urllib(self):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for path in ("/page", "/old"):
            with opener.open(self.base + path) as resp:
                raw = resp.read()
                status, headers, final = resp.status, resp.headers, resp.url
            with opener.open(self.base + path) as resp:
                got = check_response(resp)
            self.assertEqual(got.to_dict(),
                             check_page(raw, status=status, headers=headers, final_url=final).to_dict())
        # The redirect is only seen when the first address is given: urllib keeps no history.
        with opener.open(self.base + "/old") as resp:
            got = check_response(resp, url=self.base + "/old")
        self.assertEqual(got.verdict, "login_wall")
        with self.assertRaises(urllib.error.HTTPError) as err:
            opener.open(self.base + "/nothing")
        got = check_response(err.exception)
        err.exception.close()
        self.assertFalse(got.ok)
        self.assertEqual(got.to_dict(), check_page(b"<h1>Not found</h1>", status=404, headers=err.exception.headers,
                                                   final_url=self.base + "/nothing").to_dict())


if __name__ == "__main__":
    unittest.main()
