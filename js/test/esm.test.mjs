// ESM import: the named exports and the default export are the CommonJS ones.
import test from "node:test";
import assert from "node:assert";
import { createRequire } from "node:module";
import falseok, { checkPage, checkPages, loadSignatures, VERDICTS, version } from "falseok";

const require = createRequire(import.meta.url);

test("ESM import gives the same functions as require", () => {
  const cjs = require("falseok");
  assert.strictEqual(checkPage, cjs.checkPage);
  assert.strictEqual(checkPages, cjs.checkPages);
  assert.strictEqual(loadSignatures, cjs.loadSignatures);
  assert.strictEqual(VERDICTS, cjs.VERDICTS);
  assert.strictEqual(version, cjs.version);
  assert.strictEqual(falseok, cjs);
  assert.strictEqual(checkPage("<html><title>Just a moment...</title></html>").verdict, "challenge");
});

test("ESM import has the report and badge functions", async () => {
  const esm = await import("falseok");
  const cjs = require("falseok");
  for (const name of ["summary", "buildReport", "writeReport", "badgeSvg", "badgeMarkdown"]) {
    assert.strictEqual(typeof esm[name], "function", name);
    assert.strictEqual(esm[name], cjs[name], name);
  }
});
