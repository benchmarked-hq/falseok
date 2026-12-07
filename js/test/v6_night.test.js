"use strict";
// 0.6: action says retry (not stop) for a site down for now, drop (not render_js) for an empty page with no script;
// the strings a result keeps (title, canonical_url, meta_refresh) are its own, not pieces of the page.
const test = require("node:test");
const assert = require("node:assert");
const { checkPage } = require("..");

const SCRIPT = '<script src="/a.js"></script>';
const MAINT = "<p>Our site is currently under maintenance. Please come back soon.</p>";
const DENIED = "<p>You don't have permission to access this page.</p>";
const step = (body, opts = {}) => {
  const r = checkPage(`<html><title>Shop</title><body>${body}</body></html>`, opts);
  return [r.verdict, r.action];
};

test("a site down for now: retry or backoff, not stop", () => {
  assert.deepStrictEqual(step(MAINT), ["soft_block", "retry"]);
  assert.deepStrictEqual(step(MAINT, { status: 503, headers: { "Retry-After": "120" } }), ["soft_block", "backoff"]);
  assert.deepStrictEqual(step("<p>Fatal error: Uncaught Exception in /var/www/x.php</p>"), ["soft_block", "retry"]);
  assert.deepStrictEqual(step("<p>Error 503</p>"), ["soft_block", "retry"]);
});

test("a refusal still stops", () => {
  assert.deepStrictEqual(step(DENIED), ["soft_block", "stop"]);
  assert.deepStrictEqual(step(MAINT + DENIED), ["soft_block", "stop"]);
});

test("an empty page with no script: drop, or retry on a temporary status", () => {
  assert.strictEqual(checkPage("").action, "drop");
  assert.strictEqual(checkPage("<html><body><p>Hi</p></body></html>").action, "drop");
  assert.strictEqual(checkPage("", { status: 503 }).action, "retry");
  assert.strictEqual(checkPage("", { status: 429, headers: { "Retry-After": "5" } }).action, "backoff");
  assert.strictEqual(checkPage("", { status: 404 }).action, "drop");
  assert.strictEqual(checkPage(`<html><body>${SCRIPT}</body></html>`).action, "render_js");
});

test("kept strings have the same value", () => {
  const big = "x".repeat(200000);
  const page = `<html><head><title>A long enough title</title><link rel="canonical" href="https://shop.example/item/1">`
    + `<meta http-equiv="refresh" content="0; url=https://shop.example/next/page"></head><body>${big}</body></html>`;
  const r = checkPage(page);
  assert.strictEqual(r.title, "A long enough title");
  assert.strictEqual(r.canonical_url, "https://shop.example/item/1");
  assert.strictEqual(r.meta_refresh, "https://shop.example/next/page");
});
