"use strict";
// Site memory: catch a dead deep address that answers 200 with another page of the same site (most often the home
// page). Same thresholds, hashes and saved file as the Python package, so a memory moves between the two.
const fs = require("fs");
const crypto = require("crypto");
const { urlsplit, urljoin } = require("./url");
const { checkPage, Page, parts, pyStr, search, signal, asBytes, statusOf, HOME_PATH } = require("./page");
const { decode, crc32 } = require("./decode");
const { rx, WORD } = require("./pyre");
const { cpSlice, split, strip } = require("./text");
const { loads, dumps, floatRepr } = require("./pyjson");
const C = require("./classes.json");

const NEAR = 2; // simhash bits that may differ between two fetches of one page
const LENGTH = 0.05; // the two visible texts may differ by at most this share of the longer one
const MIN_TEXT = 500; // below this much text (or MIN_SHINGLES 3-grams) the memory says nothing
const MIN_SHINGLES = 60;
const OTHERS = 2; // a page identical to this many pages seen under other paths is a catch-all page too
const SURE_BITS = 1; // a copy of the home page this close, title included, is called with high confidence
const PER_HOST = 200; // records kept per host, oldest dropped first
const TEXT_CAP = 8000; // characters of visible text fingerprinted
const PROBES = 3; // probe answers kept per host (fingerprints, targets and addresses each), oldest dropped first
const PENDING = 8; // probeUrl addresses per host whose anchor is remembered until registered, oldest dropped first
// Different requests in a row an API endpoint answered with no items, after it had answered with items, before checkApi
// calls the next empty answer suspect (api-empty-run). Measured as written in memory.py.
const EMPTY_RUN = 4;
const ENDPOINTS = 1000; // API endpoints remembered (host + path), the least recently used dropped first

const WORDS = new RegExp(`[${WORD}]+`, "gu");
const LANG = rx(String.raw`^/[a-z]{2}(?:[-_][a-z]{2,4})?(?=/|$)`, "", "");
const PAGING = rx(String.raw`/(?:page|p|seite|pagina|strona|pag)/?\d+$|/\d{1,3}$`, "", "");
const INDEX = rx(String.raw`/index\.[a-z0-9]+$`, "", "");
const CASED = /[\p{Cased}]/u;
const IGNORABLE = /[\p{Case_Ignorable}]/u;

/** Python str.lower(): its own Unicode table, and the final-sigma rule. */
function pyLower(s) {
  const cps = Array.from(s);
  let out = "";
  for (let i = 0; i < cps.length; i++) {
    const c = cps[i];
    if (c !== "Σ") {
      out += C.lower[c] !== undefined ? C.lower[c] : c;
      continue;
    }
    let j = i - 1;
    while (j >= 0 && IGNORABLE.test(cps[j])) j--;
    let final = j >= 0 && CASED.test(cps[j]);
    if (final) {
      j = i + 1;
      while (j < cps.length && IGNORABLE.test(cps[j])) j++;
      final = j === cps.length || !CASED.test(cps[j]);
    }
    out += final ? "ς" : "σ";
  }
  return out;
}

/** Python re.sub(pattern, "", s, count=1) for a non-global pattern. */
function cut(re, s) {
  const m = search(re, s);
  return m ? s.slice(0, m.index) + s.slice(m.index + m[0].length) : s;
}

/** A path folded so that variants of one page meet: no language prefix, index file, page number or end slash. */
function pathKey(path) {
  path = pyLower(path).replace(/\/{2,}/g, "/");
  path = cut(INDEX, cut(LANG, path)).replace(/\/+$/, "");
  for (;;) {
    const shorter = cut(PAGING, path).replace(/\/+$/, "");
    if (shorter === path) return path;
    path = shorter;
  }
}

// BLAKE2b with an 8-byte digest, on 32-bit halves (lo, hi) of each 64-bit word.
const IV = new Uint32Array([0xf3bcc908, 0x6a09e667, 0x84caa73b, 0xbb67ae85, 0xfe94f82b, 0x3c6ef372, 0x5f1d36f1,
  0xa54ff53a, 0xade682d1, 0x510e527f, 0x2b3e6c1f, 0x9b05688c, 0xfb41bd6b, 0x1f83d9ab, 0x137e2179, 0x5be0cd19]);
const SIGMA = [
  [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15], [14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3],
  [11, 8, 12, 0, 5, 2, 15, 13, 10, 14, 3, 6, 7, 1, 9, 4], [7, 9, 3, 1, 13, 12, 11, 14, 2, 6, 5, 10, 4, 0, 15, 8],
  [9, 0, 5, 7, 2, 4, 10, 15, 14, 1, 11, 12, 6, 8, 3, 13], [2, 12, 6, 10, 0, 11, 8, 3, 4, 13, 7, 5, 15, 14, 1, 9],
  [12, 5, 1, 15, 14, 13, 4, 10, 0, 7, 6, 3, 9, 2, 8, 11], [13, 11, 7, 14, 12, 1, 3, 9, 5, 0, 15, 4, 8, 6, 2, 10],
  [6, 15, 14, 9, 11, 3, 0, 8, 12, 2, 13, 7, 1, 4, 10, 5], [10, 2, 8, 4, 7, 6, 1, 5, 15, 11, 9, 14, 3, 12, 13, 0],
];
const V = new Uint32Array(32);
const M = new Uint32Array(32);

