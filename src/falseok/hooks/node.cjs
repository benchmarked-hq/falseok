"use strict";
// Loaded by `falseok run` in every Node process of the command it starts (through NODE_OPTIONS).
// Each HTTP response the scraper reads is copied to one file in FALSEOK_RUN_DIR; the falseok process judges it there.
// The scraper's own response is not touched, nothing is judged here, and an error in here never reaches the scraper.
// Followed: everything on node:http, node:https and node:http2 (axios, got, got-scraping, node-fetch, superagent), fetch
// and undici (its diagnostics channel), impit and playwright.
const fs = require("fs");
const path = require("path");
const zlib = require("zlib");
const http = require("http");
const http2 = require("http2");
const Module = require("module");
const { threadId } = require("worker_threads");

const BOX = process.env.FALSEOK_RUN_DIR;
const LIMIT = 20_000_000; // shortcut: a larger body is only counted as not read, never judged
const FILES = new RegExp("^\\s*(?:(?:image|video|audio|font)/(?!svg)|text/(?:css|javascript)"
  + "|application/(?:(?:x-)?javascript|octet-stream|pdf|zip|gzip|x-gzip|wasm|font))", "i");
let names = 0;
let opened = 0;
let read = 0;

function write(meta, body = Buffer.alloc(0)) {
  const n = String(names++).padStart(9, "0");
  const name = path.join(BOX, `${String(Date.now()).padStart(13, "0")}-${process.pid}-${threadId}-${n}`);
  fs.writeFileSync(`${name}.tmp`, Buffer.concat([Buffer.from(`${JSON.stringify(meta)}\n`), body]));
  fs.renameSync(`${name}.tmp`, `${name}.rsp`);
}

/** Header pairs of text from a flat raw list (buffers or strings), an object or a list of pairs. */
function pairs(headers) {
  const out = [];
  const add = (k, v) => { for (const x of Array.isArray(v) ? v : [v]) out.push([String(k), Buffer.isBuffer(x) ? x.toString("latin1") : String(x)]); };
  if (Array.isArray(headers) && !Array.isArray(headers[0])) {
    for (let i = 0; i + 1 < headers.length; i += 2) add(headers[i], headers[i + 1]);
  } else {
    for (const [k, v] of Array.isArray(headers) ? headers : Object.entries(headers || {})) add(k, v);
  }
  return out.filter(([k]) => !k.startsWith(":"));
}

const header = (list, name) => (list.find(([k]) => k.toLowerCase() === name) || [])[1];

/** The body as the scraper's client will show it: the compression of the transfer undone. */
function plain(body, coding) {
  const all = { finishFlush: zlib.constants.Z_SYNC_FLUSH, maxOutputLength: 5 * LIMIT };
  for (const c of String(coding || "").toLowerCase().split(",").map((x) => x.trim()).reverse()) {
    if (!body.length) return body;
    if (c === "gzip" || c === "x-gzip") body = zlib.gunzipSync(body, all);
    else if (c === "deflate") body = (body[0] & 15) === 8 ? zlib.inflateSync(body, all) : zlib.inflateRawSync(body, all);
    else if (c === "br") body = zlib.brotliDecompressSync(body, { maxOutputLength: 5 * LIMIT });
    else if (c === "zstd") body = zlib.zstdDecompressSync(body, { maxOutputLength: 5 * LIMIT }); // Node 22.15 and later
  }
  return body;
}

const asked = new Map(); // where a redirect leads -> the address first asked for

/** Follow one response: {keep(chunk), end()}, or null when it is not one to judge. */
function follow(client, method, url, status, rawHeaders, sent = null, from = null) {
  const headers = pairs(rawHeaders);
  const verb = String(method || "GET").toUpperCase();
  const first = from || asked.get(url) || url;
  asked.delete(url);
  if (status >= 300 && status < 400) {
    const to = header(headers, "location");
    if (to && asked.size < 10_000) asked.set(new URL(to, url).href, first);
    return null;
  }
  if (verb === "HEAD" || verb === "CONNECT" || status < 200 || status === 204 || status === 205) return null;
  if (FILES.test(header(headers, "content-type") || "")) return null;
  opened++;
  const kept = [];
  let size = 0;
  let over = false;
  return {
    keep(chunk) {
      if (!chunk || over) return;
      const b = typeof chunk === "string" ? Buffer.from(chunk) : Buffer.from(chunk.buffer, chunk.byteOffset, chunk.length);
      size += b.length;
      if (size <= LIMIT) kept.push(Buffer.from(b)); // a copy: some clients reuse the memory
    },
    end() {
      if (over || size > LIMIT) return;
      over = true;
      const body = plain(Buffer.concat(kept), header(headers, "content-encoding"));
      read++;
      write({ client, method: verb, url: first, final_url: url, status, headers, sent }, body);
    },
  };
}

