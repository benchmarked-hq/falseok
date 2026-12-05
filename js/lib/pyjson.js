"use strict";
// Python's json.loads / json.dumps, as falseok's Python side sees them: whole numbers become BigInt, other numbers
// (NaN and Infinity included) Number; objects become Map (key order and duplicate keys as in a Python dict); the same
// error messages and positions; nesting deeper than Python's limit throws.
const { cpLen } = require("./text");

const MAX_DEPTH = 9997; // Python 3.12 raises RecursionError past this nesting
const MAX_DIGITS = 4300; // Python's default limit for int(str)

/** Python's json.JSONDecodeError: msg, pos (in code points), lineno, colno. */
class JSONDecodeError extends Error {
  constructor(msg, doc, at) {
    const head = doc.slice(0, at);
    const pos = cpLen(head);
    const nl = head.lastIndexOf("\n");
    const lineno = (head.match(/\n/g) || []).length + 1;
    const colno = pos - (nl < 0 ? -1 : cpLen(head.slice(0, nl)));
    super(`${msg}: line ${lineno} column ${colno} (char ${pos})`);
    Object.assign(this, { msg, pos, lineno, colno, name: "JSONDecodeError" });
  }
}

const WS = new Set([" ", "\t", "\n", "\r"]);
const ESC = { '"': '"', "\\": "\\", "/": "/", b: "\b", f: "\f", n: "\n", r: "\r", t: "\t" };
const HEX = /^[0-9a-fA-F]{4}$/;

function isDigit(c) {
  return c !== undefined && c >= "0" && c <= "9";
}

/** The index after the whitespace at i. */
function ws(s, i) {
  while (i < s.length && WS.has(s[i])) i++;
  return i;
}

/** A string whose opening quote is at end - 1: [text, index after the closing quote]. */
function scanString(s, end) {
  const begin = end - 1;
  const n = s.length;
  let out = "";
  for (;;) {
    let next = end;
    let c = "";
    for (; next < n; next++) {
      c = s[next];
      if (c === '"' || c === "\\") break;
      if (c.charCodeAt(0) <= 0x1f) throw new JSONDecodeError("Invalid control character at", s, next);
    }
    if (next >= n) throw new JSONDecodeError("Unterminated string starting at", s, begin);
    out += s.slice(end, next);
    next++;
    if (c === '"') return [out, next];
    if (next === n) throw new JSONDecodeError("Unterminated string starting at", s, begin);
    c = s[next];
    if (c !== "u") {
      if (!(c in ESC)) throw new JSONDecodeError("Invalid \\escape", s, next - 1);
      out += ESC[c];
      end = next + 1;
      continue;
    }
    const u = next;
    end = next + 5;
    if (end >= n) throw new JSONDecodeError("Invalid \\uXXXX escape", s, u);
    const hex = s.slice(u + 1, end);
    if (!HEX.test(hex)) throw new JSONDecodeError("Invalid \\uXXXX escape", s, u);
    let code = parseInt(hex, 16);
    if (code >= 0xd800 && code <= 0xdbff && end + 6 < n && s[end] === "\\" && s[end + 1] === "u") {
      const hex2 = s.slice(end + 2, end + 6);
      if (!HEX.test(hex2)) throw new JSONDecodeError("Invalid \\uXXXX escape", s, end + 1);
      const low = parseInt(hex2, 16);
      if (low >= 0xdc00 && low <= 0xdfff) {
        out += String.fromCharCode(code, low);
        end += 6;
        continue;
      }
    }
    out += String.fromCharCode(code);
  }
}

/** Python's StopIteration from the scanner: "Expecting value" at i. */
function expecting(s, i) {
  return new JSONDecodeError("Expecting value", s, i);
}

/** A number at i: [value, next index]. */
function scanNumber(s, i) {
  const n = s.length;
  const start = i;
  if (s[i] === "-") {
    i++;
    if (i >= n) throw expecting(s, start);
  }
  const c = s[i];
  if (c >= "1" && c <= "9") {
    i++;
    while (isDigit(s[i])) i++;
  } else if (c === "0") i++;
  else throw expecting(s, start);
  let float = false;
  if (i < n - 1 && s[i] === "." && isDigit(s[i + 1])) {
    float = true;
    i += 2;
    while (isDigit(s[i])) i++;
  }
  if (i < n - 1 && (s[i] === "e" || s[i] === "E")) {
    const e = i;
    i++;
    if (i < n - 1 && (s[i] === "-" || s[i] === "+")) i++;
    while (isDigit(s[i])) i++;
    if (isDigit(s[i - 1])) float = true;
    else i = e;
  }
  const text = s.slice(start, i);
  if (float) return [Number(text), i];
  const digits = text.length - (text[0] === "-" ? 1 : 0);
  if (digits > MAX_DIGITS) {
    throw new Error(`Exceeds the limit (${MAX_DIGITS} digits) for integer string conversion: value has ${digits} digits; `
      + "use sys.set_int_max_str_digits() to increase the limit");
  }
  return [BigInt(text), i];
}

/** A value that is not an array or object at i: [value, next index]. */
function scanScalar(s, i) {
  const n = s.length;
  const c = s[i];
  if (c === '"') return scanString(s, i + 1);
  if (c === "n" && i + 3 < n && s.startsWith("null", i)) return [null, i + 4];
  if (c === "t" && i + 3 < n && s.startsWith("true", i)) return [true, i + 4];
  if (c === "f" && i + 4 < n && s.startsWith("false", i)) return [false, i + 5];
  if (c === "N" && i + 2 < n && s.startsWith("NaN", i)) return [NaN, i + 3];
  if (c === "I" && i + 7 < n && s.startsWith("Infinity", i)) return [Infinity, i + 8];
  if (c === "-" && i + 8 < n && s.startsWith("-Infinity", i)) return [-Infinity, i + 9];
  return scanNumber(s, i);
}

