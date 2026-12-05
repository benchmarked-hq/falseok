"use strict";
// checkApi, SiteMemory and the 0.5 commands: the same results, saved memory and CLI output as the Python package.
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { spawnSync } = require("child_process");
const { checkApi, SiteMemory, checkPagesWithMemory } = require("..");
const { main } = require("../bin/falseok.js");

const ROOT = path.join(__dirname, "..", "..");
const BIN = path.join(__dirname, "..", "bin", "falseok.js");
const expected = require("./expected.json");
const read = (p) => fs.readFileSync(path.join(ROOT, p));

/** The CLI in this process, from the repo root: [stdout, stderr, exit code]. */
function run(argv) {
  const here = process.cwd();
  process.chdir(ROOT);
  let out = "";
  let err = "";
  try {
    const code = main(argv, (s) => { out += s; }, (s) => { err += s; });
    return [out, err, code];
  } finally {
    process.chdir(here);
  }
}

for (const [file, cases] of Object.entries(expected.check_api.bodies)) {
  test(`checkApi ${file}: same as Python`, () => {
    const body = read(file);
    for (const [kase, opts] of Object.entries(expected.check_api.cases)) {
      assert.deepStrictEqual(checkApi(body, opts), cases[kase], kase);
    }
  });
}

test("checkApi on text bodies (wrappers, NaN, big numbers, duplicate keys): same as Python", () => {
  expected.check_api.texts.forEach((t, i) => assert.deepStrictEqual(checkApi(t), expected.check_api.text_results[i], t));
});

test("checkApi on parsed data", () => {
  assert.strictEqual(checkApi({ error: "boom" }).verdict, "http_error");
  assert.strictEqual(checkApi([{ id: 1 }]).verdict, "ok");
  assert.strictEqual(checkApi(new Map([["errors", [{ message: "login required" }]]])).verdict, "login_wall");
});

const M = expected.memory;
const items = M.items.map((it) => ({ html: read(it.file), url: it.url, finalUrl: it.final_url === undefined ? null : it.final_url }));

test("SiteMemory page by page: same results and saved text as Python", () => {
  const mem = new SiteMemory();
  items.forEach((it, i) => {
    const { html, ...opts } = it;
    assert.deepStrictEqual(mem.checkPage(html, opts), M.one_by_one[i], `item ${i}`);
  });
  assert.strictEqual(mem.dumps(), M.saved);
});

test("a memory saved by Python loads in JS and saves back the same", () => {
  const mem = SiteMemory.loads(M.saved);
  assert.strictEqual(mem.dumps(), M.saved);
  const file = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "falseok-")), "m.json");
  mem.save(file);
  assert.strictEqual(SiteMemory.load(file).dumps(), M.saved);
  assert.strictEqual(SiteMemory.fromDict(mem.toDict()).size, mem.size);
});

test("checkPagesWithMemory (perHost 1): same as Python", () => {
  assert.deepStrictEqual(checkPagesWithMemory(items, { memory: new SiteMemory(1) }), M.batch_per_host_1);
});

test("CLI page --urls/--memory and api: same output, exit codes and saved memory as Python", () => {
  const mem = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "falseok-")), "memory.json");
  const pair = ["page", "tests/pages/ok_product.html", "./tests/pages/ok_product.html"];
  const fix = "js/test/fixtures";
  const C = expected.cli_v05;
  assert.deepStrictEqual([...run([...pair, "--urls", `${fix}/urls.txt`, "--memory", mem]), fs.readFileSync(mem, "utf8")], C.memory_new);
  assert.deepStrictEqual([...run([...pair, "tests/pages/ok_short_contact.html", "--urls", `${fix}/urls.json`, "--memory", mem,
    "--json"]), fs.readFileSync(mem, "utf8")], C.memory_again_json);
  assert.deepStrictEqual(run([...pair, "--urls", `${fix}/urls.json`]), C.urls_only);
  assert.deepStrictEqual(run([...pair, "--urls", `${fix}/urls_bad.txt`]), C.urls_bad);
  assert.deepStrictEqual(run([...pair, "--memory", mem]), C.memory_no_address);
  assert.deepStrictEqual(run([...pair, "--url", "https://a.example.com/", "--memory", `${fix}/urls.txt`]), C.memory_not_json);
  for (const name of ["api_rate.json", "api_empty.json", "api_cut.json", "api_ok.json"]) {
    assert.deepStrictEqual(run(["api", `${fix}/${name}`]), C[`api ${name}`], name);
    assert.deepStrictEqual(run(["api", `${fix}/${name}`, "--status", "200", "--json", "--empty-is-error"]), C[`api ${name} json`], name);
  }
  assert.deepStrictEqual(run(["api", "tests/pages/block_access_denied.html", "--headers", `${fix}/headers.json`, "--json"]), C["api html"]);
  assert.deepStrictEqual(run(["api", `${fix}/api_cut.json`, "--status", "503", "--headers", `${fix}/retry.txt`]), C["api retry"]);
  assert.deepStrictEqual(run(["api", `${fix}/no-such.json`, "--json"]), C["api missing"]);
  assert.deepStrictEqual(run(["api", `${fix}/api_ok.json`, "--status", "42"]), C["api bad status"]);
});

for (const cmd of ["report", "badge"]) {
  test(`${cmd} is not ported: one line, exit code 2`, () => {
    const p = spawnSync(process.execPath, [BIN, cmd, "x.json"], { cwd: ROOT, encoding: "utf8" });
    assert.strictEqual(p.status, 2);
    assert.strictEqual(p.stdout, "");
    assert.strictEqual(p.stderr.trim().split("\n").length, 1);
    assert.match(p.stderr, /Python package/);
  });
}
