"use strict";
// `falseok run`: start a scraper as it is, judge every response it gets, and tie its rows to the pages that were not
// real. The command runs with a small hook in each of its Python and Node processes (hooks/): the hook copies every
// response to a file, this process reads and judges the files while the command runs. The Python package's watch.py.
const fs = require("fs");
const os = require("os");
const pathlib = require("path");
const { spawn } = require("child_process");
const { checkPage, parts, squash } = require("./page");
const { jsonError } = require("./adapters");
const { loadRows, isEmpty } = require("./data");

const HOOKS = pathlib.join(__dirname, "hooks");
const SHOWN = 5; // addresses and rows printed; the file written with -o has them all
const KEEP_EACH = 5; // --keep: pages per site and verdict
const KEEP_BYTES = 1_000_000; // --keep: bytes per page

/** An address as rows and responses are matched: without scheme, "www.", fragment and closing slash; or null. */
function place(address) {
  if (typeof address !== "string" || !/^https?:\/\//i.test(address)) return null;
  const p = parts(address.trim());
  return p && p[0] ? p[0] + p[4].replace(/\/+$/, "") + (p[3] ? `?${p[3]}` : "") : null;
}

const who = (verdict, vendor) => verdict + (vendor ? ` [${vendor}]` : "");
const bump = (counts, key) => { counts[key] = (counts[key] || 0) + 1; };

/** Every text in a row, nested ones included. */
function* strings(value, depth = 0) {
  if (typeof value === "string") yield value;
  else if (depth < 4 && value !== null && typeof value === "object") {
    for (const v of Object.values(value)) yield* strings(v, depth + 1);
  }
}

/** The responses of one run, judged as they come. */
class Watch {
  constructor({ signatures, disableIds, allowCategories, keep = false, folder = null } = {}) {
    this.options = { signatures, disableIds, allowCategories };
    this.checked = 0;
    this.unread = 0;
    this.sites = {}; // host -> its counts; "false": not the page although the status said success
    this.last = new Map(); // request -> its last answer: a page that came back good on a second try is good
    this.titles = new Set(); // titles of the good pages
    this.entries = keep ? [] : null;
    this.start = Date.now() / 1000;
    this.folder = folder;
    this.kept = {};
    if (folder) fs.mkdirSync(folder, { recursive: true });
  }

  /** Judge the files that are ready in box, oldest first, and delete them. */
  read(box) {
    for (const name of fs.readdirSync(box).filter((n) => n.endsWith(".rsp")).sort()) {
      const path = pathlib.join(box, name);
      const file = fs.readFileSync(path);
      fs.unlinkSync(path);
      const line = file.indexOf(10);
      const meta = JSON.parse(file.subarray(0, line).toString("utf8"));
      if (meta.unread !== undefined) {
        this.unread += meta.unread;
        continue;
      }
      try {
        this.add(meta, file.subarray(line + 1), Number(name.split("-")[0]) / 1000);
      } catch { // one body that cannot be judged must not cost the scraper its run
        this.unread++;
      }
    }
  }

  add(meta, body, at) {
    const { method, url, final_url: finalUrl, status, headers, client, sent } = meta;
    const opts = { status, headers, url, finalUrl };
    for (const [k, v] of Object.entries(this.options)) if (v !== undefined && v !== null) opts[k] = v;
    const kind = (headers.find(([k]) => k.toLowerCase() === "content-type") || ["", "html"])[1].toLowerCase();
    if (method !== "GET" || !kind.includes("html")) {
      opts.minText = 0; // a robots.txt, a token or the reply to a POST may be short: only pages must hold text
    }
    if (client === "playwright") { // the document as sent: an app page is still empty before its scripts run
      opts.allowCategories = new Set([...(opts.allowCategories || []), "empty_shell"]);
    }
    const r = jsonError(checkPage(body, opts), body, opts);
    const isFalse = !r.ok && status < 400;
    this.checked++;
    const host = (parts(url) || [""])[0];
    const site = this.sites[host] || (this.sites[host] = { responses: 0, errors: 0, false: 0, kinds: {}, first: null });
    site.responses++;
    if (!r.ok && !isFalse) site.errors++;
    if (isFalse) {
      site.false++;
      bump(site.kinds, who(r.verdict, r.vendor));
      site.first = site.first || { response: site.responses, seconds: Math.round(Math.max(0, at - this.start) * 10) / 10 };
    }
    if (r.ok) this.titles.add(r.title);
    else if (this.folder && body.length) this.save(meta, body, r, host, at);
    const same = [method, url];
    if (method !== "GET") same.push(sent);
    if (method !== "GET" && sent === null) same.push(this.checked); // nothing tells two such requests apart: neither is a second try
    const key = JSON.stringify(same);
    this.last.delete(key);
    this.last.set(key, { url, finalUrl, status, ok: r.ok, verdict: r.verdict, vendor: r.vendor, title: r.title });
    if (this.entries) this.entries.push({ file: url, url, final_url: finalUrl, method, status, client, ...r });
  }

  /** Keep a page that was not real as it came, and one line in kept.jsonl that says why. No headers: they may hold
   *  cookies. */
  save({ url, final_url: finalUrl, status }, body, { verdict, vendor, reason, confidence }, host, at) {
    const key = JSON.stringify([host, verdict]);
    if ((this.kept[key] || 0) >= KEEP_EACH) return;
    bump(this.kept, key);
    const d = new Date(at * 1000);
    const two = (n) => String(n).padStart(2, "0");
    const day = `${d.getFullYear()}${two(d.getMonth() + 1)}${two(d.getDate())}-${two(d.getHours())}${two(d.getMinutes())}${two(d.getSeconds())}`;
    const name = `${day}-${String(this.checked).padStart(5, "0")}-${verdict}-${host.replace(/[^\w.-]/g, "_").slice(0, 60)}`;
    let file;
    for (let n = 1; n < 1000; n++) { // another run may be writing to the same folder
      file = `${name}${n > 1 ? `-${n}` : ""}.html`;
      try {
        fs.writeFileSync(pathlib.join(this.folder, file), body.subarray(0, KEEP_BYTES), { flag: "wx" });
        break;
      } catch (e) {
        if (e.code !== "EEXIST") throw e;
      }
    }
    fs.appendFileSync(pathlib.join(this.folder, "kept.jsonl"),
      `${JSON.stringify({ file, url, final_url: finalUrl, status, verdict, vendor, reason, confidence })}\n`);
  }

  /** The addresses whose last answer was not the page although its status said success. */
  lost() {
    return Array.from(this.last.values()).filter((p) => !p.ok && p.status < 400);
  }

  /** The rows that came from a page that was not real: they carry its address, or its title as a value. */
  rows(rows) {
    const pages = new Map();
    const titles = new Map();
    const first = (map, key, p) => { if (!map.has(key)) map.set(key, p); };
    for (const p of this.last.values()) {
      if (p.ok) continue;
      for (const address of [p.url, p.finalUrl]) first(pages, place(address), p);
      if (p.title && !this.titles.has(p.title)) first(titles, p.title, p);
    }
    for (const p of this.last.values()) { // an address that also gave a real page accuses nobody
      if (p.ok) for (const address of [p.url, p.finalUrl]) pages.delete(place(address));
    }
    pages.delete(null);
    const out = [];
    rows.forEach((row, i) => {
      const texts = Array.from(strings(row));
      let by = "address";
      let page = pages.get(texts.map(place).find((a) => pages.has(a)));
      if (!page) {
        by = "title";
        page = titles.get(texts.map(squash).find((t) => titles.has(t)));
      }
      if (page) out.push({ row: i + 1, by, url: page.url, verdict: page.verdict, vendor: page.vendor, status: page.status });
    });
    const hit = new Set(out.map((r) => r.row));
    const clean = rows.filter((_, i) => !hit.has(i + 1));
    const filled = new Map();
    for (const r of clean) for (const [k, v] of Object.entries(r)) if (!isEmpty(v)) filled.set(k, (filled.get(k) || 0) + 1);
    for (const r of out) { // what the rest of the rows have and this one lacks
      const row = rows[r.row - 1];
      r.empty = Array.from(filled).filter(([k, n]) => n >= 0.8 * clean.length && (row[k] === undefined || isEmpty(row[k]))).map(([k]) => k);
    }
    return out;
  }
}

/** The command with the hooks in its environment; everything else (input, output, folder) is the caller's. */
function start(command, box) {
  const env = { ...process.env, FALSEOK_RUN_DIR: box };
  env.PYTHONPATH = [HOOKS, env.PYTHONPATH].filter(Boolean).join(pathlib.delimiter);
  const node = pathlib.join(HOOKS, "node.cjs").replace(/[\\"]/g, "\\$&");
  env.NODE_OPTIONS = `${env.NODE_OPTIONS || ""} --require "${node}"`.trim();
  return spawn(command[0], command.slice(1), { env, stdio: "inherit" });
}

/** Run the command to its end, judging as it goes; resolves to its exit code (128 + the signal when one ended it). */
function follow(command, watch) {
  return new Promise((resolve, reject) => {
    const box = fs.mkdtempSync(pathlib.join(os.tmpdir(), "falseok-"));
    const child = start(command, box);
    // Ctrl+C reaches the command by itself; a polite kill is passed on. Either way the report is still written.
    const stay = () => {};
    const pass = () => child.kill("SIGTERM");
    process.on("SIGINT", stay);
    process.on("SIGTERM", pass);
    const end = (done, value) => {
      clearInterval(timer);
      process.off("SIGINT", stay);
      process.off("SIGTERM", pass);
      try {
        watch.read(box);
        done(value);
      } catch (e) {
        reject(e);
      } finally {
        fs.rmSync(box, { recursive: true, force: true });
      }
    };
    const timer = setInterval(() => {
      try {
        watch.read(box);
      } catch (e) {
        end(reject, e);
      }
    }, 200);
    child.on("error", (e) => end(reject, e));
    child.on("exit", (code, signal) => end(resolve, signal ? 128 + os.constants.signals[signal] : code));
    try {
      os.setPriority(10); // on a busy machine the scraper goes first
    } catch { /* not allowed here */ }
  });
}

/** The rows of the file (or folder of JSON files) the command wrote; an Error when it is older than the run. */
function writtenRows(path, since) {
  if (!fs.existsSync(path)) throw new Error(`${path}: the command did not write it`);
  const folder = fs.statSync(path).isDirectory(); // one JSON file per row, as crawlers that keep a dataset folder write them
  const files = folder
    ? fs.readdirSync(path).filter((n) => /^[^\W_].*\.json$/.test(n)).sort().map((n) => pathlib.join(path, n)) : [path];
  if (!files.some((f) => fs.statSync(f).mtimeMs / 1000 >= since - 2)) { // 2 s: some disks round the time
    throw new Error(`${path}: not written by this run`);
  }
  if (!folder) return loadRows(path);
  return files.flatMap((f) => JSON.parse(fs.readFileSync(f, "utf8"))).filter((r) => r && typeof r === "object");
}

const num = (n) => String(n).replace(/\B(?=(\d{3})+$)/g, ",");
const count = (n, one, many = `${one}s`) => `${num(n)} ${n === 1 ? one : many}`;
const more = (n) => (n > SHOWN ? [`    ... and ${num(n - SHOWN)} more (-o FILE has them all)`] : []);

/** The report `falseok run` prints when the command has ended. */
function lines(watch, rows = null, total = 0, data = null) {
  const unread = watch.unread ? [`  ${count(watch.unread, "more response")} could not be checked (not read to the end by the scraper)`] : [];
  if (!watch.checked) {
    return ["falseok run: no response seen. It follows the HTTP clients of Python and Node and Playwright, not other "
      + "languages or a container", ...unread];
  }
  const lost = watch.lost();
  const sites = Object.entries(watch.sites);
  const wrong = sites.reduce((n, [, s]) => n + s.false, 0);
  const out = [`falseok run: ${count(watch.checked, "response")} from ${count(sites.length, "site")}, `
    + (wrong ? `${num(wrong)} not the page although the status said OK` : "none a false OK")];
  sites.sort(([a, x], [b, y]) => y.false - x.false || y.errors - x.errors || y.responses - x.responses || (a < b ? -1 : 1));
  for (const [host, s] of sites.slice(0, SHOWN)) {
    const said = [];
    if (s.false) {
      const kinds = Object.entries(s.kinds).sort((x, y) => y[1] - x[1]).slice(0, 4).map(([k, n]) => `${num(n)} ${k}`).join(", ");
      said.push(`${num(s.false)} false OK (${kinds}), the first at response ${num(s.first.response)}, ${s.first.seconds.toFixed(1)} s into the run`);
    }
    if (s.errors) said.push(`${num(s.errors)} with an error status`);
    out.push(`  ${host}: ${count(s.responses, "response")}, ${said.join("; ") || "all real"}`);
  }
  out.push(...more(sites.length), ...unread);
  const kept = Object.values(watch.kept).reduce((a, b) => a + b, 0);
  if (kept) out.push(`  ${count(kept, "page")} kept in ${watch.folder} (kept.jsonl says why)`);
  if (lost.length) {
    out.push(`  ${count(lost.length, "address", "addresses")} never gave the page:`);
    out.push(...lost.slice(0, SHOWN).map((p) => `    ${p.url}  ${who(p.verdict, p.vendor)}`), ...more(lost.length));
  }
  if (rows) {
    out.push(`${data}: ${num(rows.length)} of ${count(total, "row")} came from a page that was not real`);
    for (const r of rows.slice(0, SHOWN)) {
      const empty = r.empty.length ? `; empty here: ${r.empty.slice(0, 6).join(", ")}` : "";
      out.push(`    row ${r.row}: ${r.url}  ${who(r.verdict, r.vendor)}${r.by === "address" ? "" : " (its title is in the row)"}${empty}`);
    }
    out.push(...more(rows.length));
  }
  return out;
}

module.exports = { Watch, follow, writtenRows, lines };
