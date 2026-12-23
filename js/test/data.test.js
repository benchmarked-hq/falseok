"use strict";
// 1.0: the promise in docs/stability.md, and the dataset check with the same bytes as `falseok data` in Python.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const f = require("..");
const { main } = require("../bin/falseok.js");
const contract = require("./fixtures/contract.json");
const expected = require("./expected.json").data_check;

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "falseok-"));
test.after(() => fs.rmSync(tmp, { recursive: true }));

function cli(...args) {
  const here = process.cwd();
  process.chdir(tmp);
  let out = "";
  try {
    const code = main(args, (s) => { out += s; }, () => {}, false);
    return [out, code];
  } finally {
    process.chdir(here);
  }
}

for (const c of require("./fixtures/data-check.json")) {
  test(`data: ${c.name}`, () => {
    fs.writeFileSync(path.join(tmp, c.file), c.today);
    if (c.before !== null) fs.writeFileSync(path.join(tmp, "before.json"), c.before);
    assert.deepEqual(cli("data", c.file, ...c.args, ...(c.before === null ? [] : ["--vs", "before.json"])), expected[c.name]);
  });
}

test("plain objects", () => {
  const today = [{ id: 1, tags: ["a"], when: new Date(0) }, { id: 2, tags: [], when: new Date(1) }];
  assert.equal(f.checkRows(today).ok, true);
  assert.equal(f.checkRows(today, { require: { tags: 0.5 } }).ok, true);
  assert.deepEqual(f.checkRows(today, { require: ["tags", "when"] }).issues.map((i) => i.field), ["tags"]);
  assert.equal(f.compare([{ id: 1 }], [{ id: 1 }, { id: 2 }]).issues[0].kind, "rows_dropped");
  assert.equal(f.checkRows([{ t: new Date(0) }, { t: new Date(1) }]).ok, true); // a millisecond apart is not a repeat
  class Row { constructor(id) { this.id = id; } }
  assert.equal(f.checkRows([new Row(1), new Row(2), null, "x"]).rows, 2);
  assert.throws(() => f.compare([], null, { minRows: 0 }), /min_rows/);
  fs.writeFileSync(path.join(tmp, "rows.json"), '{"items": [{"id": 1, "x": {"y": [1.5]}}]}');
  assert.deepEqual(f.loadRows(path.join(tmp, "rows.json")), [{ id: 1, x: { y: [1.5] } }]);
});

test("rows that cannot be walked, and bytes", () => {
  const row = { id: 1 };
  row.self = row;
  for (const check of [f.compare, f.checkRows]) assert.throws(() => check([row]), /refers to itself/);
  assert.equal(f.checkRows([{ b: Buffer.from([254]) }, { b: Buffer.from([255]) }]).ok, true);
  fs.writeFileSync(path.join(tmp, "deep.json"), `[{"a":${"[".repeat(5000)}0${"]".repeat(5000)}}]`);
  assert.deepEqual(cli("data", "deep.json"), ["ok: 1 rows\n", 0]);
});

test("a product code is no error, a declared problem is", () => {
  const product = { sku: "A1", title: "Desk", code: 403, price: 20, stock: 9 };
  assert.equal(f.checkApi(product).verdict, "ok");
  assert.equal(f.checkApi({ success: true, message: "found", code: 403, item: { id: 1 } }).verdict, "ok");
  assert.equal(f.checkApi({ ...product, message: "no access" }).verdict, "soft_block");
  const problem = { type: "about:blank", title: "Request throttled", detail: "quota exceeded" };
  assert.equal(f.checkApi(problem, { headers: { "Content-Type": "application/problem+json" } }).verdict, "rate_limited");
});

test("the promise", () => {
  assert.deepEqual([...f.VERDICTS].sort(), [...contract.verdicts].sort());
  assert.deepEqual(Object.keys(f).sort(), contract.javascript);
  const r = f.checkPage("<title>Just a moment...</title>");
  assert.deepEqual(Object.keys(r), contract.page_result);
  assert.deepEqual(Object.keys(r.signals[0]), contract.signal);
  const d = f.compare([], []);
  assert.deepEqual(Object.keys(d), contract.data_result);
  assert.deepEqual(Object.keys(d.issues[0]), contract.issue);
  assert.equal(f.version, require("../package.json").version);
});

test("a JSON error through checkResponse", () => {
  const res = (data) => ({ status: 200, data });
  for (const check of [f.checkResponse, (...a) => new f.SiteMemory().checkResponse(...a)]) {
    assert.equal(check(res({ error: "quota" })).verdict, "rate_limited");
    assert.equal(check(res('{"items": [1], "error": null}')).verdict, "ok");
    assert.equal(check(res({ error: "quota" }), null, { allowCategories: ["rate_limited"].values() }).verdict, "ok");
  }
});

test("an empty 202 is not ready yet", () => {
  assert.equal(f.checkPage("", { status: 202 }).action, "retry");
  assert.equal(f.checkPage("", { status: 200 }).action, "drop");
});
