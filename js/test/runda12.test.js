"use strict";
// Round of 12 Dec 2026 (tests/test_v9_runda12.py): verdicts seen wrong (or checked) on real runs, as in Python.
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const { checkPage } = require("..");

const PAGES = path.join(__dirname, "..", "..", "tests", "pages");
const page = (name) => fs.readFileSync(path.join(PAGES, name), "utf8");
const ids = (r) => r.signals.map((x) => x.id);

test("an error status with an empty body is http_error, action unchanged", () => {
  for (const [status, action] of [[404, "drop"], [410, "drop"], [500, "retry"], [503, "retry"]]) {
    for (const body of ["", "  \n", Buffer.alloc(0)]) {
      const r = checkPage(body, { status });
      assert.strictEqual(r.verdict, "http_error");
      assert.strictEqual(r.reason, `HTTP status ${status}`);
      assert.strictEqual(r.action, action);
      assert.strictEqual(r.confidence, "high");
    }
  }
  for (const status of [null, 200, 204, 302]) assert.strictEqual(checkPage("", { status }).verdict, "empty_shell");
  assert.strictEqual(checkPage("", { status: 429 }).verdict, "rate_limited");
  assert.strictEqual(checkPage("", { status: 403, headers: { "cf-mitigated": "challenge" } }).verdict, "challenge");
});

test("the 'banned your access' page is a block", () => {
  for (const status of [403, 200, null]) {
    const r = checkPage(page("block_banned_access.html"), { status });
    assert.strictEqual(r.verdict, "soft_block", r.reason);
    assert.ok(r.reason.startsWith("banned-access"), r.reason);
    assert.strictEqual(r.action, "stop");
  }
  const ip = "<h1>Access denied</h1><p>The owner of this website (example.com) has banned your IP address (192.0.2.1).</p>";
  assert.strictEqual(checkPage(ip, { status: 403 }).verdict, "soft_block");
  const prose = "<p>" + "Forum rules, moderators and how appeals work on this board, explained in full. ".repeat(30) + "</p>";
  const long = checkPage("<title>Appeals</title><p>If the owner of this website has banned your access, write to us.</p>" + prose);
  assert.strictEqual(long.verdict, "ok", long.reason);
});

/** A long, real-looking product page (~750 KB) whose embedded JSON holds a random token with "kPsDk" in it. */
function tokenPage() {
  const chars = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";
  let seed = 7;
  const word = (n) => {
    let s = "";
    for (let i = 0; i < n; i++) {
      seed = (seed * 1103515245 + 12345) % 2147483648;
      s += chars[seed % chars.length];
    }
    return s;
  };
  const rows = [];
  for (let i = 0; i < 7500; i++) rows.push(`{"id":${i},"sku":"${word(40)}","img":"/i/${word(30)}.jpg"}`);
  const data = `{"props":{"items":[${rows.join(",")}],"session":"${word(20)}kPsDk${word(20)}"}}`;
  return "<!doctype html><html><head><title>Trail running shoes</title><script src='/_next/static/chunks/main.js'></script>"
    + `<script id="__NEXT_DATA__" type="application/json">${data}</script></head><body><div id='__next'>`
    + "<h1>Trail running shoes</h1><p>" + "Light shoes with a firm grip for long runs on rough ground. ".repeat(12)
    + "</p></div></body></html>";
}

test("Kasada needs its script or its KPSDK object, not five letters in a token", () => {
  const html = tokenPage();
  assert.ok(html.length > 700000 && html.includes("kPsDk"));
  const r = checkPage(html, { status: 200 });
  assert.ok(!ids(r).includes("kasada"), r.reason);
  assert.strictEqual(r.verdict, "ok", r.reason);
  const script = "<script src='/149e9513-01fa-4fb0-aad4-566afd725d1b/2d206a39-8ed7-437e-a3be-862e0f06eea3/ips.js?x=1'></script>";
  const sdk = "<script>window.KPSDK={};KPSDK.now=typeof performance!=='undefined'&&performance.now?"
    + "performance.now.bind(performance):Date.now.bind(Date);KPSDK.start=KPSDK.now();</script>";
  for (const h of [script, sdk, sdk + script, "<script>KPSDK.configure([{protocol:'https:'}])</script>"]) {
    const k = checkPage(`<html><head></head><body>${h}</body></html>`, { status: 429 });
    assert.strictEqual(k.verdict, "challenge", k.reason);
    assert.strictEqual(k.vendor, "Kasada");
  }
});

test("a PerimeterX block page is a challenge", () => {
  const html = "<html><head><title>Access to this page has been denied</title>"
    + "<script>window._pxAppId='PX00000000';window._pxJsClientSrc='/00000000/init.js';</script>"
    + "<script src='/00000000/captcha/captcha.js?a=c&m=0'></script></head><body>"
    + "<div class='px-captcha-error-container'><h1>Access to this page has been denied</h1>"
    + "<p>Press &amp; Hold to confirm you are a human (and not a bot).</p><div id=\"px-captcha\"></div>"
    + "<p>Reference ID 00000000-0000-0000-0000-000000000000</p></div></body></html>";
  for (const status of [403, 200]) {
    const r = checkPage(html, { status });
    assert.strictEqual(r.verdict, "challenge", r.reason);
    assert.strictEqual(r.vendor, "PerimeterX");
  }
});

test("a Cloudflare challenge sent as 403 with cf-mitigated stays flagged", () => {
  const r = checkPage(page("block_cf_mitigated_403.html"), { status: 403,
    headers: { "cf-mitigated": "challenge", server: "cloudflare", "content-type": "text/html; charset=UTF-8" } });
  assert.strictEqual(r.verdict, "challenge", r.reason);
  assert.strictEqual(r.vendor, "Cloudflare");
  assert.strictEqual(r.action, "stop");
  assert.strictEqual(r.confidence, "high");
  assert.ok(ids(r).includes("cf-mitigated-header"));
  assert.strictEqual(checkPage(page("block_cf_mitigated_403.html"), { status: 403 }).verdict, "challenge");
});
