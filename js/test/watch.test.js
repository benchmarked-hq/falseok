"use strict";
// `falseok run`: a scraper started as it is, against a site on this machine. The Python package has the same cases.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs");
const http = require("http");
const os = require("os");
const path = require("path");
const zlib = require("zlib");
const { spawn, spawnSync } = require("child_process");
const contract = require("./fixtures/contract.json");

const BIN = path.join(__dirname, "..", "bin", "falseok.js");
const GOOD = (n) => `<html><head><title>Lamp ${n}</title></head><body><h1>Lamp ${n}</h1>${"<p>A brass lamp with a linen shade, made by hand in a small workshop. It takes one bulb.</p>".repeat(6)}</body></html>`;
const BLOCK = '<html><head><title>Just a moment...</title><script src="/cdn-cgi/challenge-platform/h/b/orchestrate/chl_page/v1"></script></head><body>Checking your browser before accessing the site.</body></html>';
const READ = `const fs = require("fs"), http = require("http"), base = process.argv[2];
const plain = (p) => new Promise((ok) => http.get(base + p, (r) => { r.resume(); r.on("end", ok); }));
const get = async (p, o) => (await fetch(base + p, o)).text();
`;
let server;
let base;
let seen;

test.before(() => new Promise((ready) => {
  server = http.createServer((q, r) => {
    const [, kind, name] = q.url.split("/");
    const page = (body, headers = {}, status = 200) => r.writeHead(status, { "content-type": "text/html", ...headers }).end(body);
    if (kind === "block") page(BLOCK);
    else if (kind === "zipped") page(zlib.brotliCompressSync(BLOCK), { "content-encoding": "br" });
    else if (kind === "second") page(seen.has(name) ? GOOD(name) : (seen.add(name), BLOCK));
    else if (kind === "moved") page("", { location: `/good/${name}` }, 302);
    else if (kind === "down") page("<h1>503 Service Unavailable</h1>", {}, 503);
    else if (kind === "robots.txt") page("User-agent: *\nAllow: /", { "content-type": "text/plain" });
    else if (kind === "picture") page("PNG", { "content-type": "image/png" });
    else if (kind === "api") page("{}", { "content-type": "application/json" });
    else page(GOOD(name));
  }).listen(0, "127.0.0.1", () => {
    base = `http://127.0.0.1:${server.address().port}`;
    ready();
  });
}));
test.after(() => server.close());

/** A folder with the scraper in it and the command line that runs it under falseok. */
function scraper(t, code, options) {
  seen = new Set();
  const here = fs.mkdtempSync(path.join(os.tmpdir(), "falseok-test-"));
  t.after(() => fs.rmSync(here, { recursive: true, force: true }));
  fs.writeFileSync(path.join(here, "scraper.js"), `${READ}(async () => {${code}})();`);
  return [here, [BIN, "run", ...options, process.execPath, "scraper.js", base]];
}

function falseok(t, code, ...options) {
  const [cwd, args] = scraper(t, code, options);
  return new Promise((done) => {
    const p = spawn(process.execPath, args, { cwd });
    let out = "";
    let err = "";
    p.stdout.on("data", (d) => { out += d; });
    p.stderr.on("data", (d) => { err += d; });
    p.on("close", (status) => done({ status, out, err, read: (name) => JSON.parse(fs.readFileSync(path.join(cwd, name), "utf8")) }));
  });
}

test("every response is judged", async (t) => {
  const r = await falseok(t, `
    for (const p of ["good/1", "block/1", "zipped/1", "second/1", "second/1", "moved/2", "down/1", "robots.txt", "picture/1"]) await get("/" + p);
    await get("/api/1", { method: "POST", body: "q=1" });
    await plain("/zipped/2");
    console.log("saved, 0 errors");`, "-o", "run.json");
  assert.deepEqual([r.status, r.out], [0, "saved, 0 errors\n"], r.err);
  const report = r.read("run.json");
  assert.deepEqual(report.results.map((x) => x.verdict),
    ["ok", "challenge", "challenge", "challenge", "ok", "ok", report.results[6].verdict, "ok", "ok", "challenge"]);
  assert.equal(report.results[5].url, `${base}/moved/2`);
  assert.equal(report.results[5].final_url, `${base}/good/2`);
  const site = report.run.sites["127.0.0.1"];
  assert.deepEqual([site.responses, site.false, site.errors, site.first.response], [10, 4, 1, 2]);
  assert.deepEqual(Object.keys(report.run), contract.run);
  assert.match(r.err, /10 responses from 1 site, 4 not the page although the status said OK/);
  assert.match(r.err, /3 addresses never gave the page:/); // not the one that came back good
  assert.ok(!r.err.includes("/second/1"));
});

