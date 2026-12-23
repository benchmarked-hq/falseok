"use strict";
// Data check: did today's scrape silently lose rows or fields compared to the last good run? The same rules, issues and
// messages as the Python package's data.py. Inside, rows are Maps with whole numbers as BigInt (as pyjson reads them).
const fs = require("fs");
const { rx, escape } = require("./pyre");
const { strip, splitlines, cpLen, cpSlice } = require("./text");
const { loads, dumps, floatRepr, JSONDecodeError } = require("./pyjson");
const { gunzip, decodeWith } = require("./decode");
const { loadSignatures } = require("./page");
const { COLLECTION_KEYS } = require("./api");
const { pyLower, reprStr, typeName, isDict, byCodePoint } = require("./memory");

// ---- reading files ----

function decode(data) {
  if (data[0] === 0x1f && data[1] === 0x8b) {
    data = gunzip(data);
    if (data === null) throw new Error("looks gzip-compressed but cannot be unpacked");
  }
  const utf16 = data[0] === 0xff && data[1] === 0xfe ? "utf-16le" : data[0] === 0xfe && data[1] === 0xff ? "utf-16be" : null;
  if (utf16) return new TextDecoder(utf16, { fatal: true }).decode(data);
  if (data.subarray(0, 4096).includes(0)) throw new Error("binary file, not JSON or CSV");
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(data);
  } catch (e) {
    return decodeWith(data, "cp1252"); // what Excel on Windows saves
  }
}

/** Every list of objects inside a JSON document, up to 3 levels down, but for the "errors" of an answer: [how many
 * objects, list]. */
function* rowLists(node, depth = 0, collection = false) {
  if (Array.isArray(node)) {
    const dicts = node.filter(isDict).length;
    if (dicts || (collection && !node.length)) yield [dicts, node];
  } else if (node instanceof Map && depth < 3) {
    for (const [key, v] of node) if (key !== "errors") yield* rowLists(v, depth + 1, COLLECTION_KEYS.has(key) || node.size === 1);
  }
}

/** The key of the first empty list inside a JSON object, up to 3 levels down, or null. */
function emptyList(node, depth = 0) {
  if (!(node instanceof Map) || depth >= 3) return null;
  for (const [key, v] of node) {
    const name = Array.isArray(v) && !v.length ? key : emptyList(v, depth + 1);
    if (name !== null) return name;
  }
  return null;
}

/** loads, with JSON nested too deep for the parser reported as a JSONDecodeError (as unparseable JSON). */
function parse(text) {
  try {
    return loads(text);
  } catch (e) {
    if (e instanceof RangeError) throw new JSONDecodeError("nested too deep", text, 0);
    throw e;
  }
}

function fromJson(text) {
  const data = parse(text);
  if (Array.isArray(data)) return data.filter(isDict);
  if (!isDict(data)) throw new Error(`the JSON holds a single ${typeName(data)}, not rows`);
  let best = null;
  for (const c of rowLists(data)) if (best === null || c[0] > best[0]) best = c;
  if (best) return best[1].filter(isDict);
  const errors = data.get("errors");
  if (errors && !isEmpty(errors)) throw new Error('no rows in the JSON, only "errors"');
  const name = emptyList(data);
  if (name !== null) { // {"hotels": [], "count": 0} is a run that found nothing, not a dataset of one row
    throw new Error(`no rows in the JSON: its list "${name}" is empty (save a single record as a list or as JSON Lines)`);
  }
  return [data];
}

function fromJsonl(text) {
  const rows = [];
  splitlines(text).forEach((line, i) => {
    if (!strip(line)) return;
    let r;
    try {
      r = parse(line);
    } catch (e) {
      throw e instanceof JSONDecodeError ? new Error(`line ${i + 1} is not valid JSON (${e.msg})`) : e;
    }
    if (isDict(r)) rows.push(r);
  });
  return rows;
}

/** Python's csv.reader(text, delimiter=..., skipinitialspace=True) for text whose lines end in "\n". */
function cells(text, delimiter) {
  const table = [];
  let i = 0;
  while (i < text.length) {
    if (text[i] === "\n") { // a blank line
      table.push([]);
      i++;
      continue;
    }
    const row = [];
    for (;;) { // one field a turn
      while (text[i] === " ") i++;
      let field = "";
      if (text[i] === '"') {
        i++;
        for (;;) {
          const end = text.indexOf('"', i);
          if (end < 0) {
            field += text.slice(i);
            i = text.length;
            break;
          }
          field += text.slice(i, end);
          i = end + 1;
          if (text[i] !== '"') break;
          field += '"';
          i++;
        }
      }
      const start = i;
      while (i < text.length && text[i] !== delimiter && text[i] !== "\n") i++;
      row.push(field + text.slice(start, i));
      if (text[i] !== delimiter) break;
      i++;
    }
    table.push(row);
    i++;
  }
  return table;
}