/** v[a] += v[b] + (x1:x0), 64-bit. */
function add(a, b, x0, x1) {
  let lo = V[a] + V[b];
  let hi = V[a + 1] + V[b + 1] + (lo >= 0x100000000 ? 1 : 0);
  lo = lo >>> 0;
  const lo2 = lo + x0;
  hi = hi + x1 + (lo2 >= 0x100000000 ? 1 : 0);
  V[a] = lo2;
  V[a + 1] = hi;
}

/** BLAKE2b's mixing function G on words a, b, c, d (indexes of lo halves) with message words x, y. */
function mix(a, b, c, d, x, y) {
  add(a, b, M[x], M[x + 1]);
  let p = V[d] ^ V[a];
  let q = V[d + 1] ^ V[a + 1];
  V[d] = q;
  V[d + 1] = p;
  add(c, d, 0, 0);
  p = V[b] ^ V[c];
  q = V[b + 1] ^ V[c + 1];
  V[b] = (p >>> 24) ^ (q << 8);
  V[b + 1] = (q >>> 24) ^ (p << 8);
  add(a, b, M[y], M[y + 1]);
  p = V[d] ^ V[a];
  q = V[d + 1] ^ V[a + 1];
  V[d] = (p >>> 16) ^ (q << 16);
  V[d + 1] = (q >>> 16) ^ (p << 16);
  add(c, d, 0, 0);
  p = V[b] ^ V[c];
  q = V[b + 1] ^ V[c + 1];
  V[b] = (q >>> 31) ^ (p << 1);
  V[b + 1] = (p >>> 31) ^ (q << 1);
}

/** Python blake2b(data, digest_size=8) read as a big-endian 64-bit number: [high 32 bits, low 32 bits]. */
function blake8(data) {
  const h = new Uint32Array(IV);
  h[0] ^= 0x01010008;
  const n = data.length;
  let at = 0;
  do {
    const last = n - at <= 128;
    const block = new Uint8Array(128);
    block.set(data.subarray(at, at + 128));
    at = Math.min(n, at + 128);
    for (let i = 0; i < 32; i++) {
      M[i] = block[i * 4] | (block[i * 4 + 1] << 8) | (block[i * 4 + 2] << 16) | (block[i * 4 + 3] << 24);
    }
    for (let i = 0; i < 16; i++) {
      V[i] = h[i];
      V[i + 16] = IV[i];
    }
    V[24] ^= at;
    if (last) {
      V[28] = ~V[28];
      V[29] = ~V[29];
    }
    for (let r = 0; r < 12; r++) {
      const s = SIGMA[r % 10];
      mix(0, 8, 16, 24, s[0] * 2, s[1] * 2);
      mix(2, 10, 18, 26, s[2] * 2, s[3] * 2);
      mix(4, 12, 20, 28, s[4] * 2, s[5] * 2);
      mix(6, 14, 22, 30, s[6] * 2, s[7] * 2);
      mix(0, 10, 20, 30, s[8] * 2, s[9] * 2);
      mix(2, 12, 22, 24, s[10] * 2, s[11] * 2);
      mix(4, 14, 16, 26, s[12] * 2, s[13] * 2);
      mix(6, 8, 18, 28, s[14] * 2, s[15] * 2);
    }
    for (let i = 0; i < 16; i++) h[i] ^= V[i] ^ V[i + 16];
  } while (at < n);
  const swap = (w) => (((w & 0xff) << 24) | ((w & 0xff00) << 8) | ((w >>> 8) & 0xff00) | (w >>> 24)) >>> 0;
  return [swap(h[0]), swap(h[1])];
}

/** [64-bit simhash (BigInt) of the text's distinct lower-case word 3-grams, how many distinct 3-grams there were]. */
function simhash(text) {
  const words = pyLower(cpSlice(text, TEXT_CAP)).match(WORDS) || [];
  const set = new Set();
  for (let i = 0; i + 2 < words.length; i++) set.add(`${words[i]} ${words[i + 1]} ${words[i + 2]}`);
  if (!set.size) return [0n, 0];
  const grams = Array.from(set, (g) => Buffer.from(g, "utf8"));
  let picked = grams.filter((g) => !(crc32(g) & 7));
  if (picked.length < 32) picked = grams;
  const counts = new Array(64).fill(0);
  for (const g of picked) {
    const [hi, lo] = blake8(g);
    for (let b = 0; b < 32; b++) {
      if ((hi >>> (31 - b)) & 1) counts[b]++;
      if ((lo >>> (31 - b)) & 1) counts[b + 32]++;
    }
  }
  const half = picked.length / 2;
  let value = 0n;
  for (const c of counts) value = (value << 1n) | (c > half ? 1n : 0n);
  return [value, set.size];
}

/** Set bits of a BigInt, Python bin(x).count("1") (any size; a negative number counts its absolute value). */
function popcount(x) {
  if (x < 0n) x = -x;
  let n = 0;
  for (; x; x >>= 32n) {
    for (let w = Number(x & 0xffffffffn); w; w = (w & (w - 1)) >>> 0) n++;
  }
  return n;
}

/** A short, stable hash of the page title. */
function titleHash(title) {
  return crc32(Buffer.from(split(pyLower(title)).join(" "), "utf8"));
}

