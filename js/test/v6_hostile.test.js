"use strict";
// Hostile and broken inputs (tests/data/v6_hostile.json, shared with the Python tests): the same results as Python.
// Cases listed in expected_failures differ today and are skipped for that property until the fix lands.
const test = require("node:test");
const assert = require("node:assert");
const path = require("path");
const { checkPage, checkApi, SiteMemory, checkPagesWithMemory } = require("..");
const { loads, dumps } = require("../lib/pyjson.js");

const DATA = require(path.join(__dirname, "..", "..", "tests", "data", "v6_hostile.json"));
const NAMES = { final_url: "finalUrl", min_text: "minText", disable_ids: "disableIds", allow_categories: "allowCategories",
  empty_is_error: "emptyIsError" };
const XFAIL = new Map();
for (const x of DATA.expected_failures) {
  if (!XFAIL.has(x.id)) XFAIL.set(x.id, new Set());
  XFAIL.get(x.id).add(x.property);
}

/** The fixture's tagged JSON as JS values: {$b} Buffer, {$o} object in order, {$json} Python-parsed, {$n} NaN/Infinity. */
function un(v) {
  if (Array.isArray(v)) return v.map(un);
  if (v && typeof v === "object") {
    if ("$b" in v) return Buffer.from(v.$b, "base64");
    if ("$json" in v) return loads(v.$json);
    if ("$n" in v) return v.$n === "nan" ? NaN : v.$n === "inf" ? Infinity : -Infinity;
    const o = {};
    for (const [k, x] of "$o" in v ? v.$o : Object.entries(v)) {
      Object.defineProperty(o, k, { value: un(x), enumerable: true, writable: true, configurable: true });
    }
    return o;
  }
  return v;
}

/** Python keyword arguments as JS options, with the fixture's fixed "now". */
function opts(o) {
  const out = { now: DATA.now };
  for (const [k, x] of Object.entries(un(o))) out[NAMES[k] || k] = x;
  return out;
}

/** One case through the JS port, as plain JSON data. */
function run(c) {
  if (c.op === "memory") {
    const mem = c.per_host === null ? new SiteMemory() : new SiteMemory(un(c.per_host));
    const steps = c.steps.map((s) => Object.assign(opts(s.opts), { html: un(s.body) }));
    const res = c.mode === "batch" ? checkPagesWithMemory(steps, { memory: mem })
      : steps.map(({ html, ...o }) => mem.checkPage(html, o));
    return { results: JSON.parse(JSON.stringify(res)), saved: mem.dumps() };
  }
  if (c.op === "api") return JSON.parse(dumps(checkApi(un(c.body), opts(c.opts)), { intNumbers: true }));
  return JSON.parse(JSON.stringify(checkPage(un(c.body), opts(c.opts))));
}

test("v6 hostile fixture is there", () => {
  assert.ok(DATA.cases.length >= 250);
});

test("v6 hostile inputs: same results as Python", () => {
  let checked = 0;
  for (const c of DATA.cases) {
    const skip = XFAIL.get(c.id) || new Set();
    if (skip.has("P5") || skip.has("P1-js") || skip.has("P3-js") || c.expected === null) continue;
    if (c.expected.error) {
      assert.throws(() => run(c), undefined, c.id);
    } else {
      assert.deepStrictEqual(run(c), c.expected, c.id);
    }
    checked += 1;
  }
  assert.ok(checked >= 200, `only ${checked} cases compared`);
});