/** Copy what a readable stream is given: node hands it every chunk through push(), and null at the end. */
function tap(stream, to) {
  if (!to) return;
  const push = stream.push;
  stream.push = function (chunk, ...rest) {
    try {
      if (chunk === null) to.end();
      else to.keep(chunk);
    } catch { /* not checked */ }
    return push.call(this, chunk, ...rest);
  };
}

function followHttp() {
  const emit = http.ClientRequest.prototype.emit;
  http.ClientRequest.prototype.emit = function (name, res, ...rest) {
    if (name === "response") {
      try {
        const url = new URL(this.path, `${this.protocol}//${this.getHeader("host") || this.host}`).href;
        // got-scraping hands over a stream already decompressed, with the header gone from .headers only
        const coded = res.headers && "content-encoding" in res.headers;
        const headers = pairs(res.rawHeaders).filter(([k]) => coded || k.toLowerCase() !== "content-encoding");
        tap(res, follow("http", this.method, url, res.statusCode, headers));
      } catch { /* not checked */ }
    }
    return emit.call(this, name, res, ...rest);
  };
}

function followHttp2() {
  const connect = http2.connect;
  http2.connect = function (authority, ...rest) {
    const session = connect.call(this, authority, ...rest);
    const request = session.request;
    session.request = function (headers, ...more) {
      const stream = request.call(this, headers, ...more);
      stream.prependOnceListener("response", (got) => {
        try {
          const h = headers || {};
          const url = new URL(h[":path"] || "/", `${h[":scheme"] || "https"}://${h[":authority"] || h.host || new URL(authority).host}`).href;
          tap(stream, follow("http2", h[":method"], url, got[":status"], got));
        } catch { /* not checked */ }
      });
      return stream;
    };
    return session;
  };
  Module.syncBuiltinESMExports();
}

/** fetch and every undici: each request it makes, through any agent or proxy, is announced on this channel. */
function followUndici() {
  require("diagnostics_channel").channel("undici:request:create").subscribe(({ request }) => {
    try {
      let to = null;
      const wrap = (names, before) => {
        const name = names.find((n) => typeof request[n] === "function");
        const own = request[name];
        request[name] = function (...a) {
          try {
            before(...a);
          } catch { /* not checked */ }
          return own.apply(this, a);
        };
      };
      const sent = typeof request.body === "string" ? request.body : null;
      wrap(["onHeaders", "onResponseStart"], (status, headers) => {
        if (status >= 200) to = follow("fetch", request.method, new URL(request.path, request.origin).href, status, headers, sent);
      });
      wrap(["onData", "onResponseData"], (chunk) => to && to.keep(chunk));
      wrap(["onComplete", "onResponseEnd"], () => to && to.end());
    } catch { /* not checked */ }
  });
}

/** impit does its own networking: its fetch() is followed. */
function followImpit(got) {
  // two classes carry the name: the native one, and the one scrapers get, built on it
  const own = typeof got.Impit === "function" ? got.Impit : null;
  const proto = own && Object.getPrototypeOf(own).name === "Impit" ? own.prototype : null;
  if (!proto || !once(proto)) return;
  const fetching = proto.fetch;
  proto.fetch = async function (resource, init) {
    const res = await fetching.call(this, resource, init);
    try {
      const method = (init && init.method) || (resource && resource.method) || "GET";
      const first = String((resource && resource.url) || resource);
      const headers = [...res.headers].filter(([k]) => k !== "content-encoding"); // its body comes decompressed
      const to = follow("impit", method, res.url || first, res.status, headers);
      for (const name of to ? ["text", "json", "bytes", "arrayBuffer"] : []) {
        if (typeof res[name] !== "function") continue;
        const reading = res[name];
        const value = async function (...b) {
          const body = await reading.apply(this, b);
          try {
            to.keep(typeof body === "string" ? body : name === "json" ? JSON.stringify(body) : new Uint8Array(body));
            to.end();
          } catch { /* not checked */ }
          return body;
        };
        Object.defineProperty(res, name, { value, configurable: true, writable: true });
      }
    } catch { /* not checked */ }
    return res;
  };
}

