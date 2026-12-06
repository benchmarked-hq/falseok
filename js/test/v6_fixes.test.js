"use strict";
// Fixes from the v6 fuzz run (rezultate/v6/fuzz/raport.md, rows 2, 3, 6, 10, 11, 12, 14): one or two tests per rule.
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { checkPage, checkApi, SiteMemory } = require("..");
const { Page } = require("../lib/page.js");
const { strip } = require("../lib/text.js");
const { WS } = require("../lib/pyre.js");

const PAGE = `<html><head><title>Shoes</title></head><body><p>${"Red shoes in every size, delivered fast. ".repeat(40)}</p></body></html>`;
const REC = '{"k":"/a","r":true,"n":5,"h":9,"t":3}';

test("S1: per_host must be a whole number of at least 1", () => {
  for (const bad of [0, -1, 1.5, true, "3", NaN, Infinity, null, 0n]) {
    assert.throws(() => new SiteMemory(bad), { name: "RangeError", message: "per_host must be at least 1" }, String(bad));
  }
  const mem = new SiteMemory(1);
  mem.checkPage(PAGE, { url: "https://a.com/x", status: 200 });
  mem.checkPage(PAGE, { url: "https://a.com/y", status: 200 });
  assert.strictEqual(mem.size, 1);
  assert.strictEqual(new SiteMemory(3n).perHost, 3n);
});

test("S2: a saved memory Python refuses is refused, with Python's message start", () => {
  const bad = ['{"per_host":"x"}', '{"per_host":NaN}', '{"per_host":Infinity}', '{"per_host":0}', '{"per_host":null}', "[]",
    "null", '{"hosts":[]}', '{"hosts":null}', '{"hosts":{"a":null}}', '{"hosts":{"a":"xy"}}', '{"hosts":{"a":[null]}}',
    '{"hosts":{"a":[{"k":"/"}]}}', `{"hosts":{"a":[${REC.replace('"h":9', '"h":"abc"')}]}}`,
    `{"hosts":{"a":[${REC.replace('"n":5', '"n":1e999')}]}}`, `{"hosts":{"a":[${REC.replace('"t":3', '"t":"²"')}]}}`, "{"];
  for (const text of bad) assert.throws(() => SiteMemory.loads(text), /^Error: not a falseok memory file \(/, text);
});

test("S2: what Python accepts loads with Python's int(), bool() and str()", () => {
  const mem = SiteMemory.loads(`{"per_host":" +2_0 ","hosts":{"a":"","b":{},"c":[${REC.replace('"k":"/a"', '"k":{"x":[1.0,null,"it\'s"]}')
    .replace('"r":true', '"r":[]').replace('"n":5', '"n":"٥"').replace('"h":9', '"h":-7')}]}}`);
  assert.strictEqual(mem.perHost, 20);
  assert.strictEqual(mem.dumps(),
    '{"version":1,"per_host":20,"hosts":{"c":[{"k":"{\'x\': [1.0, None, \\"it\'s\\"]}","r":false,"n":5,"h":-7,"t":3}]}}');
});

test("S2: a memory file that is not UTF-8 is refused", () => {
  const file = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "falseok-")), "m.json");
  fs.writeFileSync(file, Buffer.concat([Buffer.from('{"hosts":{"a'), Buffer.from([0xff, 0xfe]), Buffer.from('":[]}}')]));
  assert.throws(() => SiteMemory.load(file), /not a falseok memory file \(UnicodeDecodeError\)/);
});

test("S3: only ASCII digits are numbers (status, API code, retry field)", () => {
  assert.strictEqual(checkPage(PAGE, { status: "٤٠٤" }).verdict, "ok");
  assert.strictEqual(checkPage(PAGE, { status: " 4_04 " }).verdict, "http_error");
  assert.strictEqual(checkApi('{"status":"٤٠٤","message":"x"}', { status: 200 }).verdict, "ok");
  assert.strictEqual(checkApi('{"error":"rate limited","retry_after":"٣٠"}', { status: 200 }).retry_after, null);
  assert.strictEqual(checkApi('{"error":"rate limited","retry_after":" 30.5 "}', { status: 200 }).retry_after, 30.5);
});

test("S4: a retry field that is not finite as a float counts as absent", () => {
  for (const v of ["1e999", "9".repeat(400)]) {
    const r = checkApi(`{"error":"rate limited","retry_after":${v},"retryAfter":7}`, { status: 200 });
    assert.strictEqual(r.retry_after, 7, v);
    assert.strictEqual(checkApi(`{"error":"rate limited","retry_after":${v}}`, { status: 200 }).retry_after, null, v);
  }
});

test("S6: an unreadable final address is absent, not an error", () => {
  const r = checkPage(PAGE, { status: 200, url: "/abs/path?q=1", finalUrl: "http://[zz]/" });
  assert.strictEqual(r.verdict, "ok");
});

test("S7: strip gives the old regex's result, in linear time", () => {
  const old = new RegExp(`^[${WS}]+|[${WS}]+$`, "gu");
  const pool = [" ", "\t", "\u3000", "\u0085", "\u180e", "\u200b", "a", "\ud83d\ude00", "\ud800", "\x1c", "\u2029"];
  for (let i = 0; i < 2000; i++) {
    let s = "";
    for (let j = (i * 7) % 13; j > 0; j--) s += pool[(i * 31 + j * 17) % pool.length];
    assert.strictEqual(strip(s), s.replace(old, ""), JSON.stringify(s));
  }
  const long = "a" + " \n".repeat(200000) + "b" + "\t".repeat(200000);
  const t = Date.now();
  assert.strictEqual(strip(long).length, 400002);
  assert.ok(Date.now() - t < 200);
});