/** An object key at i, then its ":" : [key, index of the value]. */
function scanKey(s, i) {
  if (i >= s.length || s[i] !== '"') throw new JSONDecodeError("Expecting property name enclosed in double quotes", s, i);
  const [key, j] = scanString(s, i + 1);
  const k = ws(s, j);
  if (k >= s.length || s[k] !== ":") throw new JSONDecodeError("Expecting ':' delimiter", s, k);
  return [key, ws(s, k + 1)];
}

/** One JSON value starting at i, without recursion: [value, next index]. */
function scan(s, i) {
  const n = s.length;
  const stack = [];
  let value;
  for (;;) {
    if (i >= n) throw expecting(s, i);
    const c = s[i];
    if (c === "[" || c === "{") {
      if (stack.length + 1 > MAX_DEPTH) {
        throw new RangeError(`maximum recursion depth exceeded while decoding a JSON ${c === "[" ? "array" : "object"} from a unicode string`);
      }
      const box = c === "[" ? [] : new Map();
      i = ws(s, i + 1);
      if (i < n && s[i] === (c === "[" ? "]" : "}")) {
        value = box;
        i++;
      } else {
        const top = { box, key: null };
        if (c === "{") [top.key, i] = scanKey(s, i);
        stack.push(top);
        continue;
      }
    } else {
      [value, i] = scanScalar(s, i);
    }
    for (;;) {
      if (!stack.length) return [value, i];
      const top = stack[stack.length - 1];
      const list = Array.isArray(top.box);
      if (list) top.box.push(value);
      else top.box.set(top.key, value);
      i = ws(s, i);
      if (i < n && s[i] === (list ? "]" : "}")) {
        value = top.box;
        stack.pop();
        i++;
        continue;
      }
      if (i >= n || s[i] !== ",") throw new JSONDecodeError("Expecting ',' delimiter", s, i);
      i = ws(s, i + 1);
      if (!list) [top.key, i] = scanKey(s, i);
      break;
    }
  }
}

/** Python json.loads of a text. */
function loads(s) {
  if (s.startsWith("﻿")) throw new JSONDecodeError("Unexpected UTF-8 BOM (decode using utf-8-sig)", s, 0);
  const [value, at] = scan(s, ws(s, 0));
  const end = ws(s, at);
  if (end !== s.length) throw new JSONDecodeError("Extra data", s, end);
  return value;
}

/** Python repr() of a float. */
function floatRepr(x) {
  if (Number.isNaN(x)) return "NaN";
  if (x === Infinity) return "Infinity";
  if (x === -Infinity) return "-Infinity";
  if (x === 0) return Object.is(x, -0) ? "-0.0" : "0.0";
  const [m, e] = x.toExponential().split("e");
  const exp = Number(e);
  const sign = m[0] === "-" ? "-" : "";
  const digits = m.replace("-", "").replace(".", "");
  if (exp < -4 || exp >= 16) {
    const mant = digits[0] + (digits.length > 1 ? "." + digits.slice(1) : "");
    return `${sign}${mant}e${exp < 0 ? "-" : "+"}${String(Math.abs(exp)).padStart(2, "0")}`;
  }
  if (exp < 0) return `${sign}0.${"0".repeat(-exp - 1)}${digits}`;
  const whole = digits.slice(0, exp + 1).padEnd(exp + 1, "0");
  return `${sign}${whole}.${digits.slice(exp + 1) || "0"}`;
}

const SHORT_ESC = { '"': '\\"', "\\": "\\\\", "\n": "\\n", "\r": "\\r", "\t": "\\t", "\b": "\\b", "\f": "\\f" };

/** A JSON string literal as Python writes it (ensureAscii: escape everything outside space..~). */
function quote(s, ensureAscii) {
  const rx = ensureAscii ? /[\\"]|[^ -~]/g : /[\x00-\x1f\\"]/g;
  return '"' + s.replace(rx, (c) => SHORT_ESC[c] || "\\u" + c.charCodeAt(0).toString(16).padStart(4, "0")) + '"';
}

/** Python json.dumps: BigInt and integral numbers of plain objects as int, Number as float when it came as one. */
function dumps(v, { ensureAscii = true, separators = [", ", ": "], intNumbers = false } = {}) {
  const [item, kv] = separators;
  const go = (x) => {
    if (x === null || x === undefined) return "null";
    if (x === true) return "true";
    if (x === false) return "false";
    if (typeof x === "bigint") return x.toString();
    if (typeof x === "number") return intNumbers && Number.isInteger(x) ? String(x) : floatRepr(x);
    if (typeof x === "string") return quote(x, ensureAscii);
    if (Array.isArray(x)) return "[" + x.map(go).join(item) + "]";
    const pairs = x instanceof Map ? Array.from(x.entries()) : Object.entries(x);
    return "{" + pairs.map(([k, y]) => quote(String(k), ensureAscii) + kv + go(y)).join(item) + "}";
  };
  return go(v);
}

module.exports = { loads, dumps, floatRepr, JSONDecodeError, MAX_DEPTH };
