"use strict";
// Python string behaviour: code point lengths and slices, whitespace split/strip, html.unescape.
const { WS } = require("./pyre");
const T = require("./tables.json");

const WS_RX = new RegExp(`[${WS}]+`);
const WS_SPLIT = new RegExp(`[${WS}]+`, "g");
const WS_COLLAPSE = new RegExp(`[${WS}]{2,}|[${WS.replace(" ", "")}]`, "g");
const SPACE_ONLY = new RegExp(`^[${WS}]+$`);

const SURROGATE = /[\ud800-\udbff]/;

/** len(): code points, not UTF-16 units. */
function cpLen(s) {
  if (!SURROGATE.test(s)) return s.length; // a native scan: no pairs, one unit per code point
  let n = s.length;
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    if (c >= 0xd800 && c <= 0xdbff && i + 1 < s.length) {
      const d = s.charCodeAt(i + 1);
      if (d >= 0xdc00 && d <= 0xdfff) { n--; i++; }
    }
  }
  return n;
}

/** The UTF-16 index reached after `count` code points from `at`. */
function cpAdvance(s, at, count) {
  let i = at;
  while (count > 0 && i < s.length) {
    const c = s.charCodeAt(i);
    if (c >= 0xd800 && c <= 0xdbff && i + 1 < s.length) {
      const d = s.charCodeAt(i + 1);
      if (d >= 0xdc00 && d <= 0xdfff) i++;
    }
    i++;
    count--;
  }
  return i;
}

/** s[at:at+count] in code points (at is a UTF-16 index). */
function cpSlice(s, count, at = 0) {
  if (at >= s.length || count <= 0) return "";
  const end = at + count;
  if (end >= s.length) return s.slice(at);
  const chunk = s.slice(at, end);
  if (!SURROGATE.test(chunk)) return chunk;
  return s.slice(at, cpAdvance(s, at, count));
}

/** str.split() with no argument. */
function split(s) {
  const parts = s.split(WS_SPLIT);
  if (parts.length && parts[0] === "") parts.shift();
  if (parts.length && parts[parts.length - 1] === "") parts.pop();
  return parts;
}

/** True for a UTF-16 unit in WS (Python's whitespace; all of it is in the BMP). */
function isWs(c) {
  if (c > 0x20 && c < 0x85) return false;
  if (c === 0x20) return true;
  if (c < 0x20) return (c >= 0x09 && c <= 0x0d) || c >= 0x1c;
  return c === 0x85 || c === 0xa0 || c === 0x1680 || (c >= 0x2000 && c <= 0x200a)
    || c === 0x2028 || c === 0x2029 || c === 0x202f || c === 0x205f || c === 0x3000;
}

/** str.strip() with no argument: index loops, linear even on long whitespace runs (a `\s+$` regex is quadratic). */
function strip(s) {
  let a = 0;
  let b = s.length;
  while (a < b && isWs(s.charCodeAt(a))) a++;
  while (b > a && isWs(s.charCodeAt(b - 1))) b--;
  return a === 0 && b === s.length ? s : s.slice(a, b);
}

/** str.rstrip(chars), linear. */
function rstripChars(s, chars) {
  let b = s.length;
  while (b > 0 && chars.includes(s[b - 1])) b--;
  return s.slice(0, b);
}

/** str.strip(chars). */
function stripChars(s, chars) {
  let a = 0;
  let b = s.length;
  while (a < b && chars.includes(s[a])) a++;
  while (b > a && chars.includes(s[b - 1])) b--;
  return s.slice(a, b);
}

/** str.isspace(). */
function isspace(s) {
  return s.length > 0 && SPACE_ONLY.test(s);
}

/** str.isascii(). */
function isascii(s) {
  return !/[^\x00-\x7f]/.test(s);
}

