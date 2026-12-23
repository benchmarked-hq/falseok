"use strict";
// The report, the badge and the hint line: the same bytes as the Python package (expected.json, "report").
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const os = require("os");
const path = require("path");
const falseok = require("..");
const { loadResults, suggestionLine } = require("../lib/report");
const { main } = require("../bin/falseok.js");

const ROOT = path.join(__dirname, "..", "..");
const E = require("./expected.json").report;
const ALL_JSON = require("./expected.json").multi.all_json[0];
const WHEN = "2026-12-06 12:00";

/** The made-up saved results gen_expected.py builds (every 5th page a challenge, every 3rd low confidence). */
function synthetic(n) {
  return Array.from({ length: n }, (_, i) => ({ file: `p${i}.html`, verdict: i % 5 === 0 ? "challenge" : "ok",
    confidence: i % 3 === 0 ? "low" : "high", reason: "made up", action: "keep" }));
}

/** The CLI in this process, from the repo root: [stdout, stderr, exit code]; tty says whether stderr is a terminal. */
function run(argv, tty = false) {
  const here = process.cwd();
  process.chdir(ROOT);
  let out = "";
  let err = "";
  try {
    const code = main(argv, (s) => { out += s; }, (s) => { err += s; }, tty);
    return [out, err, code];
  } finally {
    process.chdir(here);
  }
}

/** Run fn with FALSEOK_QUIET set to value (undefined = unset), then put it back. */
function withQuiet(value, fn) {
  const old = process.env.FALSEOK_QUIET;
  if (value === undefined) delete process.env.FALSEOK_QUIET;
  else process.env.FALSEOK_QUIET = value;
  try {
    return fn();
  } finally {
    if (old === undefined) delete process.env.FALSEOK_QUIET;
    else process.env.FALSEOK_QUIET = old;
  }
}

test("badgeSvg: the same bytes as Python for every case", () => {
  E.badge_cases.forEach((c, i) => assert.strictEqual(falseok.badgeSvg(...c), E.badges[i], JSON.stringify(c)));
  assert.strictEqual(falseok.badgeSvg(), E.badges[0]);
});