/** Simhash bits apart when two records look like the same page (same title, near hash, similar length), else -1. */
function same(a, b) {
  const an = Number(a.n); // a loaded record may carry a BigInt past 2**53
  const bn = Number(b.n);
  const longer = Math.max(an, bn);
  if (a.t !== b.t || longer === 0 || Math.abs(an - bn) > LENGTH * longer) return -1;
  const apart = popcount(a.h ^ b.h);
  return apart <= NEAR ? apart : -1;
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

// Python's int(), bool() and str() on loaded JSON values (null, booleans, BigInt int, Number float, strings, arrays,
// Map or plain-object dicts), so fromDict accepts and refuses exactly what Python's from_dict does.

/** An Error named like the Python exception it stands for. */
function pyError(type, message) {
  const e = new Error(message);
  e.name = type;
  return e;
}

/** A Map or a plain object: what Python sees as a dict. */
function isDict(v) {
  if (v instanceof Map) return true;
  if (!v || typeof v !== "object" || Array.isArray(v)) return false;
  const proto = Object.getPrototypeOf(v);
  return proto === Object.prototype || proto === null;
}

/** dict.get(key) for a Map or a plain object, undefined when absent. */
function dictGet(d, key) {
  if (d instanceof Map) return d.get(key);
  return Object.prototype.hasOwnProperty.call(d, key) ? d[key] : undefined;
}

/** Python type(v).__name__ of a loaded JSON value. */
function typeName(v) {
  if (v === null || v === undefined) return "NoneType";
  if (typeof v === "boolean") return "bool";
  if (typeof v === "bigint") return "int";
  if (typeof v === "number") return "float";
  if (typeof v === "string") return "str";
  return Array.isArray(v) ? "list" : "dict";
}

/** Python repr() of a str: its quote choice and escapes (non-printable characters as \x, \u or \U). */
function reprStr(s) {
  const q = s.includes("'") && !s.includes('"') ? '"' : "'";
  const ESCAPES = { "\\": "\\\\", "\t": "\\t", "\n": "\\n", "\r": "\\r" };
  let out = q;
  for (const c of s) {
    const cp = c.codePointAt(0);
    if (c === q) out += "\\" + c;
    else if (ESCAPES[c]) out += ESCAPES[c];
    else if (cp < 0x20 || cp === 0x7f) out += "\\x" + cp.toString(16).padStart(2, "0");
    else if (cp < 0x7f || !/^[\p{C}\p{Z}]$/u.test(c)) out += c;
    else if (cp <= 0xff) out += "\\x" + cp.toString(16).padStart(2, "0");
    else if (cp <= 0xffff) out += "\\u" + cp.toString(16).padStart(4, "0");
    else out += "\\U" + cp.toString(16).padStart(8, "0");
  }
  return out + q;
}

/** Python repr() of a loaded JSON value. */
function pyRepr(v) {
  if (typeof v === "string") return reprStr(v);
  if (typeof v === "number") {
    if (Number.isNaN(v)) return "nan";
    if (!Number.isFinite(v)) return v > 0 ? "inf" : "-inf";
    return floatRepr(v);
  }
  if (typeof v === "bigint") return v.toString();
  if (v === null || v === undefined || typeof v === "boolean") return pyStr(v);
  if (Array.isArray(v)) return "[" + v.map(pyRepr).join(", ") + "]";
  const pairs = v instanceof Map ? Array.from(v.entries()) : Object.entries(v);
  return "{" + pairs.map(([k, x]) => `${pyRepr(k)}: ${pyRepr(x)}`).join(", ") + "}";
}

/** Python str() of a loaded JSON value. */
function pyText(v) {
  return typeof v === "string" ? v : pyRepr(v);
}

/** Python bool() of a loaded JSON value (empty list, dict and string are false; NaN is true). */
function pyBool(v) {
  if (v === null || v === undefined) return false;
  if (typeof v === "boolean") return v;
  if (typeof v === "bigint") return v !== 0n;
  if (typeof v === "number") return v !== 0;
  if (typeof v === "string" || Array.isArray(v)) return v.length > 0;
  return v instanceof Map ? v.size > 0 : Object.keys(v).length > 0;
}

/** Python int() of a loaded JSON value as a BigInt: floats truncated, strings of any-script digits with _ and a sign. */
function pyInt(v) {
  if (typeof v === "bigint") return v;
  if (typeof v === "boolean") return v ? 1n : 0n;
  if (typeof v === "number") {
    if (Number.isNaN(v)) throw pyError("ValueError", "cannot convert float NaN to integer");
    if (!Number.isFinite(v)) throw pyError("OverflowError", "cannot convert float infinity to integer");
    return BigInt(Math.trunc(v));
  }
  if (typeof v !== "string") {
    throw pyError("TypeError", `int() argument must be a string, a bytes-like object or a real number, not '${typeName(v)}'`);
  }
  const s = strip(v);
  const sign = s[0] === "+" || s[0] === "-" ? s[0] : "";
  let digits = "";
  let afterDigit = false;
  let ok = s.length > sign.length;
  for (const c of s.slice(sign.length)) {
    const d = C.digits[c];
    if (d !== undefined && d >= 0) {
      digits += d;
      afterDigit = true;
    } else if (c === "_" && afterDigit) afterDigit = false;
    else {
      ok = false;
      break;
    }
  }
  if (!ok || !afterDigit) throw pyError("ValueError", `invalid literal for int() with base 10: ${reprStr(v)}`);
  if (digits.length > 4300) {
    throw pyError("ValueError", `Exceeds the limit (4300 digits) for integer string conversion: value has ${digits.length} digits; `
      + "use sys.set_int_max_str_digits() to increase the limit");
  }
  return BigInt(sign + digits);
}

/** A BigInt as a Number when it is exact as one (records keep plain numbers), else the BigInt. */
function small(n) {
  return n >= -Number.MAX_SAFE_INTEGER && n <= Number.MAX_SAFE_INTEGER ? Number(n) : n;
}

/** What Python's `for r in records` walks: list items, dict keys, string characters; TypeError for anything else. */
function items(records) {
  if (Array.isArray(records)) return records;
  if (typeof records === "string") return Array.from(records);
  if (isDict(records)) return records instanceof Map ? Array.from(records.keys()) : Object.keys(records);
  throw pyError("TypeError", `'${typeName(records)}' object is not iterable`);
}

/** r[key] as Python reads it from a record: KeyError when absent, TypeError when r is not a dict. */
function field(r, key) {
  if (!isDict(r)) {
    const t = typeName(r);
    if (t === "str") throw pyError("TypeError", "string indices must be integers, not 'str'");
    if (t === "list") throw pyError("TypeError", "list indices must be integers or slices, not str");
    throw pyError("TypeError", `'${t}' object is not subscriptable`);
  }
  const v = dictGet(r, key);
  if (v === undefined) throw pyError("KeyError", `'${key}'`);
  return v;
}

/** check_page, plus the page reader it used (or null). */
function core(html, opts) {
  const handover = { reader: null };
  const result = checkPage(html, { ...opts, _handover: handover });
  return [result, handover.reader];
}

const ALNUM = "abcdefghijklmnopqrstuvwxyz0123456789";
const LOWER = ALNUM.slice(0, 26);
const UPPER = LOWER.toUpperCase();
const DIGIT = ALNUM.slice(26);
const isAlnum = (c) => c.length === 1 && (ALNUM.includes(c) || UPPER.includes(c));

/** pick(n) -> a number below n: Python's small fixed generator when seed is given, the system's random source otherwise. */
function draw(seed, url) {
  if (seed === null || seed === undefined) return (n) => crypto.randomInt(n);
  let state = crc32(Buffer.from(`${pyStr(seed)}\n${url}`, "utf8"));
  return (n) => {
    state = (Math.imul(state, 1103515245) + 12345) >>> 0;
    return (state >>> 16) % n;
  };
}

/** A random path segment shaped like `segment` (letters, digits, - and _ kept, same extension); 16 random letters and
 * digits when the name has fewer than 12 of them. */
function madeUp(segment, pick) {
  const cps = Array.from(segment);
  const dot = cps.lastIndexOf(".");
  const tail = dot > 0 ? cps.slice(dot + 1) : [];
  const ext = dot > 0 && tail.length >= 1 && tail.length <= 5 && tail.every(isAlnum) ? "." + tail.join("") : "";
  const stem = ext ? cps.slice(0, dot) : cps;
  if (stem.filter(isAlnum).length < 12) {
    let out = "";
    for (let i = 0; i < 16; i++) out += ALNUM[pick(36)];
    return out + ext;
  }
  let out = "";
  for (const c of stem.slice(0, 64)) {
    if (c === "-" || c === "_") out += c;
    else if (DIGIT.includes(c)) out += DIGIT[pick(10)];
    else if (UPPER.includes(c)) out += UPPER[pick(26)];
    else out += LOWER[pick(26)];
  }
  return out + ext;
}

/** Add item to a bounded list (moved to the end when already there), dropping the oldest past PROBES. */
function keep(list, item, eq = (a, b) => a === b) {
  const i = list.findIndex((x) => eq(x, item));
  if (i >= 0) list.splice(i, 1);
  list.push(item);
  if (list.length > PROBES) list.splice(0, list.length - PROBES);
}
const samePair = (a, b) => a[0] === b[0] && a[1] === b[1];

/** A stored [host, key] address as a reason shows it: the path, with the host when it is another one. */
function where(target, host) {
  return (target[0] !== host ? `//${target[0]}` : "") + "/" + target[1].replace(/^\/+/, "");
}

/** An address as text: bytes (Buffer, Uint8Array) decoded as UTF-8 as Python's probe_url does, anything else as str(). */
function addrText(v) {
  const b = asBytes(v);
  return b ? b.toString("utf8") : pyStr(v);
}

/** obj[key] = value as an own property, even for a key such as "__proto__" (a host may be named so). */
function own(obj, key, value) {
  Object.defineProperty(obj, key, { value, writable: true, enumerable: true, configurable: true });
}

/** The "probes" part of a saved memory, checked strictly as Python's _probes_from does; ValueError("bad probes"). */
function probesFrom(data) {
  const bad = () => pyError("ValueError", "bad probes");
  const whole = (v) => typeof v === "bigint";
  const list = (v) => Array.isArray(v);
  if (!isDict(data)) throw bad();
  const found = new Map();
  for (const [host, e] of data instanceof Map ? data.entries() : Object.entries(data)) {
    if (!isDict(e)) throw bad();
    const get = (k, d) => (dictGet(e, k) === undefined ? d : dictGet(e, k));
    const honest = get("honest", false);
    const p = get("p", []);
    const f = get("f", []);
    const to = get("to", []);
    if (typeof honest !== "boolean" || !list(p) || !list(f) || !list(to)) throw bad();
    if (!p.every((k) => typeof k === "string")) throw bad();
    if (!to.every((t) => list(t) && t.length === 2 && t.every((x) => typeof x === "string"))) throw bad();
    const records = f.map((r) => {
      if (!isDict(r) || typeof dictGet(r, "k") !== "string" || typeof dictGet(r, "r") !== "boolean"
        || !["n", "h", "t"].every((x) => whole(dictGet(r, x)))) throw bad();
      const a = dictGet(r, "a");
      if (a !== undefined && typeof a !== "string") throw bad();
      const rec = { k: dictGet(r, "k"), r: dictGet(r, "r"), n: small(dictGet(r, "n")), h: dictGet(r, "h"), t: small(dictGet(r, "t")) };
      return a === undefined ? rec : { ...rec, a };
    });
    found.set(host, { honest, p: p.slice(-PROBES), f: records.slice(-PROBES), to: to.slice(-PROBES).map((t) => [t[0], t[1]]) });
  }
  return found;
}

/** Pages already judged "ok", per site; checkPage here also asks whether a deep address shows one of them. */
class SiteMemory {
  /** perHost: how many page records to keep for each site (the oldest go first); a whole number of at least 1. */
  constructor(perHost = PER_HOST) {
    const whole = (typeof perHost === "number" && Number.isInteger(perHost)) || typeof perHost === "bigint";
    if (!whole || perHost < 1) throw new RangeError("per_host must be at least 1");
    this.perHost = perHost;
    this.hosts = new Map();
    this.probes = new Map(); // host -> { honest, p: [probe paths, lower-case], f: [records], to: [[host, key]] }
    this.pending = new Map(); // host -> Map(probe path -> anchor key): which page each probeUrl address was made next to
    this.endpoints = new Map(); // "host path" -> { full, run: request keys of the empty answers since } (not saved)
  }

  /** checkApi with the endpoint's memory: checkApi's options (url is needed for the memory) plus request, what tells
   * this request apart from others at the same address (a POST or GraphQL body, as text; default: the url's path and
   * query). After the endpoint (host + path) answered with items, EMPTY_RUN different requests in a row answered with
   * no items make that answer, and every next empty one, empty_shell with low confidence, signal api-empty-run. */
  checkApi(body, opts = {}) {
    const { checked, hollow, quietEmpty } = require("./api");
    const { request = null, ...rest } = opts;
    const seen = {};
    const res = checked(body, seen, rest);
    const url = rest.url === undefined || rest.url === null ? null : addrText(rest.url);
    const at = url ? parts(url) : null;
    if (at === null || !at[0] || seen.data === undefined || res.content_kind !== "data"
      || !["ok", "empty_shell", "missing_content"].includes(res.verdict)) return res;
    const path = at[1].replace(/\/+$/, "") || "/";
    const name = `${at[0]} ${path}`;
    const point = this.endpoints.get(name) || { full: false, run: [] };
    this.endpoints.delete(name);
    this.endpoints.set(name, point);
    while (this.endpoints.size > ENDPOINTS) this.endpoints.delete(this.endpoints.keys().next().value);
    if (!hollow(seen.data)) {
      point.full = true;
      point.run = [];
      return res;
    }
    let key = request !== null && request !== undefined ? addrText(request) : at[4] + (at[3] ? `?${at[3]}` : "");
    // a big POST body is kept as a hash, so 1,000 endpoints stay small (Python counts code points, JS UTF-16 units)
    if (key.length > 256) key = crypto.createHash("sha256").update(key).digest("hex");
    if (!point.run.includes(key)) {
      point.run.push(key);
      point.run = point.run.slice(-EMPTY_RUN);
    }
    if (!point.full || point.run.length < EMPTY_RUN) return res;
    return quietEmpty(res, signal("api-empty-run", "empty_shell", `${EMPTY_RUN}+ different requests in a row came back empty from ${path}, which answered with items before`));
  }

  /** How many records are kept, all sites together. */
  get size() {
    let n = 0;
    for (const s of this.hosts.values()) n += s.size;
    return n;
  }

  /** [host, record, 3-grams, deep] for a page the core called "ok", or null without a usable address. */
  _record(html, result, url, finalUrl, headers, reader) {
    const page = finalUrl || url;
    const at = page ? parts(pyStr(page)) : null;
    const asked = url ? parts(pyStr(url)) : null;
    if (at === null || !at[0]) return null;
    if (!reader) {
      const b = asBytes(html);
      if (b) {
        let ctype;
        if (headers && typeof headers === "object" && !Array.isArray(headers) && !asBytes(headers)) {
          const pairs = headers instanceof Map ? headers.entries() : Object.entries(headers);
          for (const [k, v] of pairs) if (pyStr(k).toLowerCase() === "content-type") ctype = pyStr(v);
        }
        html = decode(b, ctype === undefined ? null : ctype);
      }
      reader = new Page(html || "");
    }
    const [h, grams] = simhash(reader.text);
    const root = !!(search(HOME_PATH, at[1]) || (asked && search(HOME_PATH, asked[1])) || pathKey(at[1]) === "");
    const deep = !root && !(asked && pathKey(asked[1]) === "");
    const record = { k: pathKey(at[1]), r: root, n: result.text_length, h, t: titleHash(result.title) };
    return [at[0], record, grams, deep];
  }

  /** The signal for a deep page that repeats the site's home page or a page seen under OTHERS other paths. */
  _match(host, record, grams) {
    if (record.n < MIN_TEXT || grams < MIN_SHINGLES) return null;
    const seen = this.hosts.get(host);
    if (!seen || !seen.size) return null;
    const others = new Set();
    for (const rec of seen.values()) {
      if (rec.k === record.k) continue;
      const apart = same(rec, record);
      if (apart < 0) continue;
      if (rec.r) return signal("same-as-home", "soft_404", `the page is the site's home page (${apart} of 64 bits apart)`);
      others.add(rec.k);
    }
    if (others.size >= OTHERS) {
      const shown = Array.from(others, (k) => "/" + k.replace(/^\/+/, "")).sort(byCodePoint).slice(0, 3).join(", ");
      return signal("same-as-other-pages", "soft_404", `the page already seen at ${others.size} other paths: ${shown}`);
    }
    return null;
  }

  /** Keep a record for the site (replacing an older one for the same path), dropping the oldest past perHost. */
  learn(host, record) {
    let seen = this.hosts.get(host);
    if (!seen) this.hosts.set(host, (seen = new Map()));
    seen.delete(record.k);
    seen.set(record.k, record);
    while (seen.size > this.perHost && seen.size > 0) seen.delete(seen.keys().next().value);
  }

  /** The core result turned into the core's "not found" verdict when the memory found a match. */
  _judge(result, sig, record, host) {
    if (sig === null) return result;
    return { ...result, verdict: "soft_404", action: "drop", reason: `${sig.id} (${sig.detail})`,
      signals: [...result.signals, sig], vendor: null, confidence: this._confidence(sig, record, host) };
  }

  /** High for a probe match or a near-exact copy of the home page with its title, medium otherwise. */
  _confidence(sig, record, host) {
    if (sig.id === "probe-not-found") return "high";
    if (sig.id !== "same-as-home") return "medium";
    const seen = this.hosts.get(host);
    const homes = seen ? Array.from(seen.values()).filter((r) => r.r && r.t === record.t) : [];
    return homes.some((r) => popcount(r.h ^ record.h) <= SURE_BITS) ? "high" : "medium";
  }

  /**
   * A made-up sibling of url: same scheme, host and directory, the last path segment replaced by a random one of similar
   * shape (same extension), no query. seed (a number or text): the same address every time (tests); without it random.
   * Throws (ValueError) when url cannot be read as an address with a scheme and a host.
   */
  probeUrl(url, { seed = null } = {}) {
    const text = url ? addrText(url) : "";
    const at = text ? parts(text) : null;
    let split = null;
    if (at) split = urlsplit(text);
    if (!at || !at[0] || !split[0] || !split[1]) {
      throw pyError("ValueError", `not an address with a scheme and a host: ${reprStr(cpSlice(text, 80))}`);
    }
    const path = split[2] || "/";
    const cut = path.lastIndexOf("/") + 1;
    const made = `${split[0]}://${split[1]}${path.slice(0, cut)}${madeUp(path.slice(cut), draw(seed, text))}`;
    const probe = parts(made);
    if (probe !== null && probe[0] === at[0]) { // remembered so registerProbe knows the anchor page
      let waiting = this.pending.get(at[0]);
      if (!waiting) this.pending.set(at[0], (waiting = new Map()));
      const key = probe[1].replace(/\/+$/, "");
      waiting.delete(key);
      waiting.set(key, at[1].replace(/\/+$/, "")); // the anchor's own path, not folded with siblings
      while (waiting.size > PENDING) waiting.delete(waiting.keys().next().value);
    }
    return made;
  }

  /**
   * Remember what the site answered to a made-up address (from probeUrl): { host, kind } with kind "honest" (404/410),
   * "redirect" (ended on another address: kept), "soft" (2xx with a page: its fingerprint kept), "same-as-page" (2xx
   * with the very page the address was made next to, already checked here: nothing kept) or "unknown".
   * anchor: the address the probe was made next to (default: the one given to probeUrl on this memory).
   * Throws (ValueError) for an unreadable url. The probe address is never learned as a page.
   */
  registerProbe(url, { status = null, body = null, headers = null, finalUrl = null, anchor = null } = {}) {
    status = statusOf(status); // read as checkPage reads it: "404" counts, out of range or unreadable is no status
    const text = url ? addrText(url) : "";
    const asked = text ? parts(text) : null;
    if (!asked || !asked[0]) throw pyError("ValueError", `not an address with a host: ${reprStr(cpSlice(text, 80))}`);
    const host = asked[0];
    const key = pathKey(asked[1]);
    let entry = this.probes.get(host);
    if (!entry) this.probes.set(host, (entry = { honest: false, p: [], f: [], to: [] }));
    keep(entry.p, asked[1].replace(/\/+$/, "")); // as written (lower-case): a folded key could be the home page's
    const waiting = this.pending.get(host);
    const probeKey = asked[1].replace(/\/+$/, "");
    let near = waiting && waiting.has(probeKey) ? waiting.get(probeKey) : null;
    if (waiting) waiting.delete(probeKey);
    const anchorText = anchor ? addrText(anchor) : "";
    const given = anchorText ? parts(anchorText) : null;
    if (given !== null) near = given[0] === host ? given[1].replace(/\/+$/, "") : null;
    let kind = "unknown";
    let at = null;
    if (finalUrl) {
      try {
        at = parts(urljoin(text, addrText(finalUrl)));
      } catch (e) {
        at = null;
      }
    }
    if (status === 404 || status === 410) {
      kind = "honest";
      entry.honest = true;
    } else if (at !== null && at[0] && !(at[0] === host && pathKey(at[1]) === key)) {
      kind = "redirect";
      keep(entry.to, [at[0], pathKey(at[1])], samePair);
    } else if (body !== null && body !== undefined && (status === null || (status >= 200 && status <= 299))) {
      const [result, reader] = core(body, { status, headers, url: text });
      const made = this._record(body, result, text, null, headers, reader);
      if (made !== null && made[1].n >= MIN_TEXT && made[2] >= MIN_SHINGLES) {
        // A record is the anchor's only when folding its path merges it with no sibling (no page number etc.).
        const seen = near !== null && pathKey(near) === near ? this.hosts.get(host) : null;
        const page = seen && seen.has(near) ? seen.get(near) : null;
        if (page !== null && same(page, made[1]) >= 0) {
          kind = "same-as-page"; // the site ignored the made-up segment: its answer is a real page
        } else {
          kind = "soft";
          keep(entry.f, near === null ? made[1] : { ...made[1], a: near },
            (a, b) => a.k === b.k && a.r === b.r && a.n === b.n && a.h === b.h && a.t === b.t && a.a === b.a);
        }
      }
    }
    return { host, kind };
  }

  /** Drop the stored "not found" fingerprints made next to this page that this page matches: the site answered the
   * made-up address with this real page, so that fingerprint is never used again. */
  _void(url, finalUrl, made) {
    const entry = this.probes.get(made[0]);
    if (!entry || !entry.f.some((p) => p.a !== undefined)) return;
    const keys = [];
    for (const address of [url, finalUrl]) {
      const at = address ? parts(pyStr(address)) : null;
      if (at && at[0] === made[0]) keys.push(at[1].replace(/\/+$/, ""));
    }
    entry.f = entry.f.filter((p) => !(p.a !== undefined && keys.includes(p.a) && same(p, made[1]) >= 0));
  }

  /** Whether url is an address registered as a probe. */
  _isProbe(url) {
    const asked = url ? parts(pyStr(url)) : null;
    const entry = asked ? this.probes.get(asked[0]) : null;
    return Boolean(entry) && entry.p.includes(asked[1].replace(/\/+$/, ""));
  }

  /** probe-not-found when the page is the site's stored "not found" page, or ended where the probe was sent. */
  _probeSignal(url, finalUrl, made) {
    const asked = url ? parts(pyStr(url)) : null;
    const entry = this.probes.get(asked && asked[0] ? asked[0] : made ? made[0] : "");
    if (!entry) return null;
    // Never for the page asked for at a stored target (by url, or by finalUrl when no url says otherwise): that
    // address is the page's own, only another address ending there is the site's "not found" answer.
    const owner = asked && asked[0] ? asked : finalUrl && !url ? parts(pyStr(finalUrl)) : null;
    if (owner && owner[0] && entry.to.length && entry.to.some((t) => samePair(t, [owner[0], pathKey(owner[1])]))) return null;
    // Never for a home address: a site that sends every address (its home page too) to one place has moved or sits
    // behind a gate; that place is not its "not found" answer.
    if (asked && finalUrl && entry.to.length && !(search(HOME_PATH, asked[1]) || pathKey(asked[1]) === "")) {
      let at = null;
      try {
        at = parts(urljoin(pyStr(url), pyStr(finalUrl)));
      } catch (e) {
        at = null;
      }
      if (at !== null && at[0]) {
        const target = [at[0], pathKey(at[1])];
        if (!samePair(target, [asked[0], pathKey(asked[1])]) && entry.to.some((t) => samePair(t, target))) {
          return signal("probe-not-found", "soft_404", `ended on ${where(target, asked[0])}, where the site sends an address that cannot exist`);
        }
      }
    }
    if (made === null || !made[3] || !entry.f.length) return null;
    const [, record, grams] = made;
    if (record.n < MIN_TEXT || grams < MIN_SHINGLES) return null;
    for (let i = entry.f.length - 1; i >= 0; i--) {
      const probe = entry.f[i];
      const apart = same(probe, record);
      if (apart >= 0) {
        return signal("probe-not-found", "soft_404", `the page is the site's answer to the made-up address /${probe.k.replace(/^\/+/, "")} (${apart} of 64 bits apart)`);
      }
    }
    return null;
  }

  /** checkPage with the site's memory for an HTTP client's response, read as checkResponse does; options as
   * checkPage's, learn included. */
  checkResponse(res, body, opts) {
    const [html, rest] = require("./adapters").responseValues(res, body, opts);
    return this.checkPage(html, rest);
  }

  checkPage(html, opts = {}) {
    const { learn = true, ...rest } = opts;
    const [result, reader] = core(html, rest);
    if (result.verdict !== "ok") return result;
    const made = this._record(html, result, rest.url, rest.finalUrl, rest.headers, reader);
    const probing = this.probes.size > 0;
    if (made === null) {
      const s = probing ? this._probeSignal(rest.url, rest.finalUrl, null) : null;
      return s === null ? result : this._judge(result, s, null, null);
    }
    const [host, record, grams, deep] = made;
    if (probing) this._void(rest.url, rest.finalUrl, made);
    let sig = probing ? this._probeSignal(rest.url, rest.finalUrl, made) : null;
    if (sig === null && deep) sig = this._match(host, record, grams);
    if (sig === null && learn && !(probing && this._isProbe(rest.url))) this.learn(host, record);
    return this._judge(result, sig, record, host);
  }

  /** The memory as plain data, Python's to_dict() (h as BigInt). */
  toDict() {
    const hosts = {};
    for (const host of Array.from(this.hosts.keys()).sort(byCodePoint)) own(hosts, host, Array.from(this.hosts.get(host).values()));
    const out = { version: 1, per_host: this.perHost, hosts };
    if (this.probes.size) { // only when used: a memory without probes is saved exactly as by 0.5
      out.probes = {};
      for (const host of Array.from(this.probes.keys()).sort(byCodePoint)) {
        const e = this.probes.get(host);
        own(out.probes, host, { honest: e.honest, p: [...e.p], f: [...e.f], to: e.to.map((t) => [...t]) });
      }
    }
    return out;
  }

  /** The memory as the JSON text Python's save() writes. */
  dumps() {
    return dumps(this.toDict(), { separators: [",", ":"], intNumbers: true });
  }

  /** Write the memory to a JSON file (readable by the Python package too). */
  save(path) {
    fs.writeFileSync(path, this.dumps(), "utf8");
  }

  /**
   * A memory rebuilt from toDict's data or Python's to_dict() (unknown fields ignored). Accepts and refuses what Python's
   * from_dict does (its int(), bool(), str() and .items()); anything else throws Error("not a falseok memory file (...)").
   */
  static fromDict(data) {
    try {
      if (!isDict(data)) throw pyError("AttributeError", `'${typeName(data)}' object has no attribute 'get'`);
      const perHost = dictGet(data, "per_host");
      const mem = new SiteMemory(small(pyInt(perHost === undefined ? BigInt(PER_HOST) : perHost)));
      const got = dictGet(data, "hosts");
      const hosts = got === undefined ? new Map() : got;
      if (!isDict(hosts)) throw pyError("AttributeError", `'${typeName(hosts)}' object has no attribute 'items'`);
      for (const [host, records] of hosts instanceof Map ? hosts.entries() : Object.entries(hosts)) {
        for (const r of items(records)) {
          mem.learn(host, { k: pyText(field(r, "k")), r: pyBool(field(r, "r")), n: small(pyInt(field(r, "n"))),
            h: pyInt(field(r, "h")), t: small(pyInt(field(r, "t"))) });
        }
      }
      const probes = dictGet(data, "probes");
      if (probes !== undefined && probes !== null) mem.probes = probesFrom(probes);
      return mem;
    } catch (e) {
      let type = e.name;
      if (e instanceof RangeError) type = e.message.startsWith("per_host") ? "ValueError" : "RecursionError";
      throw new Error(`not a falseok memory file (${type}: ${cpSlice(String(e.message), 60)})`);
    }
  }

  /** A memory from the JSON text of dumps() or of Python's save(); unreadable JSON: "not a falseok memory file". */
  static loads(text) {
    let data;
    try {
      data = loads(text);
    } catch (e) {
      const type = e.name === "JSONDecodeError" ? e.name : e instanceof RangeError ? "RecursionError" : "ValueError";
      throw new Error(`not a falseok memory file (${type})`);
    }
    return SiteMemory.fromDict(data);
  }

  /** Read a memory written by save() (or by the Python package); bytes that are not UTF-8 are refused, as in Python. */
  static load(path) {
    const raw = fs.readFileSync(path);
    let text;
    try {
      text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(raw);
    } catch (e) {
      throw new Error("not a falseok memory file (UnicodeDecodeError)");
    }
    return SiteMemory.loads(text);
  }
}

/**
 * Check many pages so that their order does not matter: the first pass runs the core and remembers every "ok" page,
 * the second judges each deep page against all the others. items: { html, url, finalUrl, status, headers, ... } or
 * plain html; options: memory (an existing one to add to) and options for every page.
 */
function checkPagesWithMemory(items, options = {}) {
  const { memory, ...common } = options;
  const mem = memory || new SiteMemory();
  const done = [];
  for (const item of items) {
    const kw = typeof item === "string" || asBytes(item) ? { ...common, html: item } : { ...common, ...item };
    const { html, ...rest } = kw;
    const [result, reader] = core(html, rest);
    const made = result.verdict === "ok" ? mem._record(html, result, rest.url, rest.finalUrl, rest.headers, reader) : null;
    if (made !== null && mem.probes.size) mem._void(rest.url, rest.finalUrl, made);
    if (made !== null && !(mem.probes.size && mem._isProbe(rest.url))) mem.learn(made[0], made[1]);
    done.push([result, made, rest.url, rest.finalUrl]);
  }
  return done.map(([result, made, url, finalUrl]) => {
    let sig = mem.probes.size && result.verdict === "ok" ? mem._probeSignal(url, finalUrl, made) : null;
    if (made === null) return sig === null ? result : mem._judge(result, sig, null, null);
    const [host, record, grams, deep] = made;
    if (sig === null && deep) sig = mem._match(host, record, grams);
    return mem._judge(result, sig, record, host);
  });
}

module.exports = { SiteMemory, checkPagesWithMemory, simhash, pathKey, pyLower, own };
