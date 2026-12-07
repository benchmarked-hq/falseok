"use strict";
// 0.6: the caller-driven "not found" probe in SiteMemory, on the scenarios shared with the Python tests
// (tests/data/probe_cases.json holds the Python package's answers), plus a few direct cases.
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { SiteMemory, checkPagesWithMemory } = require("..");

const DATA = JSON.parse(fs.readFileSync(path.join(__dirname, "../../tests/data/probe_cases.json"), "utf8"));

const brief = (r) => ({ verdict: r.verdict, confidence: r.confidence, action: r.action, reason: r.reason,
  signals: r.signals.map((s) => s.id) });

/** toDict() with the 64-bit hashes as text, numbers as plain numbers (as the Python side writes it). */
function plain(d) {
  const rec = (r) => ({ k: r.k, r: r.r, n: Number(r.n), h: String(r.h), t: Number(r.t), ...(r.a === undefined ? {} : { a: r.a }) });
  const put = (o, k, value) => Object.defineProperty(o, k, { value, writable: true, enumerable: true, configurable: true });
  const out = { version: d.version, per_host: d.per_host, hosts: {} };
  for (const [h, rs] of Object.entries(d.hosts)) put(out.hosts, h, rs.map(rec)); // a host may be named "__proto__"
  if (d.probes) {
    out.probes = {};
    for (const [h, e] of Object.entries(d.probes)) put(out.probes, h, { honest: e.honest, p: e.p, f: e.f.map(rec), to: e.to });
  }
  return out;
}

function runCase(c, bodies) {
  const body = (v) => (typeof v === "string" && v.startsWith("@") ? bodies[v.slice(1)] : v);
  const opt = (v) => (v === undefined ? null : v);
  let mem = new SiteMemory(c.per_host);
  return c.steps.map((s) => {
    try {
      switch (s.op) {
        case "probe_url": return mem.probeUrl(s.url, { seed: opt(s.seed) });
        case "register": return mem.registerProbe(s.url, { status: opt(s.status), body: opt(body(s.body)),
          headers: opt(s.headers), finalUrl: opt(s.final_url), anchor: opt(s.anchor) });
        case "check": return brief(mem.checkPage(body(s.html), { url: opt(s.url), finalUrl: opt(s.final_url),
          status: opt(s.status), headers: opt(s.headers), learn: s.learn === undefined ? true : s.learn }));
        case "batch": return checkPagesWithMemory(s.items.map((i) => ({ html: body(i.html), url: opt(i.url),
          finalUrl: opt(i.final_url) })), { memory: mem }).map(brief);
        case "dict": return plain(mem.toDict());
        case "roundtrip": mem = SiteMemory.loads(mem.dumps()); return mem.size;
        case "load": mem = SiteMemory.loads(s.text); return mem.size;
        default: throw new Error(s.op);
      }
    } catch (e) {
      if (e.name === "ValueError" || /^not a falseok memory file/.test(e.message)) return { error: "ValueError" };
      throw e;
    }
  });
}

test("the shared probe scenarios give Python's answers", () => {
  assert.ok(DATA.cases.length >= 30);
  for (const c of DATA.cases) assert.deepStrictEqual(runCase(c, DATA.bodies), c.expect, c.name);
});

const page = (title, words, salt) => {
  const text = Array.from({ length: words }, (_, i) => `${salt}${i % 97}x${(i * 7) % 13}`).join(" ");
  return `<html><head><title>${title}</title></head><body><main><p>${text}</p></main></body></html>`;
};

test("registerProbe reads a status as checkPage does; bytes addresses are UTF-8 text", () => {
  const m = new SiteMemory();
  assert.strictEqual(m.registerProbe("https://a.example/zz1", { status: "404" }).kind, "honest");
  assert.strictEqual(m.registerProbe("https://a.example/zz3", { status: " 200 ", body: "<p>x</p>" }).kind, "unknown");
  assert.strictEqual(m.registerProbe("https://a.example/zz4", { status: 99999 }).kind, "unknown");
  assert.strictEqual(m.probeUrl(Buffer.from("https://a.example/x/y"), { seed: 1 }), m.probeUrl("https://a.example/x/y", { seed: 1 }));
  assert.strictEqual(m.probeUrl(new Uint8Array(Buffer.from("https://a.example/x/y")), { seed: 1 }),
    m.probeUrl("https://a.example/x/y", { seed: 1 }));
  assert.deepStrictEqual(m.registerProbe(Buffer.from("https://b.example/zz"), { status: 404 }), { host: "b.example", kind: "honest" });
  assert.strictEqual(m.registerProbe("https://c.example/zz", { finalUrl: new Uint8Array(Buffer.from("/gone")) }).kind, "redirect");
  assert.throws(() => m.probeUrl(Buffer.alloc(0)), (e) => e.name === "ValueError");
});

test("random probe addresses differ, seeded ones repeat", () => {
  const m = new SiteMemory();
  assert.notStrictEqual(m.probeUrl("https://shop.example/a"), m.probeUrl("https://shop.example/a"));
  assert.strictEqual(m.probeUrl("https://shop.example/a", { seed: 3 }), m.probeUrl("https://shop.example/a", { seed: 3 }));
});

test("without a probe the memory is unchanged; saved probes load back", () => {
  const nf = page("Shop", 200, "nf");
  const a = new SiteMemory();
  const b = new SiteMemory();
  b.registerProbe("https://other.example/zz", { status: 404 });
  for (const u of ["https://shop.example/", "https://shop.example/a", "https://shop.example/b"]) {
    assert.deepStrictEqual(a.checkPage(nf, { url: u }), b.checkPage(nf, { url: u }));
  }
  assert.ok(!("probes" in a.toDict()));
  b.registerProbe("https://shop.example/zz", { body: nf });
  const file = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "falseok-")), "m.json");
  b.save(file);
  assert.strictEqual(SiteMemory.load(file).dumps(), b.dumps());
});