/** The separator that splits the header and gives the most lines the header's width; the comma when none does. The comma
 * goes last: "Price, EUR;Name" over "1,50;Bread" splits evenly by both. */
function delimiterOf(sample) {
  let best = ",";
  let top = 0;
  for (const d of "\t;|,") {
    const widths = cells(sample, d).map((r) => r.length).filter((n) => n);
    const share = widths[0] > 1 ? widths.filter((n) => n === widths[0]).length / widths.length : 0;
    if (share > top) [best, top] = [d, share];
  }
  return best;
}

function fromCsv(text) {
  text = text.replace(/\r\n?/g, "\n").replace(/^\n+/, "");
  const told = /^"?sep=(.)"?\n+/iu.exec(text); // Excel's own first line
  if (told) text = text.slice(told[0].length);
  let sample = cpSlice(text, 8192);
  if (sample.length < text.length) sample = sample.slice(0, sample.lastIndexOf("\n") + 1) || sample; // no half line
  const table = cells(text, told ? told[1] : delimiterOf(sample));
  if (!table.length) return [];
  const seen = new Map();
  const header = table[0].map((cell, i) => {
    const name = strip(cell) || `column_${i + 1}`;
    seen.set(name, (seen.get(name) || 0) + 1);
    return seen.get(name) === 1 ? name : `${name}_${seen.get(name)}`;
  });
  const rows = [];
  for (const line of table.slice(1)) {
    if (!line.some((c) => strip(c))) continue;
    const row = new Map(header.map((h, i) => [h, i < line.length ? line[i] : null]));
    for (let i = header.length; i < line.length; i++) row.set(`column_${i + 1}`, line[i]); // a ragged row: extra columns
    rows.push(row);
  }
  return rows;
}

const HTML = rx("^<(?:!doctype\\s+html|html|head|body|title|h1|div|p)\\b", "i", "");
const NOT_WS = rx("\\S", "", "g");

/** Whether the text is an HTML page: a tag of its frame after any comments. */
function isHtml(text) {
  const skip = (from) => {
    NOT_WS.lastIndex = from;
    const m = NOT_WS.exec(text);
    return m ? m.index : text.length;
  };
  let at = skip(0);
  while (text.startsWith("<!--", at)) {
    const end = text.indexOf("-->", at);
    at = end < 0 ? text.length : skip(end + 3);
  }
  return HTML.test(text.slice(at, at + 200));
}

/** The rows of a file's bytes, as Maps; path only tells the format. */
function parseRows(data, path) {
  const text = decode(data);
  const low = pyLower(String(path)).replace(/\.gz$/, "");
  if (isHtml(text)) throw new Error("HTML page where rows were expected");
  const start = strip(text)[0];
  if (/\.(csv|tsv)$/.test(low) || (start !== "[" && start !== "{")) {
    if (!strip(text)) return [];
    let scalar;
    try {
      scalar = parse(text);
    } catch (e) {
      if (!(e instanceof JSONDecodeError)) throw e;
      if (/\.(json|jsonl|ndjson)$/.test(low)) throw new Error("invalid JSON");
      return fromCsv(text);
    }
    throw new Error(`the file holds a single JSON ${typeName(scalar)}, not rows`);
  }
  if (/\.(jsonl|ndjson)$/.test(low)) return fromJsonl(text);
  try {
    return fromJson(text);
  } catch (e) {
    if (e instanceof JSONDecodeError) return fromJsonl(text);
    throw e;
  }
}

/** A value read by pyjson as JSON.parse would give it. */
function plain(v) {
  if (typeof v === "bigint") return Number(v);
  if (Array.isArray(v)) return v.map(plain);
  return v instanceof Map ? Object.fromEntries(Array.from(v, ([k, x]) => [k, plain(x)])) : v;
}

/** Read JSON (a list, or an object holding one), JSON Lines or CSV, guessing from the content. Throws when the file
 * holds no rows we can read. */
function loadRows(path) {
  return unlessTooDeep(() => parseRows(fs.readFileSync(path), path).map(plain));
}

