"use strict";
// CLI tests: stdout, stderr and exit code byte-identical to the Python `falseok page` on every stored page.
const test = require("node:test");
const assert = require("node:assert");
const path = require("path");
const fs = require("fs");
const { spawnSync } = require("child_process");
const { main, pyFloat, pyG } = require("../bin/falseok.js");

const ROOT = path.join(__dirname, "..", "..");
const BIN = path.join(__dirname, "..", "bin", "falseok.js");
const expected = require("./expected.json");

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

/** The CLI as a separate process, from the repo root. */
function spawn(argv, input) {
  const p = spawnSync(process.execPath, [BIN, ...argv], { cwd: ROOT, input, encoding: "utf8" });
  return [p.stdout, p.stderr, p.status];
}

for (const [name, cases] of Object.entries(expected.cli)) {
  for (const [kase, args] of Object.entries(expected.cli_cases)) {
    test(`page ${name} ${kase}: same output as Python`, () => {
      assert.deepStrictEqual(run(["page", `tests/pages/${name}`, ...args]), cases[kase]);
    });
  }
}

const every = Object.keys(expected.cli).map((n) => `tests/pages/${n}`);
const MULTI = {
  all_text: ["page", ...every],
  all_json: ["page", ...every, "--json"],
  missing_json: ["page", every[0], "tests/pages/no-such-file.html", "--json"],
  missing_text: ["page", "tests/pages/no-such-file.html"],
  bad_status: ["page", every[0], "--status", "42"],
  bad_allow: ["page", every[0], "--allow", "nope"],
  allow_disable: ["page", ...every, "--allow", "empty_shell", "--disable", "cf-just-a-moment,datadome"],
};
for (const [kase, argv] of Object.entries(MULTI)) {
  test(`${kase}: same output as Python (separate process)`, () => {
    assert.deepStrictEqual(spawn(argv), expected.multi[kase]);
  });
}

test("stdin with -, read once for every -", () => {
  const html = fs.readFileSync(path.join(ROOT, "tests", "pages", "block_datadome.html"));
  const [out, , code] = spawn(["page", "-", "-"], html);
  assert.strictEqual(code, 1);
  assert.strictEqual(out.split("\n").filter((l) => l.startsWith("-: challenge [DataDome]")).length, 2);
});

test("--header adds to --headers", () => {
  const [out, , code] = run(["page", "tests/pages/ok_product.html", "--status", "503", "--header", "Retry-After: 7"]);
  assert.strictEqual(code, 1);
  assert.match(out, /retry after 7 s\)\n$/);
  const [out2] = run(["page", "tests/pages/ok_product.html", "--status", "503", "--headers", "js/test/fixtures/headers.json",
    "--header", "X-Extra: 1"]);
  assert.match(out2, /retry after 2\.5 s\)\n$/);
});

test("data on a missing file: one line, exit code 2", () => {
  const [out, err, code] = spawn(["data", "today.json"]);
  assert.strictEqual(code, 2);
  assert.strictEqual(out, "");
  assert.strictEqual(err.trim().split("\n").length, 1);
  assert.match(err, /No such file/);
});

test("--version, usage errors", () => {
  assert.deepStrictEqual(run(["--version"]), [`falseok ${require("../package.json").version}\n`, "", 0]);
  assert.strictEqual(run([])[2], 2);
  assert.strictEqual(run(["page"])[2], 2);
  assert.strictEqual(run(["page", "x.html", "--status", "abc"])[2], 2);
  assert.strictEqual(run(["page", "x.html", "--bogus"])[2], 2);
  assert.strictEqual(run(["page", "--help"])[2], 0);
});

test("Python float formatting", () => {
  const cases = [[120, "120.0", "120"], [2.5, "2.5", "2.5"], [0, "0.0", "0"], [1e16, "1e+16", "1e+16"],
    [1234567, "1234567.0", "1.23457e+06"], [0.00001, "1e-05", "1e-05"], [0.0001, "0.0001", "0.0001"],
    [123456.5, "123456.5", "123456"], [999999.5, "999999.5", "1e+06"], [1234565, "1234565.0", "1.23456e+06"],
    [0.5, "0.5", "0.5"], [86400.25, "86400.25", "86400.2"], [Infinity, "Infinity", "inf"]];
  for (const [x, repr, g] of cases) {
    assert.strictEqual(pyFloat(x), repr, `repr ${x}`);
    assert.strictEqual(pyG(x), g, `g ${x}`);
  }
});
