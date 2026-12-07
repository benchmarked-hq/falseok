"use strict";
// 0.6: the run brake (RunStats) and `falseok page --fail-rate`, with the same numbers as tests/test_run.py.
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { RunStats, checkPage } = require("..");
const { MAX_HOSTS } = require("../lib/run");
const { main } = require("../bin/falseok");

const DENIED = "<html><title>Access denied</title><body>Access denied</body></html>";
const REAL = `<html><title>Shop</title><body><p>${"A real product page with words. ".repeat(40)}</p></body></html>`;
const BAD = checkPage(DENIED);
const GOOD = checkPage(REAL);

test("window and totals", () => {
  const s = new RunStats(4, 2);
  for (const r of [BAD, BAD, GOOD, GOOD, GOOD, GOOD]) s.add(r, "https://www.a.example/x");
  assert.deepStrictEqual([s.pages, s.notOk], [6, 2]);
  assert.strictEqual(s.rate(), 2 / 6);
  assert.strictEqual(s.rate("a.example"), 0);
  assert.deepStrictEqual(s.tripped(0.1), []);
  assert.deepStrictEqual(s.toDict(), { window: 4, min_pages: 2, pages: 6, not_ok: 2, hosts: { "a.example": { pages: 4, not_ok: 0 } } });
});

test("tripped order and min pages", () => {
  const s = new RunStats(10, 3);
  for (let i = 0; i < 5; i++) {
    s.add(BAD, "https://b.example/p");
    s.add(i ? GOOD : BAD, "https://a.example/p");
  }
  s.add(BAD, "https://c.example/p");
  assert.deepStrictEqual(s.tripped(0.5), [["b.example", 1, 5]]);
  assert.deepStrictEqual(s.tripped(0.1), [["b.example", 1, 5], ["a.example", 0.2, 5]]);
  assert.deepStrictEqual(s.hosts(), ["b.example", "a.example", "c.example"]);
});

test("host from the result; plain results", () => {
  const s = new RunStats();
  s.add({ verdict: "ok", url: "https://d.example/1" });
  s.add({ ok: false, final_url: "https://e.example/2" });
  s.add(BAD);
  assert.deepStrictEqual(s.hosts(), ["d.example", "e.example"]);
  assert.deepStrictEqual([s.pages, s.notOk], [3, 2]);
});

test("bounded hosts and validation", () => {
  const s = new RunStats(1, 1);
  for (let i = 0; i < MAX_HOSTS + 5; i++) s.add(GOOD, `https://h${i}.example/`);
  assert.strictEqual(s.hosts().length, MAX_HOSTS);
  assert.strictEqual(s.hosts()[0], "h5.example");
  for (const [w, m] of [[0, 20], [50, 0], [1.5, 20], [true, 20]]) assert.throws(() => new RunStats(w, m), RangeError);
});

test("limits: one rule with Python (window / minPages up to 1,000,000; tripped takes a number)", () => {
  for (const [w, m] of [[1000001, 20], [2 ** 53, 20], [50, "20"], [null, 20], [NaN, 20], [Infinity, 20]]) {
    assert.throws(() => new RunStats(w, m), /from 1 to 1,000,000/);
  }
  const big = new RunStats(1000000, 1);
  big.add(BAD, "https://a.example/");
  assert.strictEqual(big._hosts.get("a.example").ring.length, 16); // grows as pages arrive, not window bytes at once
  for (let i = 0; i < 40; i++) big.add(GOOD, "https://a.example/");
  assert.strictEqual(big.rate("a.example"), 1 / 41);
  const s = new RunStats(10, 1);
  s.add(BAD, "https://a.example/");
  for (const bad of [null, undefined, "0.3", true, NaN, [0.3]]) assert.throws(() => s.tripped(bad), TypeError);
  assert.deepStrictEqual(s.tripped(0), [["a.example", 1, 1]]);
  assert.deepStrictEqual(s.tripped(Infinity), []);
});

test("odd hosts: bytes read as UTF-8, __proto__ kept as a host", () => {
  const s = new RunStats(50, 1);
  s.add(BAD, Buffer.from("https://a.example/x"));
  s.add(GOOD, "http://__proto__/a");
  assert.deepStrictEqual(s.hosts(), ["a.example", "__proto__"]);
  const d = s.toDict();
  assert.deepStrictEqual(Object.keys(d.hosts), ["a.example", "__proto__"]);
  assert.strictEqual(Object.getPrototypeOf(d.hosts), Object.prototype);
  assert.strictEqual(JSON.stringify(d.hosts), '{"a.example":{"pages":1,"not_ok":1},"__proto__":{"pages":1,"not_ok":0}}');
});

test("command line: --fail-rate exit code 3", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "falseok-run-"));
  const files = [];
  const lines = [];
  for (let i = 0; i < 25; i++) {
    const f = path.join(dir, `p${i}.html`);
    fs.writeFileSync(f, i % 2 ? DENIED : REAL);
    files.push(f);
    lines.push(`p${i}.html\thttps://${i < 12 ? "a" : "b"}.example/item/${i}`);
  }
  const urls = path.join(dir, "urls.txt");
  fs.writeFileSync(urls, lines.join("\n"));
  const run = (...argv) => {
    let err = "";
    const code = main(["page", ...argv], () => {}, (s) => { err += s; }, false);
    return [code, err];
  };
  assert.strictEqual(run(...files)[0], 1);
  const [code, err] = run(...files, "--fail-rate", "0.3");
  assert.strictEqual(code, 3);
  assert.match(err, /for all pages: 12 of 25 not ok/);
  assert.strictEqual(run(...files, "--fail-rate", "0.5")[0], 1);
  assert.strictEqual(run(...files, "--fail-rate", "0.3", "--fail-rate-min", "30")[0], 1);
  const [c2, e2] = run(...files, "--urls", urls, "--fail-rate", "0.3", "--fail-rate-min", "10");
  assert.strictEqual(c2, 3);
  assert.deepStrictEqual(e2.trim().split("\n").sort(), [
    "falseok: fail rate over 0.3 for a.example: 6 of the last 12 pages not ok",
    "falseok: fail rate over 0.3 for b.example: 6 of the last 13 pages not ok"]);
  for (const extra of [["--fail-rate", "2"], ["--fail-rate-min", "5"], ["--fail-rate", "0.3", "--fail-rate-min", "0"], ["--fail-rate", "x"]]) {
    assert.strictEqual(run(files[0], ...extra)[0], 2, extra.join(" "));
  }
});