/** What f returns; an object nested too deep to walk, or one that holds itself, is refused with a clear message. */
function unlessTooDeep(f) {
  try {
    return f();
  } catch (e) {
    if (e instanceof RangeError) throw new Error("a row is nested too deep, or refers to itself");
    throw e;
  }
}

/** A caller's value as pyjson would have read it once saved: objects as Maps, dates as text, whole numbers as BigInt. */
function inner(v) {
  if (typeof v === "number") return Number.isInteger(v) && !Object.is(v, -0) ? BigInt(v) : v;
  if (v === null || typeof v !== "object" || v instanceof Map) return v;
  if (Array.isArray(v) || v instanceof Set) return Array.from(v, inner);
  if (typeof v.toJSON === "function") return inner(v.toJSON()); // a Date, an ObjectId ...
  return new Map(Object.entries(v).map(([k, x]) => [k, inner(x)]));
}

// ---- judging values ----

const EMPTY_WORDS = new Set(["", "null", "none", "n/a", "na", "nan", "undefined", "-"]);
const BOOL_WORDS = new Set(["true", "false", "yes", "no", "y", "n", "on", "off"]);
const NUMBER = rx("^[+-]?(\\d[\\d,. ']*)?\\d$|^[+-]?\\d*[.,]\\d+$", "", "");
const MONEY = rx("^[\\s$€£¥₹₽₺₩¢%]+|[\\s$€£¥₹₽₺₩¢%]+$|^(usd|eur|gbp|ron|lei|chf|cad|aud)\\s*|\\s*(usd|eur|gbp|ron|lei|chf|cad|aud)$", "i");
const NOT_NUMBER = rx("[^\\d\\s+\\-.,'$€£¥₹₽₺₩¢%usdeiorgbpnlchfaUSDEIORGBPNLCHFAſİı]", "", "");

function isEmpty(v) {
  if (v === null || v === undefined || Number.isNaN(v)) return true;
  if (typeof v === "string") return EMPTY_WORDS.has(pyLower(strip(v)));
  if (Array.isArray(v)) return !v.length;
  return v instanceof Map && !v.size;
}

function kindOf(v) {
  if (typeof v === "boolean") return "bool";
  if (typeof v === "bigint" || typeof v === "number") return "number";
  if (typeof v === "string") {
    const s = strip(v).replace(/[\u00a0\u202f]/g, " ");
    if (BOOL_WORDS.has(pyLower(s))) return "bool"; // CSV keeps booleans as text
    return !NOT_NUMBER.test(s) && NUMBER.test(s.replace(MONEY, "")) ? "number" : "text";
  }
  if (Array.isArray(v)) return "list";
  return v instanceof Map ? "object" : typeof v; // a function or a symbol
}

/** 0/1 and true/false are the same column in different clothes. */
function sameKind(a, b) {
  return a === b || (a === "bool" && b === "number") || (a === "number" && b === "bool");
}

/** A stable text form of any value. */
function dump(v, depth = 0) {
  if (depth > 40) return "..."; // deeper than any real record; stops runaway recursion
  if (v instanceof Map) {
    return "{" + Array.from(v.keys()).sort(byCodePoint).map((k) => `${k}:${dump(v.get(k), depth + 1)}`).join(",") + "}";
  }
  if (Array.isArray(v)) return "[" + v.map((x) => dump(x, depth + 1)).join(",") + "]";
  return dumps(v);
}

/** A row as text, to spot exact repeats, whatever the order of its keys; one nested too deep falls back to dump. */
function rowKey(row) {
  const text = (v) => {
    if (v instanceof Map) return "{" + Array.from(v.keys()).sort().map((k) => dumps(k) + ":" + text(v.get(k))).join() + "}";
    return Array.isArray(v) ? "[" + v.map(text).join() + "]" : dumps(v);
  };
  try {
    return text(row);
  } catch (e) {
    if (e instanceof RangeError) return "\0" + dump(row);
    throw e;
  }
}

/** What each field of a run holds: rows with the key, empty values, kinds, and up to two different values. */
class Profile {
  constructor(rows, judged) {
    this.n = rows.length;
    this.fields = new Map();
    for (const r of rows) {
      for (const [k, v] of r) {
        let f = this.fields.get(k);
        if (!f) this.fields.set(k, f = { have: 0, empty: 0, kinds: new Map(), values: new Set() });
        f.have++;
        let j = typeof v === "string" ? judged.get(v) : undefined; // most texts come back: each one is judged once
        if (j === undefined) {
          j = isEmpty(v) ? "" : kindOf(v);
          if (typeof v === "string") judged.set(v, j);
        }
        if (j === "") f.empty++;
        else {
          f.kinds.set(j, (f.kinds.get(j) || 0) + 1);
          if (f.values.size < 2) f.values.add(dump(v));
        }
      }
    }
  }