test("S8: comments end where Python's regex ends them, and a 20 MB open comment does not overflow", () => {
  assert.strictEqual(new Page("<p>a<!--x--!>b<!--->c-->d<!-->e-->f<!--- -->g</p>").text, "abdfg");
  assert.strictEqual(new Page("<p>a<!--x--y--->b<!--never").text, "ab");
  assert.strictEqual(checkPage("<!--".repeat(5000000), { status: 200 }).verdict, "empty_shell");
});

test("S9: a Retry-After header that is not finite or not ASCII is not readable (null), like garbage", () => {
  for (const v of ["9".repeat(400), "abc", "Sat, 05 Dec ٢٠٢٦ 10:00:00 GMT"]) {
    const r = checkPage("busy", { status: 429, headers: { "retry-after": v } });
    assert.strictEqual(r.retry_after, null, v.slice(0, 20));
    assert.ok(!JSON.stringify(r).includes("Infinity"));
  }
  const a = checkApi({ error: "slow down" }, { status: 429, headers: { "retry-after": "9".repeat(400) } });
  assert.strictEqual(a.retry_after, null);
});

test("S10: the CLI memory-file error is one clean line", () => {
  const { spawnSync } = require("child_process");
  const file = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "fo-")), "m.json");
  fs.writeFileSync(file, "[1,2]");
  const html = path.join(path.dirname(file), "p.html");
  fs.writeFileSync(html, PAGE);
  const p = spawnSync(process.execPath, [path.join(__dirname, "..", "bin", "falseok.js"), "page", "--memory", file,
    "--url", "http://x.com/a", html], { encoding: "utf8" });
  assert.strictEqual(p.status, 2);
  // the path, then the reason: the same line the Python command prints
  assert.strictEqual(p.stderr.trim(), `falseok: ${file}: not a falseok memory file (AttributeError: 'list' object has no attribute 'get')`);
  assert.ok(!/site memory file/.test(p.stderr));
  assert.strictEqual((p.stderr.match(/not a falseok/g) || []).length, 1);
});

test("F-A: wrong-typed checkPage options are refused with a message naming the option", () => {
  for (const bad of [Symbol("x")]) {
    assert.throws(() => checkPage(PAGE, { minText: bad }), { name: "TypeError", message: "min_text must be a number" }, String(bad));
  }
  for (const [opt, name] of [["disableIds", "disable_ids"], ["allowCategories", "allow_categories"]]) {
    for (const bad of [5, 5.5, true, { a: 1 }, () => 1, Symbol("x")]) {
      assert.throws(() => checkPage(PAGE, { [opt]: bad }), { name: "TypeError", message: `${name} must be a string or a list of strings` }, `${name} ${JSON.stringify(bad)}`);
    }
  }
  assert.throws(() => checkPage(PAGE, { signatures: 5 }), { name: "TypeError", message: "signatures must be a list of rules" });
  // what 0.5 accepted stays accepted
  for (const ok of [0, 150, -1, 1.5, true, false, NaN, Infinity, -Infinity, 1e308]) checkPage(PAGE, { minText: ok });
  checkPage(PAGE, { disableIds: "password-form", allowCategories: "login_wall" });
  checkPage(PAGE, { disableIds: ["password-form"], allowCategories: new Set(["login_wall"]) });
  checkPage(PAGE, { disableIds: new Set(), allowCategories: [], signatures: [] });
  checkPage(PAGE, { disableIds: [1, null, 2.5] });
  assert.throws(() => checkPage(PAGE, { allowCategories: ["bogus"] }), /unknown category/);
});

test("F-A: any iterable is taken as ids or names, and min_text keeps its 0.5 coercion", () => {
  const short = "<html><body>hello</body></html>";
  const want = checkPage(short, { disableIds: ["too-little-text"] });
  assert.strictEqual(want.verdict, "ok");
  function* gen() { yield "too-little-text"; }
  for (const same of [new Set(["too-little-text"]), new Map([["too-little-text", 1]]).keys(), gen(), "too-little-text"]) {
    assert.deepStrictEqual(checkPage(short, { disableIds: same }), want);
  }
  assert.doesNotThrow(() => checkPage(short, { allowCategories: new Map([["login_wall", 1]]).keys() }));
  assert.doesNotThrow(() => checkPage(short, { disableIds: new Map([["x", 1]]) }));
  for (const odd of ["150", "", null, [5], { valueOf: () => 5 }, 10n]) checkPage(short, { minText: odd });
  assert.deepStrictEqual(checkPage(short, { minText: "5" }), checkPage(short, { minText: 5 }));
  assert.throws(() => checkPage(short, { signatures: {} }), { name: "TypeError", message: "signatures must be a list of rules" });
});

test("F-B: JSON nested too deep in the API check is unparseable JSON, not a throw", () => {
  const r = checkApi("[".repeat(200000) + "]".repeat(200000));
  assert.strictEqual(r.verdict, "not_html");
  assert.match(r.reason, /nested too deep/);
});