/** The last main document of each page visited, read when the scraper leaves it: a challenge the browser passed has been
 * replaced by then. It comes from the network log, so nothing runs in the page and nothing can hang on it. */
function followPlaywright(got) {
  const type = got.chromium && typeof got.chromium.launch === "function" ? Object.getPrototypeOf(got.chromium) : null;
  if (!type || !once(type)) return;
  const pages = new WeakMap(); // page -> {url, last}
  const leave = async (page) => {
    const at = pages.get(page);
    const last = at && at.last;
    if (!last) return;
    at.last = null;
    try {
      last.to.keep(await last.res.body());
      last.to.end();
    } catch { /* not checked */ }
  };
  const visit = (page, url) => {
    if (!pages.has(page)) {
      pages.set(page, { last: null });
      page.on("response", (res) => {
        try {
          const at = pages.get(page);
          if (!res.request().isNavigationRequest() || res.frame() !== page.mainFrame()) return;
          const headers = Object.entries(res.headers()).filter(([k]) => k !== "content-encoding"); // decompressed
          const to = follow("playwright", "GET", res.url(), res.status(), headers, null, at.url);
          if (!to) return;
          if (at.last) opened--; // the page before it was replaced before anyone read it
          at.last = { res, to };
        } catch { /* not checked */ }
      });
    }
    pages.get(page).url = String(url);
  };
  const wrap = (proto, name, before) => {
    if (typeof proto[name] !== "function") return;
    const own = proto[name];
    proto[name] = async function (...a) {
      await before(this, ...a);
      return own.apply(this, a);
    };
  };
  const all = (context) => Promise.all(context.pages().map(leave));
  const learn = (context) => { // the classes are not exported: they are met on the first page
    const met = (page) => {
      const proto = Object.getPrototypeOf(page);
      if (!once(proto)) return;
      wrap(proto, "goto", async (p, url) => { await leave(p); visit(p, url); });
      wrap(proto, "close", leave);
    };
    if (once(Object.getPrototypeOf(context))) wrap(Object.getPrototypeOf(context), "close", all);
    context.pages().forEach(met);
    context.on("page", met);
  };
  const browser = (b) => {
    const proto = Object.getPrototypeOf(b);
    if (once(proto)) {
      for (const name of ["newContext", "newPage"]) {
        const own = proto[name];
        proto[name] = async function (...a) {
          const made = await own.apply(this, a);
          try {
            this.contexts().forEach(learn);
          } catch { /* not checked */ }
          return made;
        };
      }
      wrap(proto, "close", (x) => Promise.all(x.contexts().map(all)));
    }
    b.contexts().forEach(learn);
  };
  for (const [name, met] of [["launch", browser], ["connect", browser], ["connectOverCDP", browser], ["launchPersistentContext", learn]]) {
    const own = type[name];
    if (typeof own !== "function") continue;
    type[name] = async function (...a) {
      const made = await own.apply(this, a);
      try {
        met(made);
      } catch { /* not checked */ }
      return made;
    };
  }
}

const seen = new WeakSet();
const once = (o) => !seen.has(o) && Boolean(seen.add(o));

/** Clients that do not use node's own networking are followed when their module loads. */
function followModules() {
  const load = Module._load;
  Module._load = function (...a) {
    const got = load.apply(this, a);
    if (got && typeof got === "object") {
      try {
        if ("Impit" in got) followImpit(got);
        if ("chromium" in got) followPlaywright(got);
      } catch { /* not followed */ }
    }
    return got;
  };
}

if (BOX && fs.existsSync(BOX)) {
  for (const f of [followHttp, followHttp2, followUndici, followModules]) {
    try {
      f();
    } catch (e) {
      process.stderr.write(`falseok run: ${f.name} does not work here (${e.message})\n`);
    }
  }
  process.on("exit", () => {
    try {
      if (opened > read) write({ unread: opened - read });
    } catch { /* the count is lost */ }
  });
}
