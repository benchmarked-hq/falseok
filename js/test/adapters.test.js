"use strict";
// checkResponse / checkFetch: client response objects give the same result as checkPage called by hand.
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const http = require("http");
const path = require("path");
const falseok = require("..");

const { checkPage, checkResponse, checkFetch, SiteMemory } = falseok;
const PAGES = path.join(__dirname, "..", "..", "tests", "pages");
const ARTICLE = "<html><head><title>Garden notes</title></head><body><main><h1>Garden notes</h1>"
  + "<p>Plant the tomatoes after the last frost and water them deeply twice a week in summer.</p>".repeat(8)
  + "</main></body></html>";
const LOGIN = "<html><head><title>Sign in</title></head><body><form><input name=user>"
  + "<input type=password name=pw><button>Sign in</button></form></body></html>";
const HEAD = { "content-type": "text/html; charset=utf-8", server: "nginx" };
const START = "https://shop.example/item/42";
const LOGIN_URL = "https://shop.example/login?next=/item/42";

/** undici.request result: { statusCode, headers (plain object, repeated headers as arrays), body (a stream),
 * context: { history: [URL, ...] } (with the redirect interceptor: every address asked, the last one included) }. */
function fakeUndici(statusCode, headers, history) {
  return { statusCode, headers, body: { readable: true }, context: history ? { history: history.map((u) => new URL(u)) } : {} };
}

/** axios response: { data (string, Buffer, ArrayBuffer or parsed JSON), status, statusText, headers (AxiosHeaders:
 * own properties, get(), toJSON()), config: { url, baseURL }, request: (node) ClientRequest with res.responseUrl }. */
function fakeAxios(data, status, headers, config, responseUrl) {
  const h = Object.assign(Object.create({ get(n) { return this[n]; }, toJSON() { return { ...this }; } }), headers);
  return { data, status, statusText: "OK", headers: h, config, request: { res: { responseUrl } } };
}

/** got response (an IncomingMessage): { rawBody (Buffer), body (string), statusCode, headers (plain object),
 * requestUrl (URL), url (string, after redirects), redirectUrls (URL[]) }. */
function fakeGot(raw, statusCode, headers, requestUrl, url) {
  return { rawBody: Buffer.from(raw), body: String(raw), statusCode, headers, requestUrl: new URL(requestUrl), url,
    redirectUrls: url === requestUrl ? [] : [new URL(url)] };
}

test("fetch-shaped Response: body passed, url/status/headers read", () => {
  const res = new Response(LOGIN, { status: 200, headers: HEAD });
  Object.defineProperty(res, "url", { value: LOGIN_URL });
  assert.deepStrictEqual(checkResponse(res, LOGIN), checkPage(LOGIN, { status: 200, headers: res.headers, finalUrl: LOGIN_URL }));
  assert.throws(() => checkResponse(res), /second argument/);
});

test("undici.request", () => {
  const res = fakeUndici(200, HEAD, [START, LOGIN_URL]);
  const got = checkResponse(res, LOGIN);
  assert.deepStrictEqual(got, checkPage(LOGIN, { status: 200, headers: HEAD, url: START, finalUrl: LOGIN_URL }));
  assert.strictEqual(got.verdict, "login_wall");
  assert.throws(() => checkResponse(res), TypeError);
  const plain = fakeUndici(200, { ...HEAD, "set-cookie": ["a=1", "b=2"] });
  assert.deepStrictEqual(checkResponse(plain, ARTICLE),
    checkPage(ARTICLE, { status: 200, headers: { ...HEAD, "set-cookie": "a=1, b=2" } }));
});

test("axios: data, config.url + baseURL, responseUrl", () => {
  const res = fakeAxios(LOGIN, 200, HEAD, { url: "/item/42", baseURL: "https://shop.example/" }, LOGIN_URL);
  assert.deepStrictEqual(checkResponse(res), checkPage(LOGIN, { status: 200, headers: HEAD, url: START, finalUrl: LOGIN_URL }));
  const abs = fakeAxios(Buffer.from(ARTICLE), 200, HEAD, { url: START, baseURL: "https://other.example" }, START);
  assert.deepStrictEqual(checkResponse(abs), checkPage(Buffer.from(ARTICLE), { status: 200, headers: HEAD, url: START, finalUrl: START }));
  const ab = new TextEncoder().encode(ARTICLE).buffer;
  assert.deepStrictEqual(checkResponse(fakeAxios(ab, 200, HEAD, { url: START })),
    checkPage(new Uint8Array(ab), { status: 200, headers: HEAD, url: START }));
  const json = fakeAxios({ a: 1 }, 200, { "content-type": "application/json" }, { url: START });
  assert.deepStrictEqual(checkResponse(json), checkPage('{"a":1}', { status: 200, headers: { "content-type": "application/json" }, url: START }));
});

