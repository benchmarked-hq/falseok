"use strict";
// checkAnswer: the shared cases (tests/test_answer.py runs the same ones), --asked/--place and --keep.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs");
const os = require("os");
const path = require("path");
const f = require("..");
const { main } = require("../bin/falseok.js");
const { Watch } = require("../lib/watch");
const { wrongRows } = require("../lib/answer");
const cases = require("./fixtures/answer.json");

test("shared cases", () => {
  for (const c of cases) {
    for (const body of [c.body, Buffer.from(c.body)]) {
      const r = f.checkAnswer(body, c.options);
      assert.deepEqual([r.verdict, r.reason, r.confidence, r.action, r.signals.map((s) => s.id), r.ok],
        [c.verdict, c.reason, c.confidence, c.action, c.signals, c.verdict === "ok"], c.name);
    }
  }
});

test("ordinary addresses", () => {
  for (const [country, written] of Object.entries(require("./fixtures/addresses.json"))) {
    for (const address of written) assert.equal(wrongRows(Array(12).fill({ location: address }), [], country), null, address);
  }
});

test("bad values", () => {
  for (const bad of [{ rows: -1 }, { rows: true }, { limit: 2.5 }, { total: 1.5 }, { asked: "" }, { asked: [1] }, { place: " " }, { place: ["Berlin"] }]) {
    assert.throws(() => f.checkAnswer("<p>x</p>", bad), JSON.stringify(bad));
  }
});

test("long runs stay fast", () => {
  const body = JSON.stringify({ items: [], note: "\\".repeat(200000) });
  const start = performance.now();
  f.checkAnswer(body, { rows: 0 });
  f.checkAnswer(`<p>${body}`, { rows: [{ location: "x".repeat(200000) }], place: "Germany" });
  assert.ok(performance.now() - start < 5000); // it took minutes when a scan started over at every character
});

test("many lists stay fast", () => {
  const body = JSON.stringify(Object.fromEntries(Array.from({ length: 6000 }, (_, i) => [`k${i}`, []])));
  const start = performance.now();
  f.checkAnswer(body, { rows: 0 });
  assert.ok(performance.now() - start < 2000); // it took 20 seconds when every list read its whole parent again
});

test("many words stay fast", () => {
  const text = "<p>Café, 12 €.</p> ".repeat(6000);
  const asked = Array.from({ length: 19 }, (_, i) => `zxqv${i}`);
  const start = performance.now();
  const r = f.checkAnswer(text, { rows: Array(12).fill({ title: text }), asked });
  assert.equal(r.verdict, "wrong_rows");
  assert.ok(performance.now() - start < 1000); // it took 2 seconds when the rows were read again for every word
});

test("falseok data --asked --place", () => {
  const file = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "falseok-")), "rows.json");
  fs.writeFileSync(file, JSON.stringify(Array.from({ length: 12 }, (_, i) => ({ title: `Engineer ${i}`, location: "Austin, TX" }))));
  for (const [args, code, said] of [[["--place", "Texas", "--asked", "engineer"], 0, "ok: 12 rows"],
    [["--place", "Deutschland"], 1, "rows_not_asked: 12 of 12 rows are in another country"],
    [["--asked", "nurse"], 1, 'rows_not_asked: none of 12 rows holds a word of "nurse"']]) {
    let out = "";
    assert.equal(main(["data", file, ...args], (s) => { out += s; }, () => {}), code);
    assert.ok(out.includes(said), out);
  }
});

test("run --keep", () => {
  const folder = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "falseok-")), "new");
  const block = Buffer.from("<html><title>Just a moment...</title><script src='/cdn-cgi/challenge-platform/x'></script></html>");
  const watch = new Watch({ folder });
  for (let i = 0; i < 7; i++) {
    watch.add({ status: 200, headers: [["Content-Type", "text/html"], ["Set-Cookie", "id=secret"]], method: "GET", url: `https://a.example/${i}`, final_url: null, client: "fetch", sent: null }, block, 0);
  }
  const text = fs.readFileSync(path.join(folder, "kept.jsonl"), "utf8");
  const kept = text.trim().split("\n").map((l) => JSON.parse(l));
  assert.equal(kept.length, 5);
  assert.deepEqual(fs.readFileSync(path.join(folder, kept[0].file)), block);
  assert.deepEqual([kept[0].url, kept[0].verdict, kept[0].status], ["https://a.example/0", "challenge", 200]);
  assert.ok(!text.includes("secret"));
  const again = new Watch({ folder }); // a second run in the same second writes over nothing
  again.add({ status: 200, headers: [], method: "GET", url: "https://a.example/again", final_url: null, client: "fetch", sent: null }, Buffer.concat([block, Buffer.from("<!-- 2 -->")]), 0);
  assert.deepEqual(fs.readFileSync(path.join(folder, kept[0].file)), block);
  assert.equal(fs.readdirSync(folder).filter((n) => n.endsWith(".html")).length, 6);
});