  /** Rows where the field is filled. */
  filled(k) {
    const f = this.fields.get(k);
    return f ? f.have - f.empty : 0;
  }

  emptyRate(k) {
    return this.n ? (this.n - this.filled(k)) / this.n : 0; // a missing key counts as empty
  }

  /** The most frequent kind; ties: text wins (the general kind), then by name. */
  mainKind(k) {
    const kinds = Array.from(this.fields.get(k).kinds);
    if (!kinds.length) return null;
    return kinds.sort((a, b) => b[1] - a[1] || (a[0] !== "text") - (b[0] !== "text") || (a[0] < b[0] ? -1 : 1))[0][0];
  }
}

/** Python's f"{x * 100:.0f}%": a half goes to the even number. */
function pct(x) {
  const y = x * 100;
  const low = Math.floor(y);
  return `${y - low === 0.5 ? low + (low % 2) : Math.round(y)}%`;
}

let PHRASES = null;

/** True when the value reads as block-page text; a phrase deep inside a long description or review is content. */
function blockHit(v) {
  if (PHRASES === null) {
    const parts = loadSignatures().filter((s) => s.in_data).map((s) => `(?:${s.regex ? s.pattern : escape(s.pattern)})`);
    PHRASES = rx(parts.join("|"), "i", "");
  }
  const m = PHRASES.exec(v);
  return m !== null && (cpLen(v) <= 400 || cpLen(v.slice(0, m.index)) < 200 || strip(v)[0] === "<");
}

const GROUP_FIELDS = ["search", "searchQuery", "search_query", "query", "keywords", "keyword", "input", "inputUrl",
  "startUrl", "searchUrl", "url"];

/** Python's str() of a value; a list or an object as dump writes it. */
function pyStr(v) {
  if (typeof v === "object") return dump(v);
  if (typeof v === "boolean") return v ? "True" : "False";
  return typeof v === "number" ? floatRepr(v) : String(v);
}

/** The field that says which input a row came from: the one asked for, else the first usual input-echo field that is on
 * every row and repeats. */
function groupField(rows, group) {
  if (group !== null) {
    if (!rows.some((r) => r.has(group))) throw new Error(`group field ${reprStr(String(group))} is not in the data`);
    return group;
  }
  for (const k of GROUP_FIELDS) {
    const vals = rows.map((r) => r.get(k));
    if (vals.some((v) => isEmpty(v) || typeof v === "object")) continue;
    const n = new Set(vals.map(pyStr)).size;
    if (n > 1 && n < vals.length) return k;
  }
  return null;
}

function checkShare(name, x) {
  if (typeof x !== "number" || !(x >= 0 && x <= 1)) {
    throw new Error(`${name} must be a share between 0 and 1 (0.2 = 20%), got ${typeof x === "number" ? floatRepr(x) : x}`);
  }
}

/** Map of field -> the least share of rows where it must be filled; plain names mean every row. */
function required(want) {
  if (want === null || want === undefined) return new Map();
  if (typeof want === "string") want = [want];
  const wanted = want instanceof Map ? want
    : new Map(typeof want[Symbol.iterator] === "function" ? Array.from(want, (k) => [k, 1]) : Object.entries(want));
  for (const [k, share] of wanted) checkShare(`require ${reprStr(k)}`, share);
  return wanted;
}

/**
 * Check a dataset on its own, and against a previous good run if you pass one: the Python package's compare().
 * Returns { ok, rows, rows_before, issues, notes }.
 */