test("got", () => {
  const res = fakeGot(LOGIN, 200, HEAD, START, LOGIN_URL);
  assert.deepStrictEqual(checkResponse(res), checkPage(Buffer.from(LOGIN), { status: 200, headers: HEAD, url: START, finalUrl: LOGIN_URL }));
});

test("explicit values win; undefined/null mean read it", () => {
  const res = fakeGot(LOGIN, 200, HEAD, START, LOGIN_URL);
  const opts = { status: 503, headers: {}, url: "https://a.example/", finalUrl: "https://a.example/", minText: 10 };
  assert.deepStrictEqual(checkResponse(res, "<p>other</p>", opts), checkPage("<p>other</p>", opts));
  assert.deepStrictEqual(checkResponse(res, null, { status: undefined, url: null }), checkResponse(res));
});

test("missing pieces are left out; no body is a TypeError", () => {
  assert.deepStrictEqual(checkResponse({ data: ARTICLE }), checkPage(ARTICLE));
  for (const bad of [null, undefined, 5, {}, { body: { stream: true } }, { get data() { throw new Error("x"); } }]) {
    assert.throws(() => checkResponse(bad), TypeError);
  }
});

test("an address object without a text form (null prototype) counts as missing", () => {
  const res = fakeGot(ARTICLE, 200, HEAD, START, START);
  res.requestUrl = Object.create(null);
  assert.deepStrictEqual(checkResponse(res), checkPage(Buffer.from(ARTICLE), { status: 200, headers: HEAD, finalUrl: START }));
});

test("50 stored-page cases equal checkPage by hand", () => {
  const names = fs.readdirSync(PAGES).filter((n) => n.endsWith(".html")).sort();
  const cases = [];
  names.forEach((name, i) => {
    const raw = fs.readFileSync(path.join(PAGES, name));
    cases.push([fakeGot(raw, 200, HEAD, START, START), raw, { status: 200, headers: HEAD, url: START, finalUrl: START }]);
    cases.push([fakeUndici(200, HEAD, [START, LOGIN_URL]), raw, { status: 200, headers: HEAD, url: START, finalUrl: LOGIN_URL }, raw]);
    const st = i % 2 ? 404 : 200;
    cases.push([fakeAxios(raw, st, HEAD, { url: "/x", baseURL: START }, `${START}/x`), raw,
      { status: st, headers: HEAD, url: `${START}/x`, finalUrl: `${START}/x` }]);
  });
  assert.ok(cases.length >= 50);
  for (const [res, raw, opts, body] of cases.slice(0, 50)) {
    assert.deepStrictEqual(checkResponse(res, body), checkPage(raw, opts));
  }
});

test("SiteMemory.checkResponse equals SiteMemory.checkPage", () => {
  const a = new SiteMemory();
  const b = new SiteMemory();
  for (const p of ["/", "/a/b/c", "/x/y/z"]) {
    const u = `https://m.example${p}`;
    assert.deepStrictEqual(a.checkResponse(fakeGot(ARTICLE, 200, HEAD, u, u)),
      b.checkPage(Buffer.from(ARTICLE), { status: 200, headers: HEAD, url: u, finalUrl: u }));
  }
  assert.deepStrictEqual(a.toDict(), b.toDict());
  const c = new SiteMemory();
  c.checkResponse(fakeGot(ARTICLE, 200, HEAD, START, START), undefined, { learn: false });
  assert.strictEqual(c.size, 0);
});

test("real fetch against a local server", async () => {
  const server = http.createServer((req, res) => {
    if (req.url === "/old") {
      res.writeHead(302, { location: "/login" });
      res.end();
      return;
    }
    const [body, code] = { "/page": [ARTICLE, 200], "/login": [LOGIN, 200] }[req.url] || ["<h1>Not found</h1>", 404];
    res.writeHead(code, { "content-type": "text/html; charset=utf-8" });
    res.end(body);
  });
  await new Promise((ok) => server.listen(0, "127.0.0.1", ok));
  const base = `http://127.0.0.1:${server.address().port}`;
  try {
    for (const [p, verdict] of [["/page", "ok"], ["/old", "login_wall"], ["/nothing", "empty_shell"]]) {
      const res = await fetch(base + p);
      const got = await checkFetch(res, { url: base + p });
      const text = await res.text(); // the body is still readable
      assert.deepStrictEqual(got, checkPage(Buffer.from(text), { status: res.status, headers: res.headers, url: base + p, finalUrl: res.url }));
      assert.deepStrictEqual(checkResponse(res, text, { url: base + p }),
        checkPage(text, { status: res.status, headers: res.headers, url: base + p, finalUrl: res.url }));
      assert.strictEqual(got.verdict, verdict, p);
    }
  } finally {
    server.close();
  }
  await assert.rejects(checkFetch({}), TypeError);
});

test("ESM and CommonJS export the same adapters", async () => {
  const esm = await import("../index.mjs");
  assert.strictEqual(esm.checkResponse, checkResponse);
  assert.strictEqual(esm.checkFetch, checkFetch);
});