test("rows from block pages", async (t) => {
  const r = await falseok(t, `
    const rows = [];
    for (const p of ["good/1", "block/1", "good/2", "second/1", "second/1", "good/3", "good/4", "good/5", "good/6"]) {
      const page = await get("/" + p);
      rows.push({ link: base + "/" + p + "/#top", title: /<title>(.*?)</.exec(page)[1], price: page.includes("Lamp") ? 9 : null });
    }
    rows.push({ link: null, title: "Just a  moment...", price: null });
    fs.writeFileSync("rows.json", JSON.stringify(rows));`, "--data", "rows.json", "-o", "run.json");
  assert.equal(r.status, 0, r.err);
  const { rows } = r.read("run.json");
  assert.deepEqual(Object.keys(rows[0]), contract.run_row);
  assert.deepEqual(rows.map((x) => [x.row, x.by, x.empty]),
    [[2, "address", ["price"]], [4, "title", ["price"]], [10, "title", ["link", "price"]]]);
  assert.match(r.err, /rows\.json: 3 of 10 rows came from a page that was not real/);
});

test("a folder of rows, exit codes, rows that are not of this run", async (t) => {
  const folder = await falseok(t, `
    fs.mkdirSync("rows");
    for (const [n, p] of ["good/1", "block/1"].entries()) {
      await get("/" + p);
      fs.writeFileSync("rows/" + n + ".json", JSON.stringify({ url: base + "/" + p, tags: ["a", "b"] }));
    }
    fs.writeFileSync("rows/__metadata__.json", "{}");`, "--data", "rows");
  assert.match(folder.err, /rows: 1 of 2 rows came from a page that was not real/);
  assert.equal((await falseok(t, 'await get("/block/1"); process.exit(7);')).status, 7);
  const blocks = "for (const n of [1, 2, 3]) await get(`/block/${n}`);";
  const over = await falseok(t, blocks, "--fail-rate", "0.5", "--fail-rate-min=3");
  assert.equal(over.status, 3);
  assert.match(over.err, /fail rate over 0\.5 for 127\.0\.0\.1: 3 of the last 3 pages not ok/);
  assert.equal((await falseok(t, blocks, "--allow", "challenge,empty_shell", "--fail-rate", "0.5", "--fail-rate-min", "3")).status, 0);
  const none = await falseok(t, "", "--data", "none.json");
  assert.equal(none.status, 2);
  assert.match(none.err, /none\.json: the command did not write it/);
  const old = await falseok(t, 'fs.writeFileSync("old.json", "[]"); fs.utimesSync("old.json", 1, 1);', "--data", "old.json");
  assert.match(old.err, /old\.json: not written by this run/);
  for (const [args, said] of [[["no-such-command"], /cannot start no-such-command: No such file/], [[], /needs the command/]]) {
    const p = spawnSync(process.execPath, [BIN, "run", ...args], { encoding: "utf8" });
    assert.equal(p.status, 2);
    assert.match(p.stderr, said);
  }
});

test("the scraper never pays for the hook", async (t) => {
  const r = await falseok(t, `
    fs.rmSync(process.env.FALSEOK_RUN_DIR, { recursive: true });
    fs.mkdirSync(process.env.FALSEOK_RUN_DIR, 0o500);
    console.log((await get("/good/1")).length > 100);`);
  assert.deepEqual([r.status, r.out], [0, "true\n"], r.err);
});

test("a stopped run still reports", { skip: process.platform === "win32" }, async (t) => {
  const [cwd, args] = scraper(t, 'await get("/block/1"); console.log("ready"); setTimeout(() => {}, 60000);', []);
  const p = spawn(process.execPath, args, { cwd });
  let err = "";
  p.stderr.on("data", (d) => { err += d; });
  await new Promise((ready) => p.stdout.once("data", ready));
  await new Promise((ok) => setTimeout(ok, 300));
  p.kill("SIGTERM");
  const code = await new Promise((ok) => p.on("close", ok));
  assert.equal(code, 128 + os.constants.signals.SIGTERM);
  assert.match(err, /1 not the page although the status said OK/);
});

test("a python scraper", { skip: spawnSync("python3", ["--version"]).status !== 0 }, async (t) => {
  const [cwd] = scraper(t, "", []);
  fs.writeFileSync(path.join(cwd, "s.py"), "import sys, urllib.request as u\nfor p in ('good/1', 'block/1', 'moved/2'): u.urlopen(sys.argv[1] + '/' + p).read()\n");
  const p = spawn(process.execPath, [BIN, "run", "-o", "run.json", "python3", "s.py", base], { cwd });
  await new Promise((ok) => p.on("close", ok));
  const { results } = JSON.parse(fs.readFileSync(path.join(cwd, "run.json"), "utf8"));
  assert.deepEqual(results.map((x) => [x.client, x.verdict, x.url]),
    [["urllib", "ok", `${base}/good/1`], ["urllib", "challenge", `${base}/block/1`], ["urllib", "ok", `${base}/moved/2`]]);
});
