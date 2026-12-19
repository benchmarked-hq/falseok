"use strict";
// Run brake: count ok and not-ok pages per site while a run goes, and say when too many of the recent ones fail.
// It only measures; what to do when a site trips it is the caller's call. Same counts as the Python package.
const { parts, pyStr, asBytes } = require("./page");
const { own } = require("./memory");

const MAX_HOSTS = 10000; // sites followed at once; past that the one not seen for the longest time is dropped
const MAX_WINDOW = 1000000; // largest window and minPages accepted

/** value when it is a whole number from `least` to MAX_WINDOW, else a RangeError. */
function whole(value, name, least) {
  if (typeof value !== "number" || !Number.isInteger(value) || value < least || value > MAX_WINDOW) {
    throw new RangeError(`${name} must be a whole number from ${least} to 1,000,000`);
  }
  return value;
}

/** A fail rate limit: a number (not NaN), else a TypeError. */
function rateLimit(value) {
  if (typeof value !== "number" || Number.isNaN(value)) throw new TypeError("max_fail_rate must be a number");
  return value;
}

/** Whether a result (checkPage's, or one item of `falseok page --json`) is ok. */
function isOk(result) {
  if (result && typeof result === "object" && "ok" in result && typeof result.ok !== "function") return Boolean(result.ok);
  return Boolean(result) && result.verdict === "ok";
}

/** The site of a page: from url, else from the result's own finalUrl / final_url / url; null otherwise. */
function hostOf(result, url) {
  const r = result && typeof result === "object" ? result : {};
  for (const address of [url, r.finalUrl, r.final_url, r.url]) {
    if (address) {
      const b = asBytes(address);
      const p = parts(b ? b.toString("utf8") : pyStr(address));
      if (p && p[0]) return p[0];
    }
  }
  return null;
}

/** Python sorted() order for strings: by code point. */
function byCodePoint(a, b) {
  const x = Array.from(a);
  const y = Array.from(b);
  for (let i = 0; i < Math.min(x.length, y.length); i++) {
    if (x[i] !== y[i]) return x[i].codePointAt(0) - y[i].codePointAt(0);
  }
  return x.length - y.length;
}

/** Ok / not-ok counts for a run: totals, and per site over the last `window` pages. add() is O(1), memory bounded. */
class RunStats {
  /** window: recent pages kept per site; minPages: pages a site needs in its window before tripped() judges it. */
  constructor(window = 50, minPages = 20) {
    this.window = whole(window, "window", 1);
    this.minPages = whole(minPages, "min_pages", 1);
    this.pages = 0;
    this.notOk = this.recovered = this.highConfidence = 0;
    this.verdicts = new Map();
    this.kinds = new Map();
    this._pending = new Map();
    // host -> { ring: Uint8Array (grows up to window), start, size, bad } (insertion order = least recently seen first)
    this._hosts = new Map();
  }

  /** Count one checked page; its site comes from url, or from the result when it carries an address. */
  add(result, url = null, { kind = null, requestId = null } = {}) {
    if (requestId !== null) {
      const prev = this._pending.get(requestId);
      this._pending.set(requestId, { result, url: url || prev?.url, kind: kind || prev?.kind,
        failed: !isOk(result) || !!prev?.failed });
      return;
    }
    const bad = isOk(result) ? 0 : 1;
    const verdict = result?.verdict || (bad ? "error" : "ok");
    this.verdicts.set(verdict, (this.verdicts.get(verdict) || 0) + 1);
    const label = kind || result?.kind || "default";
    this.kinds.set(label, (this.kinds.get(label) || 0) + 1);
    if (result?.confidence === "high") this.highConfidence++;
    this.pages += 1;
    this.notOk += bad;
    const host = hostOf(result, url);
    if (host === null) return;
    let e = this._hosts.get(host);
    if (e === undefined) {
      e = { ring: new Uint8Array(Math.min(this.window, 16)), start: 0, size: 0, bad: 0 };
      this._hosts.set(host, e);
      if (this._hosts.size > MAX_HOSTS) this._hosts.delete(this._hosts.keys().next().value);
    } else {
      this._hosts.delete(host); // move to the end
      this._hosts.set(host, e);
    }
    if (e.size === this.window) {
      e.bad -= e.ring[e.start];
      e.ring[e.start] = bad;
      e.start = (e.start + 1) % this.window;
    } else {
      if (e.size === e.ring.length) { // not full yet, so start is 0: grow by doubling, never past window
        const ring = new Uint8Array(Math.min(this.window, e.ring.length * 2));
        ring.set(e.ring);
        e.ring = ring;
      }
      e.ring[(e.start + e.size) % this.window] = bad;
      e.size += 1;
    }
    e.bad += bad;
  }

  finalize(requestId, result = null) {
    const pending = this._pending.get(requestId);
    if (!pending) throw new Error(`unknown request ID: ${requestId}`);
    this._pending.delete(requestId);
    const final = result ?? pending.result;
    this.add(final, pending.url, { kind: pending.kind });
    if (pending.failed && isOk(final)) this.recovered++;
    return final;
  }

  summary() {
    return { ...this.toDict(), recovered: this.recovered, pending: this._pending.size,
      verdicts: Object.fromEntries(this.verdicts), kinds: Object.fromEntries(this.kinds) };
  }

  eligible() {
    for (const e of this._hosts.values()) if (e.size >= this.minPages) return true;
    return false;
  }

  /** Share of not-ok pages: of the whole run (no host), or of the site's recent window; 0 with no pages. */
  rate(host = null) {
    if (host === null || host === undefined) return this.pages ? this.notOk / this.pages : 0;
    const e = this._hosts.get(host);
    return e && e.size ? e.bad / e.size : 0;
  }

  /** The sites followed, the least recently seen first. */
  hosts() {
    return Array.from(this._hosts.keys());
  }

  /** [host, rate, pages in the window] for each site with at least minPages recent pages over maxFailRate; worst first. */
  tripped(maxFailRate) {
    rateLimit(maxFailRate);
    const out = [];
    for (const [h, e] of this._hosts) {
      if (e.size >= this.minPages && e.bad / e.size > maxFailRate) out.push([h, e.bad / e.size, e.size]);
    }
    return out.sort((a, b) => (b[1] - a[1]) || byCodePoint(a[0], b[0]));
  }

  /** The counts as plain data, the same as Python's to_dict(). */
  toDict() {
    const hosts = {};
    for (const [h, e] of this._hosts) own(hosts, h, { pages: e.size, not_ok: e.bad });
    return { window: this.window, min_pages: this.minPages, pages: this.pages, not_ok: this.notOk, hosts };
  }
}

module.exports = { RunStats, MAX_HOSTS };
