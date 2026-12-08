"use strict";
// 0.7: the quiet block that answers with a valid, empty API result (expectMore, SiteMemory.checkApi), as in Python.
const test = require("node:test");
const assert = require("node:assert");
const falseok = require("..");
const { hollow } = require("../lib/api");
const { loads } = require("../lib/pyjson");

const QUIET = { data: { search_main: { search_results_connection: { count: 0, edges: [], page_info: { end_cursor: null } } } } };
const FULL = { data: { search_main: { search_results_connection: { count: 2, edges: [{ node: 1 }, { node: 2 }] } } } };
const K = 4;

test("hollow reads Python-shaped JSON", () => {
  for (const t of ["[]", '{"hits": []}', JSON.stringify(QUIET), '{"numFound": 0, "docs": []}', '{"count": true, "items": []}']) {
    assert.strictEqual(hollow(loads(t)), true, t);
  }
  for (const t of [JSON.stringify(FULL), "[1]", '{"id": 1}', "{}", "null", '{"total": 3, "items": []}',
    '{"a": {"b": {"c": {"d": {"e": {"f": {"items": []}}}}}}}']) {
    assert.strictEqual(hollow(loads(t)), false, t);
  }
});

test("expectMore: an empty page after 'more' is empty_shell, low, retry; nothing changes without it", () => {
  assert.deepStrictEqual(falseok.checkApi(QUIET), falseok.checkApi(QUIET, { expectMore: false }));
  assert.strictEqual(falseok.checkApi(QUIET).verdict, "ok");
  const r = falseok.checkApi(JSON.stringify(QUIET), { status: 200, expectMore: true });
  assert.deepStrictEqual([r.verdict, r.action, r.confidence], ["empty_shell", "retry", "low"]);
  assert.strictEqual(r.signals[r.signals.length - 1].id, "api-empty-after-more");
  assert.strictEqual(falseok.checkApi(FULL, { expectMore: true }).verdict, "ok");
  assert.strictEqual(falseok.checkApi('{"error": "rate limit exceeded"}', { expectMore: true }).verdict, "rate_limited");
});

test("hollow: common API shapes, deep dicts, a parsed float count", () => {
  for (const t of ['{"data": {"items": [], "total": 0}}', '{"data": {"search": {"edges": [], "pageInfo": {"hasNextPage": false}}}}',
    '{"hits": {"total": {"value": 0, "relation": "eq"}, "hits": []}}', '{"results": [], "next": null}', '{"meta": {"page": 3}, "data": []}']) {
    assert.strictEqual(hollow(loads(t)), true, t);
  }
  for (const t of ['{"data": {"items": [{"id": 1}]}}', '{"results": [], "count": 12}', '{"items": null}', '{"items": {}}',
    '{"list": [], "deep": {"x": {"x": {"x": {"x": {"x": {"x": {"x": {"items": []}}}}}}}}}']) {
    assert.strictEqual(hollow(loads(t)), false, t);
  }
  const t = '{"data": [], "count": 0.0}';
  assert.strictEqual(falseok.checkApi(loads(t)).reason, falseok.checkApi(t).reason);
  assert.match(falseok.checkApi(loads(t)).reason, /"count": 0\.0/);
  assert.match(falseok.checkApi({ data: [], count: 0 }).reason, /"count": 0\}/);
});

test("SiteMemory.checkApi: paging requests differ, big request bodies are kept small", () => {
  const mem = new falseok.SiteMemory();
  const url = "https://api.example.com/graphql";
  mem.checkApi(FULL, { url });
  const same = "x".repeat(100000);
  for (let i = 0; i < 10; i++) assert.strictEqual(mem.checkApi(QUIET, { url, request: same }).verdict, "ok");
  const got = [];
  for (let i = 0; i < K; i++) got.push(mem.checkApi(QUIET, { url, request: same + i }).verdict);
  assert.strictEqual(got.at(-1), "empty_shell");
  for (const p of mem.endpoints.values()) for (const k of p.run) assert.ok(k.length <= 256);
  const m2 = new falseok.SiteMemory();
  m2.checkApi(FULL, { url: "https://api.example.com/s?q=a" });
  const pages = [];
  for (let i = 0; i < K; i++) pages.push(m2.checkApi(QUIET, { url: `https://api.example.com/s?q=a&cursor=c${i}` }).verdict);
  assert.strictEqual(pages.at(-1), "empty_shell");
});

test("SiteMemory.checkApi: K different empty requests after items", () => {
  const mem = new falseok.SiteMemory();
  const ask = (b, q, o = {}) => mem.checkApi(b, { url: `https://api.example.com/search?q=${q}`, ...o });
  assert.strictEqual(ask(FULL, "a").verdict, "ok");
  const got = [];
  for (let i = 0; i < K + 2; i++) got.push(ask(QUIET, `q${i}`).verdict);
  assert.deepStrictEqual(got, ["ok", "ok", "ok", "empty_shell", "empty_shell", "empty_shell"].slice(4 - K));
  assert.strictEqual(ask(QUIET, "z").signals.at(-1).id, "api-empty-run");
  assert.strictEqual(ask(FULL, "b").verdict, "ok");
  assert.strictEqual(ask(QUIET, "y").verdict, "ok");
});

test("SiteMemory.checkApi: one empty alone, the same request, no items first: never flagged", () => {
  const mem = new falseok.SiteMemory();
  const url = "https://api.example.com/graphql";
  for (let i = 0; i < 10; i++) assert.strictEqual(mem.checkApi(QUIET, { url, request: `v${i}` }).verdict, "ok");
  mem.checkApi(FULL, { url });
  for (let i = 0; i < 10; i++) assert.strictEqual(mem.checkApi(QUIET, { url }).verdict, "ok");
  const m2 = new falseok.SiteMemory();
  for (let i = 0; i < 20; i++) {
    assert.strictEqual(m2.checkApi(FULL, { url: `https://x.example.com/s?q=f${i}` }).verdict, "ok");
    assert.strictEqual(m2.checkApi(QUIET, { url: `https://x.example.com/s?q=e${i}` }).verdict, "ok");
  }
  assert.deepStrictEqual(m2.toDict(), new falseok.SiteMemory().toDict());
});