test("badgeSvg: the brand badge, system fonts only, every text run placed", () => {
  const svg = falseok.badgeSvg();
  assert.match(svg, /^<svg [^>]*width="170" height="32"[^>]*aria-label="falseok: checked"/);
  for (const word of ["@font-face", "@import", "url(", "<style", "href"]) assert.ok(!svg.includes(word), word);
  assert.deepStrictEqual(svg.match(/https?:\/\/[^"]+/g), ["http://www.w3.org/2000/svg"]);
  assert.strictEqual((svg.match(/<text x="/g) || []).length, 4);
  const big = falseok.badgeSvg(1240, 1203);
  assert.match(big, /textLength="172.8"[^>]*>1,240 pages · 97% usable</);
});

test("badgeSvg: refuses impossible numbers", () => {
  assert.throws(() => falseok.badgeSvg(10, 11), RangeError);
  assert.throws(() => falseok.badgeSvg(null, 3), RangeError);
  assert.throws(() => falseok.badgeSvg(-1), RangeError);
});

test("badgeMarkdown: the same lines as Python", () => {
  const got = E.badge_cases.map((c) => falseok.badgeMarkdown(...c));
  got.push(falseok.badgeMarkdown(1240, 1203, { image: "docs/b.svg", link: "report.html" }));
  assert.deepStrictEqual(got, E.markdown);
});

test("suggestion line: the same text and threshold as Python, hidden by FALSEOK_QUIET", () => {
  withQuiet(undefined, () => {
    for (const [n, line] of Object.entries(E.hints)) assert.strictEqual(suggestionLine(Number(n)), line, n);
  });
  withQuiet(" 1 ", () => assert.strictEqual(suggestionLine(100000), null));
  withQuiet("0", () => assert.notStrictEqual(suggestionLine(100000), null));
});

test("buildReport: the same HTML as Python on the stored pages, hostile entries and big runs", () => {
  const pages = JSON.parse(ALL_JSON).results;
  assert.strictEqual(falseok.buildReport(pages, { title: "Stored <pages> & 'quotes'", generated: WHEN }), E.pages);
  assert.deepStrictEqual(falseok.summary(pages), E.pages_summary);
  const hostile = loadResults(path.join(ROOT, "js/test/fixtures/report_results.json"));
  assert.strictEqual(falseok.buildReport(hostile, { generated: WHEN }), E.hostile);
  assert.deepStrictEqual(JSON.parse(JSON.stringify(falseok.summary(hostile))), E.hostile_summary);
  assert.strictEqual(falseok.buildReport([]), E.empty);
  assert.strictEqual(falseok.buildReport(synthetic(1240), { title: "Big run", generated: WHEN }), E.synthetic_1240);
  assert.strictEqual(falseok.buildReport(synthetic(3000)), E.synthetic_3000);
});

test("buildReport: checkPage results directly, loads nothing", () => {
  const html = falseok.buildReport(falseok.checkPages(["<html><title>Just a moment...</title></html>", "x".repeat(10)]));
  assert.ok(html.includes("Checked with <a href=\"https://github.com/benchmarked-hq/falseok\">falseok</a>"));
  assert.ok(!/<script|<link|<img|@import|url\(/.test(html));
  assert.ok(html.includes("default-src 'none'"));
});

test("writeReport: writes the file and returns the numbers without the rows", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "falseok-report-"));
  try {
    const file = path.join(dir, "r.html");
    const s = falseok.writeReport(synthetic(10), file, { title: "t" });
    assert.strictEqual(fs.readFileSync(file, "utf8"), falseok.buildReport(synthetic(10), { title: "t" }));
    assert.strictEqual(s.checked, 10);
    assert.strictEqual(s.usable, 8);
    assert.ok(!("not_ok" in s));
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("CLI report and badge: files written, the same lines as Python", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "falseok-cli-"));
  try {
    const res = path.join(dir, "r.json");
    const html = path.join(dir, "r.html");
    const svg = path.join(dir, "b.svg");
    fs.writeFileSync(res, run(["page", "tests/pages/ok_product.html", "tests/pages/block_datadome.html", "--json"])[0]);
    assert.deepStrictEqual(run(["report", res, "-o", html, "--title", "Shop crawl"]), [`${html}: 2 pages, 1 usable (50%)\n`, "", 0]);
    const page = fs.readFileSync(html, "utf8");
    assert.ok(page.includes("Shop crawl"));
    assert.match(page, / on 20\d\d-\d\d-\d\d \d\d:\d\d\./);
    assert.deepStrictEqual(run(["badge", res, "--output", svg]),
      [`[![checked with falseok: 2 pages · 50% usable](${svg})](https://github.com/benchmarked-hq/falseok)\n`, "", 0]);
    assert.strictEqual(fs.readFileSync(svg, "utf8"), falseok.badgeSvg(2, 1));
    assert.strictEqual(run(["badge", "-o", svg])[2], 0);
    assert.strictEqual(fs.readFileSync(svg, "utf8"), falseok.badgeSvg());
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("CLI report and badge: errors and usage as in Python", () => {
  assert.deepStrictEqual(run(["report"]), ["", "usage: falseok report [-h] [-o FILE] [--title TITLE] results\n"
    + "falseok report: error: the following arguments are required: results\n", 2]);
  assert.deepStrictEqual(run(["badge", "a", "b"]), ["", "usage: falseok [-h] [--version] {run,page,api,report,badge,data} ...\n"
    + "falseok: error: unrecognized arguments: b\n", 2]);
  assert.deepStrictEqual(run(["report", "x.json", "-o"]), ["", "usage: falseok report [-h] [-o FILE] [--title TITLE] results\n"
    + "falseok report: error: argument -o/--output: expected one argument\n", 2]);
  assert.deepStrictEqual(run(["report", "/nonexistent/r.json"]),
    ["", "falseok: [Errno 2] No such file or directory: '/nonexistent/r.json'\n", 2]);
  assert.deepStrictEqual(run(["report", "js/test/fixtures/urls.txt"]),
    ["", "falseok: Expecting value: line 1 column 1 (char 0)\n", 2]);
  assert.match(run(["report", "-h"])[0], /^usage: falseok report /);
  assert.match(run(["badge", "-h"])[0], /^usage: falseok badge /);
  assert.match(run(["-h"])[0], /badge {15}write a README badge/);
});

test("CLI hint line: 100+ files on a terminal only, never with --json, hidden by FALSEOK_QUIET", () => {
  const files = Array(100).fill("tests/pages/ok_product.html");
  withQuiet(undefined, () => {
    const [out, err, code] = run(["page", ...files], true);
    assert.strictEqual(code, 0);
    assert.strictEqual(err, `${suggestionLine(100)}\n`);
    assert.ok(!out.includes("falseok report"));
    assert.strictEqual(run(["page", ...files.slice(1)], true)[1], "");
    assert.strictEqual(run(["page", ...files], false)[1], "");
    assert.strictEqual(run(["page", ...files, "--json"], true)[1], "");
  });
  withQuiet("1", () => assert.strictEqual(run(["page", ...files], true)[1], ""));
});
