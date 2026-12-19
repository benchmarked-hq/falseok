"use strict";
// expect: the caller says what a good page must contain. The shared cases (tests/data/expect_cases.json, made by the
// Python package) must give the same result here, key for key; then the rules, the CLI flags and the type errors.
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const path = require("path");
const { checkPage, checkApi, checkPages, SiteMemory, VERDICTS, buildReport } = require("..");
const { main } = require("../bin/falseok.js");

const ROOT = path.join(__dirname, "..", "..");
const CASES = require(path.join(ROOT, "tests", "data", "expect_cases.json"));
const OPTS = { status: "status", url: "url", final_url: "finalUrl", disable_ids: "disableIds" };

function expectOf(e) {
  return e && typeof e === "object" && !Array.isArray(e) && "$re" in e ? new RegExp(e.$re) : e;
}

function run(c) {
  const opts = { expect: expectOf(c.expect) };
  for (const [k, v] of Object.entries(c.opts)) if (OPTS[k]) opts[OPTS[k]] = v;
  if (c.call === "page") {
    let html = c.html;
    if (c.file) html = fs.readFileSync(path.join(ROOT, c.file));
    if (c.latin1) html = Buffer.from(c.html, "latin1");
    return checkPage(html, opts);
  }
  if (c.call === "api") return checkApi(c.json !== null && c.json !== undefined ? c.json : c.html, opts);
  return new SiteMemory().checkPage(c.html, opts);
}

test("at least 40 shared cases", () => assert.ok(CASES.length >= 40));
for (const c of CASES) {
  test(`shared case: ${c.name}`, () => {
    assert.deepStrictEqual(JSON.parse(JSON.stringify(run(c))), c.result);
  });
}

const PAGE = "<html><head><title>Item</title></head><body>" + "<p>A good long paragraph about the item.</p>".repeat(30)
  + '<span class="price">9.99</span></body></html>';

test("without expect: no expected key, same result as before", () => {
  const r = checkPage(PAGE);
  assert.ok(!("expected" in r));
  assert.deepStrictEqual(checkPage(PAGE, { expect: null }), r);
  assert.deepStrictEqual(checkPage(PAGE, { expect: undefined }), r);
});

test("every row of the table", () => {
  assert.strictEqual(checkPage(PAGE, { expect: "9.99" }).expected, true);
  assert.strictEqual(checkPage(PAGE, { expect: ["nope", "PRICE"] }).expected, true);
  assert.strictEqual(checkPage(PAGE, { expect: new Set(["nope", "price"]) }).expected, true);
  assert.strictEqual(checkPage(PAGE, { expect: /\d+\.\d\d/ }).expected, true);
  assert.strictEqual(checkPage(PAGE, { expect: { all: ["item", "price"], any: "nope", pattern: /9/ } }).expected, false);
  assert.strictEqual(checkPage('{"a": {"b": [0]}}', { expect: { keys: ["a.b.0"] } }).expected, true);
});

test("missing on an ok page: missing_content, high, drop, the signal", () => {
  const r = checkPage(PAGE, { expect: ["in stock", "sold out"] });
  assert.strictEqual(r.verdict, "missing_content");
  assert.strictEqual(r.confidence, "high");
  assert.strictEqual(r.action, "drop");
  assert.strictEqual(r.reason, 'expected content missing: none of "in stock", "sold out"');
  assert.deepStrictEqual(r.signals.at(-1), { id: "expect-missing", category: "missing_content",
    detail: 'none of "in stock", "sold out"', vendor: null });
  assert.ok(VERDICTS.includes("missing_content"));
});

test("a satisfied expect never turns a not-ok verdict into ok; a global RegExp is searched from the start", () => {
  const r = checkPage(PAGE, { status: 503, expect: "price" });
  assert.strictEqual(r.verdict, "http_error");
  assert.strictEqual(r.expected, true);
  const g = /price/g;
  assert.strictEqual(checkPage(PAGE, { expect: g }).expected, true);
  assert.strictEqual(checkPage(PAGE, { expect: g }).expected, true);
});