function compare(rows, before = null, options = {}) {
  const { maxDrop = 0.2, maxEmptyJump = 0.15, maxDuplicates = 0.05, group = null, minRows = null, require: want, asked = null, place = null } = options || {};
  checkShare("max_drop", maxDrop);
  checkShare("max_empty_jump", maxEmptyJump);
  checkShare("max_duplicates", maxDuplicates);
  if (minRows !== null && !(Number.isInteger(minRows) && minRows >= 1)) {
    throw new Error(`min_rows must be a whole number of 1 or more, got ${minRows}`);
  }
  const wanted = required(want);
  const { wrongRows, strings, checkPlace } = asked !== null || place !== null ? require("./answer") : {};
  const searched = strings ? strings(asked, "asked") : null;
  if (checkPlace) checkPlace(place);
  const maps = (list) => unlessTooDeep(() => Array.from(list, inner)).filter((r) => r instanceof Map);
  rows = maps(rows);
  if (rows.length && group !== null) groupField(rows, group); // fails now, not only when a constant turns up
  if (before !== null) before = maps(before);
  const judged = new Map(); // shared by both runs
  const now = new Profile(rows, judged);
  const issues = [];
  const notes = [];
  const add = (kind, field, message) => issues.push({ kind, field, message });
  const report = () => ({ ok: !issues.length, rows: now.n, rows_before: before === null ? null : before.length, issues, notes });

  if (!now.n) {
    add("rows_dropped", null, "the dataset is empty");
    return report();
  }
  if (minRows !== null && now.n < minRows) add("rows_below_min", null, `${now.n} rows, at least ${minRows} required`);

  if (searched) {
    const off = wrongRows(rows, searched, place);
    if (off) add("rows_not_asked", null, off.detail);
  }

  const dupes = now.n - new Set(rows.map(rowKey)).size;
  if (dupes / now.n > maxDuplicates) add("duplicates", null, `${dupes} of ${now.n} rows are exact repeats (${pct(dupes / now.n)})`);

  // Block text that ended up inside the data ("Robot Check" as a product title); each distinct text is searched once.
  const hits = new Set(Array.from(judged.keys()).filter(blockHit));
  let hitRows = 0;
  let example = null;
  for (const r of hits.size ? rows : []) {
    const hit = Array.from(r).find(([, v]) => hits.has(v));
    if (!hit) continue;
    hitRows++;
    example = example || hit;
  }
  if (hitRows) {
    add("block_text", example[0], `${hitRows} ${hitRows === 1 ? "row contains" : "rows contain"} block-page text, `
      + `e.g. ${example[0]} = "${cpSlice(example[1], 60)}"`);
  }

  for (const [k, share] of wanted) {
    const filled = now.filled(k);
    if (filled / now.n < share) add("field_below_min", k, `${k}: filled in ${filled} of ${now.n} rows, at least ${pct(share)} required`);
  }

  if (before === null) {
    for (const k of now.fields.keys()) {
      if (now.emptyRate(k) === 1 && now.n >= 3 && !wanted.has(k)) {
        notes.push({ kind: "field_emptied", field: k,
          message: `${k}: empty in all ${now.n} rows (no earlier run to compare: maybe never filled for this kind of search)` });
      }
    }
    return report();
  }

  const old = new Profile(before, judged);
  if (old.n) {
    const drop = (old.n - now.n) / old.n;
    if (drop > maxDrop) add("rows_dropped", null, `${now.n} rows, was ${old.n} (-${pct(drop)})`);
  }
  let key = null; // the grouping field, found the first time a constant needs it ("" = none)
  for (const [k, was] of old.fields) {
    if (old.emptyRate(k) >= 0.95) continue; // was already empty, nothing to lose
    const is = now.fields.get(k);
    if (!is) {
      add("field_missing", k, `${k}: gone (was in ${pct(was.have / old.n)} of rows)`);
      continue;
    }
    // Exact counts first, so that a 3/20 increase compares equal to 0.15.
    const jump = ((now.n - now.filled(k)) * old.n - (old.n - old.filled(k)) * now.n) / (now.n * old.n);
    if (jump > maxEmptyJump) {
      add("field_emptied", k, `${k}: ${pct(old.emptyRate(k))} empty before, ${pct(now.emptyRate(k))} now`);
      continue;
    }
    const [kindWas, kindIs] = [old.mainKind(k), now.mainKind(k)];
    if (kindWas && kindIs && !sameKind(kindWas, kindIs)) add("type_changed", k, `${k}: was mostly ${kindWas}, now mostly ${kindIs}`);
    if (was.values.size > 1 && is.values.size === 1 && now.n >= 5) {
      if (key === null) key = groupField(rows.concat(before), group) || ""; // both runs: this one may hold a single input
      if (key && new Set(rows.filter((r) => !isEmpty(r.get(key))).map((r) => pyStr(r.get(key)))).size < 2) {
        continue; // one input in this run: a value equal on all its rows is that input's own
      }
      add("field_constant", k, `${k}: every row now has the same value ${cpSlice(Array.from(is.values)[0], 40)}`);
    }
  }
  return report();
}

/** Check one dataset with no previous run to compare against. */
function checkRows(rows, options) {
  return compare(rows, null, options);
}

module.exports = { compare, checkRows, loadRows, parseRows, isEmpty };
