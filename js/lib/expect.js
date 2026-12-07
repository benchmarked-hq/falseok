"use strict";
// expect: the caller says what a good page must contain ("a product page has a price"). The same rules and messages
// as the Python package's expect.py: prepare() checks the value before the page is read, apply() fills `expected`.

const { rx } = require("./pyre");
const { cpLen, cpSlice, isascii, strip } = require("./text");

// Whitespace the same in both languages (Python's str.isspace set): a run of it counts as one space.
const WS = /[\t\n\x0b\x0c\r\x1c-\x1f \x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+/g;
const KEYS = ["all", "any", "pattern", "keys"];
const REASON_CAP = 200;
const NOT_JSON = Symbol("not JSON");

let pyLowerFn = null;
/** Python's str.lower(), fast on ASCII text. */
function lower(s) {
  if (isascii(s)) return s.toLowerCase();
  if (pyLowerFn === null) pyLowerFn = require("./memory").pyLower;
  return pyLowerFn(s);
}

function fold(text) {
  return lower(text).replace(WS, " ");
}

const isList = (v) => Array.isArray(v) || v instanceof Set;

function texts(value, what) {
  if (typeof value === "string") value = [value];
  else if (isList(value)) {
    const set = value instanceof Set;
    value = Array.from(value);
    if (set && value.every((v) => typeof v === "string")) value.sort(pyCompare);
    if (!value.length) throw new Error(`${what} must not be an empty list`);
  } else throw new TypeError(`${what} must be a string or a list of strings`);
  return value.map((v) => {
    if (typeof v !== "string") throw new TypeError(`${what} must be a string or a list of strings`);
    const folded = fold(v);
    if (!folded || folded === " ") throw new Error(`${what} must not hold an empty string`);
    return [v, folded, isascii(folded)];
  });
}

/** Python's order of strings (by code point), not JavaScript's (by UTF-16 unit). */
function pyCompare(a, b) {
  const x = Array.from(a, (c) => c.codePointAt(0));
  const y = Array.from(b, (c) => c.codePointAt(0));
  for (let i = 0; i < Math.min(x.length, y.length); i++) if (x[i] !== y[i]) return x[i] - y[i];
  return x.length - y.length;
}

function pattern(value, what) {
  if (typeof value === "string") {
    if (!value) throw new Error(`${what} must not be an empty pattern`);
    let re;
    try {
      re = rx(value, "", "");
    } catch (e) {
      if (e.unsupported) throw new RangeError(`${what}: ${e.message} (Python only, see docs/expect.md)`);
      throw new Error(`${what}: bad regex (${e.message})`);
    }
    return { re, source: value };
  }
  if (value instanceof RegExp) {
    const flags = value.flags.replace(/[gy]/g, ""); // searched from the start every time, whatever lastIndex says
    return { re: new RegExp(value.source, flags), source: value.source };
  }
  throw new TypeError(`${what} must be a compiled pattern or a regex string`);
}

function keyPaths(value) {
  if (typeof value === "string") value = [value];
  else if (!Array.isArray(value) || !value.length) {
    if (Array.isArray(value)) throw new Error("expect keys must not be an empty list");
    throw new TypeError("expect keys must be a dotted path or a list of dotted paths");
  }
  return value.map((path) => {
    if (typeof path !== "string") throw new TypeError("expect keys must be a dotted path or a list of dotted paths");
    const parts = path.split(".");
    if (!parts.every((p) => p)) throw new Error(`expect keys: "${path}" is not a dotted path (an empty part)`);
    return [path, parts];
  });
}

/**
 * The rule for one expect value: { any, all, pattern, keys }, each null when not asked for. TypeError or Error, with a
 * sentence naming the problem, for a value that cannot be one.
 */
function prepare(expect) {
  const rule = { any: null, all: null, pattern: null, keys: null };
  if (typeof expect === "string" || isList(expect)) {
    rule.any = texts(expect, "expect");
  } else if (expect instanceof RegExp) {
    rule.pattern = pattern(expect, "expect");
  } else if (expect !== null && typeof expect === "object" && Object.getPrototypeOf(expect) === Object.prototype) {
    const names = Object.keys(expect);
    const bad = names.filter((k) => !KEYS.includes(k)).sort(pyCompare);
    if (bad.length) throw new Error(`expect: unknown key ${bad.join(", ")}: valid ones are all, any, pattern, keys`);
    if (!names.length) throw new Error("expect must not be an empty dict: give all, any, pattern or keys");
    if ("any" in expect) rule.any = texts(expect.any, "expect any");
    if ("all" in expect) rule.all = texts(expect.all, "expect all");
    if ("pattern" in expect) rule.pattern = pattern(expect.pattern, "expect pattern");
    if ("keys" in expect) rule.keys = keyPaths(expect.keys);
  } else {
    throw new TypeError("expect must be a string, a list of strings, a compiled pattern or a dict with all, any, "
      + "pattern or keys");
  }
  return rule;
}

function has(data, parts) {
  for (const part of parts) {
    if (data instanceof Map) {
      if (!data.has(part)) return false;
      data = data.get(part);
    } else if (Array.isArray(data)) {
      if (!/^[0-9]+$/.test(part) || Number(part) >= data.length) return false;
      data = data[Number(part)];
    } else if (data !== null && typeof data === "object" && !(data instanceof Uint8Array)) {
      if (!Object.prototype.hasOwnProperty.call(data, part)) return false;
      data = data[part];
    } else return false;
  }
  return data !== null && data !== undefined;
}

/** The JSON value of a body (Python's json.loads), or NOT_JSON. */
function parseJson(text) {
  const { loads } = require("./pyjson");
  try {
    return loads(text);
  } catch (e) {
    return NOT_JSON;
  }
}

const quoted = (items) => items.map((v) => `"${v}"`).join(", ");
const keyWord = (items) => (items.length > 1 ? "keys" : "key");

/**
 * found(item): is a folded text in Python's lower(page), runs of whitespace as one space? Exact, and fast for ASCII
 * texts: the engine's own toLowerCase() differs from Python's lower() only on non-ASCII letters, and the only ones whose
 * lower form is or holds an ASCII letter are U+0130 and U+212A; a page without them is searched in its native lowered
 * form, a page with them (or a text with other characters) takes the exact, slower path.
 */
function haystack(text) {
  let fast = null;
  let fastSpaced = null;
  let low = null;
  let spaced = null;
  let special = null;
  return ([, folded, ascii]) => {
    if (ascii) {
      if (special === null) special = text.includes("\u0130") || text.includes("\u212a");
      if (!special) {
        if (fast === null) fast = text.toLowerCase();
        if (!folded.includes(" ")) return fast.includes(folded);
        if (fastSpaced === null) fastSpaced = fast.replace(WS, " ");
        return fastSpaced.includes(folded);
      }
    }
    if (low === null) low = lower(text);
    if (!folded.includes(" ")) return low.includes(folded);
    if (spaced === null) spaced = low.replace(WS, " ");
    return spaced.includes(folded);
  };
}

/** What the page lacks, one phrase per failed part (empty: everything expected is there). */
function missing(rule, text, data) {
  const gaps = [];
  if (rule.any || rule.all) {
    const found = haystack(text);
    if (rule.any && !rule.any.some(found)) {
      gaps.push((rule.any.length > 1 ? "none of " : "") + quoted(rule.any.map(([v]) => v)));
    }
    if (rule.all) {
      const lost = rule.all.filter((t) => !found(t)).map(([v]) => v);
      if (lost.length) gaps.push(quoted(lost));
    }
  }
  if (rule.pattern && !rule.pattern.re.test(text)) gaps.push(`no match for /${rule.pattern.source}/`);
  if (rule.keys) {
    if (data === undefined) data = parseJson(strip(text));
    if (data === NOT_JSON) {
      gaps.push(`${keyWord(rule.keys)} ${quoted(rule.keys.map(([p]) => p))} (the body is not JSON)`);
    } else {
      const lost = rule.keys.filter(([, parts]) => !has(data, parts)).map(([p]) => p);
      if (lost.length) gaps.push(`${keyWord(lost)} ${quoted(lost)}`);
    }
  }
  return gaps;
}

/**
 * Fill result.expected; an "ok" page that lacks the content becomes missing_content (high, drop); any other verdict
 * stays, with the signal added. data: the parsed JSON body when the caller has it (else parsed when keys are asked for).
 */
function apply(result, rule, text, data) {
  const gaps = missing(rule, text, data);
  result.expected = !gaps.length;
  if (gaps.length) {
    let detail = gaps.join("; ");
    if (cpLen(detail) > REASON_CAP) detail = cpSlice(detail, REASON_CAP - 3) + "...";
    result.signals.push({ id: "expect-missing", category: "missing_content", detail, vendor: null });
    if (result.verdict === "ok") {
      result.verdict = "missing_content";
      result.vendor = null;
      result.reason = `expected content missing: ${detail}`;
      result.confidence = "high";
      result.action = "drop";
    }
  }
  return result;
}

module.exports = { prepare, apply, missing, REASON_CAP };
