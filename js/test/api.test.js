"use strict";
// API tests: every stored page gives the same result as the Python package (expected.json), plus input and option forms.
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const path = require("path");
const falseok = require("..");

const PAGES = path.join(__dirname, "..", "..", "tests", "pages");
const expected = require("./expected.json");
const names = Object.keys(expected.api);

test("expected.json covers every stored page", () => {
  const onDisk = fs.readdirSync(PAGES).filter((n) => n.endsWith(".html")).sort();
  assert.deepStrictEqual(names.slice().sort(), onDisk);
  assert.ok(names.length >= 19);
});

for (const name of names) {
  for (const [kase, opts] of Object.entries(expected.api_cases)) {
    test(`${name} / ${kase}: same as Python`, () => {
      const r = falseok.checkPage(fs.readFileSync(path.join(PAGES, name)), opts);
      assert.deepStrictEqual(r, expected.api[name][kase]);
    });
  }
}

test("a string and a Buffer of the same UTF-8 page give the same result", () => {
  for (const name of names) {
    const b = fs.readFileSync(path.join(PAGES, name));
    assert.deepStrictEqual(falseok.checkPage(b.toString("utf8")), falseok.checkPage(b), name);
    assert.deepStrictEqual(falseok.checkPage(new Uint8Array(b)), falseok.checkPage(b), name);
  }
});

test("result has every field with its type", () => {
  const r = falseok.checkPage("<html><title>x</title></html>", { status: 429, headers: { "Retry-After": "30" } });
  assert.deepStrictEqual(Object.keys(r), ["ok", "verdict", "reason", "vendor", "title", "text_length", "signals", "action",
    "confidence", "retry_after", "content_kind", "canonical_url", "meta_refresh", "script_count"]);
  assert.ok(falseok.VERDICTS.includes(r.verdict));
  assert.strictEqual(r.verdict, "rate_limited");
  assert.strictEqual(r.action, "backoff");
  assert.strictEqual(r.retry_after, 30);
  assert.ok(["high", "medium", "low"].includes(r.confidence));
  for (const s of r.signals) assert.deepStrictEqual(Object.keys(s), ["id", "category", "detail", "vendor"]);
});

test("headers as raw text, object, Map and pairs agree", () => {
  const html = "<html><body>hello</body></html>";
  const forms = ["Retry-After: 5\r\nContent-Type: text/html\r\n", { "retry-after": "5", "Content-Type": "text/html" },
    new Map([["Retry-After", "5"], ["Content-Type", "text/html"]]), [["Retry-After", "5"], ["Content-Type", "text/html"]]];
  const results = forms.map((h) => falseok.checkPage(html, { status: 503, headers: h }));
  for (const r of results) assert.deepStrictEqual(r, results[0]);
  assert.strictEqual(results[0].retry_after, 5);
});

test("options: allowCategories, disableIds, a bad category", () => {
  const page = fs.readFileSync(path.join(PAGES, "block_cloudflare_moment.html"));
  assert.notStrictEqual(falseok.checkPage(page).verdict, "ok");
  const off = falseok.checkPage(page, { disableIds: ["cf-just-a-moment"] });
  assert.ok(!off.signals.some((s) => s.id === "cf-just-a-moment"));
  assert.throws(() => falseok.checkPage(page, { allowCategories: ["nope"] }), /unknown category 'nope'/);
});

test("checkPages keeps order and per-page options", () => {
  const a = fs.readFileSync(path.join(PAGES, "ok_product.html"));
  const b = fs.readFileSync(path.join(PAGES, "shell_empty.html"));
  const rs = falseok.checkPages([a, { html: b, status: 200 }, { html: a, status: 503 }]);
  assert.deepStrictEqual(rs.map((r) => r.verdict), ["ok", "empty_shell", "http_error"]);
});

test("version and the signatures file match the Python package", () => {
  assert.strictEqual(falseok.version, require("../package.json").version);
  const py = path.join(__dirname, "..", "..", "src", "falseok", "signatures.json");
  if (fs.existsSync(py)) {
    assert.ok(fs.readFileSync(path.join(__dirname, "..", "signatures.json")).equals(fs.readFileSync(py)));
  }
  const init = path.join(__dirname, "..", "..", "src", "falseok", "__init__.py");
  if (fs.existsSync(init)) {
    const m = fs.readFileSync(init, "utf8").match(/__version__\s*=\s*"([^"]+)"/);
    if (m) assert.strictEqual(falseok.version, m[1]);
  }
});

test("CommonJS require exposes the API", () => {
  for (const k of ["checkPage", "checkPages", "loadSignatures"]) assert.strictEqual(typeof falseok[k], "function");
  assert.ok(Array.isArray(falseok.VERDICTS));
});