const HTML5 = Object.assign(Object.create(null), T.html5);
const NOSEMI = Object.create(null);
const NOSEMI_FIRST = new Uint8Array(128);
let MAX_NOSEMI = 0;
for (const [k, v] of Object.entries(T.html5)) {
  if (!k.endsWith(";")) {
    NOSEMI[k] = v;
    NOSEMI_FIRST[k.charCodeAt(0)] = 1;
    if (k.length > MAX_NOSEMI) MAX_NOSEMI = k.length;
  }
}
const INVALID_REFS = Object.assign(Object.create(null), T.invalid_charrefs);
const INVALID_POINTS = new Set(T.invalid_codepoints);

/** html.unescape with the HTML5 entity table of Python's standard library. */
function unescape(s) {
  let amp = s.indexOf("&");
  if (amp < 0) return s;
  const n = s.length;
  let out = "";
  let pos = 0;
  while (amp >= 0) {
    const i = amp + 1;
    if (i >= n) break;
    const c0 = s.charCodeAt(i);
    if (c0 === 35) {
      const c1 = i + 1 < n ? s.charCodeAt(i + 1) : 0;
      const hex = c1 === 120 || c1 === 88;
      let j = i + (hex ? 2 : 1);
      const dStart = j;
      if (hex) {
        while (j < n) {
          const ch = s.charCodeAt(j);
          if ((ch >= 48 && ch <= 57) || (ch >= 65 && ch <= 70) || (ch >= 97 && ch <= 102)) j++;
          else break;
        }
      } else {
        while (j < n) {
          const ch = s.charCodeAt(j);
          if (ch >= 48 && ch <= 57) j++;
          else break;
        }
      }
      if (j > dStart) {
        let start = dStart;
        const dEnd = j;
        if (j < n && s.charCodeAt(j) === 59) j++;
        while (start < dEnd - 1 && s.charCodeAt(start) === 48) start++;
        const num = dEnd - start > 12 ? Infinity : parseInt(s.slice(start, dEnd), hex ? 16 : 10);
        let rep = INVALID_REFS[num];
        if (rep === undefined) {
          if ((num >= 0xd800 && num <= 0xdfff) || num > 0x10ffff) rep = "\ufffd";
          else if (INVALID_POINTS.has(num)) rep = "";
          else rep = String.fromCodePoint(num);
        }
        out += s.slice(pos, amp) + rep;
        pos = j;
        amp = s.indexOf("&", pos);
        continue;
      }
      amp = s.indexOf("&", i);
      continue;
    }
    if ((c0 >= 65 && c0 <= 90) || (c0 >= 97 && c0 <= 122)) {
      let j = i + 1;
      const max = Math.min(n, i + 32);
      while (j < max) {
        const ch = s.charCodeAt(j);
        if (ch === 59 || ch === 32 || ch === 10 || ch === 9 || ch === 12 || ch === 60 || ch === 38 || ch === 35) break;
        j++;
      }
      if (j < n && s.charCodeAt(j) === 59) j++;
      const ref = s.slice(i, j);
      const hit = HTML5[ref];
      if (hit !== undefined) {
        out += s.slice(pos, amp) + hit;
        pos = j;
        amp = s.indexOf("&", pos);
        continue;
      }
      if (NOSEMI_FIRST[c0]) {
        const lim = Math.min(ref.length - 1, MAX_NOSEMI);
        let matched = false;
        for (let x = lim; x > 1; x--) {
          const v = NOSEMI[ref.slice(0, x)];
          if (v !== undefined) {
            out += s.slice(pos, amp) + v;
            pos = i + x;
            amp = s.indexOf("&", pos);
            matched = true;
            break;
          }
        }
        if (matched) continue;
      }
      amp = s.indexOf("&", j);
      continue;
    }
    amp = s.indexOf("&", i);
  }
  return pos === 0 ? s : out + s.slice(pos);
}

/** str.splitlines(). */
function splitlines(s) {
  const lines = s.split(/\r\n|[\n\r\x0b\f\x1c\x1d\x1e\x85\u2028\u2029]/u);
  if (lines.length && lines[lines.length - 1] === "") lines.pop();
  return lines;
}

module.exports = { cpLen, cpSlice, cpAdvance, split, strip, stripChars, rstripChars, isspace, isascii, isWs, unescape, splitlines, WS_RX, WS_COLLAPSE };
