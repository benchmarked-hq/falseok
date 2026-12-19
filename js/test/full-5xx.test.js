"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { RunStats, checkPage, checkResponse, summary } = require("..");

const para = "<p>" + "The west trail follows the river through a stand of birch trees. ".repeat(4) + "</p>";
const full = "<title>River walks</title><main>" + para.repeat(14) + "</main>";

test("full page under a server error", () => {
  for (const status of [500, 502, 503]) {
    const r = checkPage(full, { status });
    assert.deepEqual([r.ok, r.verdict, r.confidence, r.action], [true, "ok", "low", "keep"]);
    assert.equal(r.reason, `error status over a full page (HTTP ${status})`);
    assert.deepEqual(r.signals, []);
  }
  const article = "<title>River walks</title>" + para.repeat(5);
  assert.equal(checkPage(article, { status: 503 }).verdict, "ok");
  assert.ok(checkPage(full.replace("River walks", "500 river walks"), { status: 503 }).ok);
  assert.equal(checkPage(full, { status: 200 }).confidence, "high");
  assert.equal(checkPage(full, { status: "503", expect: "absent" }).verdict, "missing_content");
});

test("client errors", () => {
  for (const [status, verdict, action] of [[403, "http_error", "stop"], [404, "http_error", "drop"],
    [429, "rate_limited", "backoff"]]) {
    const r = checkPage(full, { status });
    assert.deepEqual([r.verdict, r.confidence, r.action], [verdict, "high", action]);
  }
});

test("server errors and refusals", () => {
  const cases = [
    [500, "<title>Error 500</title>Internal Server Error", "soft_block", "high", "retry"],
    [522, "Error code 522 Visit cloudflare.com for more information", "soft_block", "high", "stop"],
    [503, "<title>Access Denied</title>You do not have permission to access this resource.",
      "soft_block", "high", "stop"],
    [503, "<title>Notes</title><style>" + "x".repeat(50000) + "</style>gone", "empty_shell", "high", "retry"],
    [503, "<title>Notes</title>" + "words ".repeat(50), "http_error", "high", "retry"],
    [500, full.replace("<main>", "<main>Internal Server Error"), "http_error", "medium", "retry"],
    [525, full, "http_error", "medium", "retry"],
    [503, full.replace("River walks", "Service Unavailable"), "http_error", "medium", "retry"],
    [502, "<h1>Bad Gateway</h1>" + full, "http_error", "medium", "retry"],
    [503, full.replace("River walks", "Page not found"), "soft_404", "high", "drop"],
    [503, "<title>Notes</title><input type=password>Sign in", "login_wall", "high", "stop"],
    [503, "<title>Index</title>" + "Menu ".repeat(800) + "<script>" + para.repeat(5) + "</script>",
      "http_error", "medium", "retry"],
  ];
  for (const [status, html, verdict, confidence, action] of cases) {
    const r = checkPage(html, { status });
    assert.deepEqual([r.verdict, r.confidence, r.action], [verdict, confidence, action]);
  }
  assert.equal(checkPage(full, { status: 503, headers: { "cf-mitigated": "challenge" } }).verdict, "challenge");
  assert.equal(checkPage(full, { status: 503, url: "https://example.test/search?q=missing" }).verdict, "http_error");
});

test("adapter and counters", () => {
  const r = checkResponse({ status: 503, headers: { "Retry-After": "30" } }, full);
  assert.deepEqual([r.ok, r.action, r.retry_after], [true, "keep", 30]);
  const run = new RunStats();
  run.add(r, null, { kind: "review" });
  assert.equal(run.notOk, 0);
  for (const source of [[r], run]) {
    const s = summary(source);
    assert.deepEqual([s.usable, s.not_usable, s.high_confidence], [1, 0, 0]);
    assert.deepEqual(s.verdicts, { ok: 1 });
  }
});