test("pattern strings in Python syntax: inline and scoped flags, comments; Python-only constructs are a RangeError", () => {
  for (const [pattern, found] of [["(?i)A GOOD LONG", true], ["(?s)<title>.*</body>", true], ["(?m)^<html>", true],
    ["(?x) good \\s long  # words", true], ["(?#note)9\\.99", true], ["(?i:A GOOD) long", true],
    ["(?i)a good (?-i:LONG)", false], ["(?a)\\w+\\.\\d+", true]]) {
    assert.strictEqual(checkPage(PAGE, { expect: { pattern } }).expected, found, pattern);
  }
  for (const [pattern, name] of [["(?>a+)b", /atomic groups/], ["a++", /possessive/], ["a{2}+", /possessive/],
    ["\\N{FULL STOP}", /named characters/], ["(a)?(?(1)b|c)", /conditional groups/]]) {
    assert.throws(() => checkPage(PAGE, { expect: { pattern } }), (e) => e instanceof RangeError && name.test(e.message));
  }
  for (const bad of ["a(?i)b", "(?L)x", "(?au)x", "[\\d-z]", "[a-\\w]", "(?x)( ?:a)", "(?P=n"]) {
    assert.throws(() => checkPage(PAGE, { expect: { pattern: bad } }), /bad regex/, bad);
  }
});

test("wrong values throw before the page is read", () => {
  const bad = [[5, TypeError], ["", Error], ["   ", Error], [[], Error], [{}, Error], [{ some: "x" }, Error],
    [[1], TypeError], [{ keys: [] }, Error], [{ keys: "a..b" }, Error], [{ keys: 3 }, TypeError],
    [{ pattern: 3 }, TypeError], [{ pattern: "(" }, Error], [true, TypeError]];
  for (const [value, kind] of bad) {
    assert.throws(() => checkPage(null, { expect: value }), kind, JSON.stringify(value));
    assert.throws(() => checkApi("{}", { expect: value }), kind);
  }
  assert.throws(() => checkPage("", { expect: 5 }), /expect must be a string, a list of strings/);
  assert.throws(() => checkPage("", { expect: { some: 1 } }), /unknown key some: valid ones are all, any, pattern, keys/);
});

test("checkPages and SiteMemory pass expect on; a missing_content page is not learned", () => {
  const rs = checkPages([PAGE, { html: PAGE, expect: "nothing here" }], { expect: "price" });
  assert.deepStrictEqual(rs.map((r) => r.verdict), ["ok", "missing_content"]);
  const mem = new SiteMemory();
  mem.checkPage(PAGE, { url: "https://a.example/", expect: "nope" });
  assert.strictEqual(mem.toDict().hosts["a.example"], undefined);
  mem.checkPage(PAGE, { url: "https://a.example/", expect: "price" });
  assert.ok(mem.toDict().hosts["a.example"]);
});

test("the report counts missing_content as not usable, in the not-ok colour", () => {
  const html = buildReport([checkPage(PAGE, { expect: "nope" }), checkPage(PAGE)]);
  assert.match(html, /<code>missing_content<\/code><b>[^<]*<\/b><\/div><div class="tr"><i class="bad"/);
});

function cli(argv) {
  let out = "";
  let err = "";
  const code = main(argv, (s) => { out += s; }, (s) => { err += s; }, false);
  return [out, err, code];
}

test("CLI: --expect, --expect-all, --expect-pattern, --expect-keys", () => {
  const dir = fs.mkdtempSync(path.join(require("os").tmpdir(), "falseok-expect-"));
  const page = path.join(dir, "p.html");
  const body = path.join(dir, "a.json");
  fs.writeFileSync(page, PAGE);
  fs.writeFileSync(body, '{"data": {"items": [1]}}');
  assert.strictEqual(cli(["page", page, "--expect", "nope", "--expect", "price"])[2], 0);
  assert.strictEqual(cli(["page", page, "--expect", "nope"])[2], 1);
  assert.strictEqual(cli(["page", page, "--expect-all", "price", "--expect-all", "nope"])[2], 1);
  assert.strictEqual(cli(["page", page, "--expect-pattern", "\\d\\.\\d\\d"])[2], 0);
  assert.strictEqual(cli(["page", page, "--expect-pattern", "(?i)A GOOD"])[2], 0); // Python inline flags
  assert.strictEqual(cli(["page", page, "--expect-pattern", "(?>a)"])[2], 2);
  const [out, , code] = cli(["page", page, "--expect", "nope", "--json"]);
  assert.strictEqual(code, 1);
  assert.strictEqual(JSON.parse(out).results[0].expected, false);
  assert.strictEqual(cli(["api", body, "--expect-keys", "data.items.0"])[2], 0);
  assert.strictEqual(cli(["api", body, "--expect-keys", "data.items.0,data.next"])[2], 1);
  assert.strictEqual(cli(["api", body, "--expect", "items"])[2], 0);
  const [, err, bad] = cli(["page", page, "--expect", ""]);
  assert.strictEqual(bad, 2);
  assert.match(err, /must not hold an empty string/);
  const [o2] = cli(["page", page, "--json"]);
  assert.ok(!("expected" in JSON.parse(o2).results[0]));
  fs.rmSync(dir, { recursive: true });
});
