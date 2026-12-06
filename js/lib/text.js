"use strict";
// Python string behaviour: code point lengths and slices, whitespace split/strip, html.unescape.
const { WS } = require("./pyre");
const T = require("./tables.json");

const WS_RX = new RegExp(`[${WS}]+`, "u");
const WS_SPLIT = new RegExp(`[${WS}]+`, "gu");
const SPACE_ONLY = new RegExp(`^[${WS}]+$`, "u");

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
  return (c >= 0x09 && c <= 0x0d) || (c >= 0x1c && c <= 0x20) || c === 0x85 || c === 0xa0 || c === 0x1680
    || (c >= 0x2000 && c <= 0x200a) || c === 0x2028 || c === 0x2029 || c === 0x202f || c === 0x205f || c === 0x3000;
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

const CHARREF = /&(#[0-9]+;?|#[xX][0-9a-fA-F]+;?|[^\t\n\f <&#;]{1,32};?)/gu;
const INVALID_POINTS = new Set(T.invalid_codepoints);

/** html.unescape with the HTML5 entity table of Python's standard library. */
function unescape(s) {
  if (!s.includes("&")) return s;
  return s.replace(CHARREF, (_, ref) => {
    if (ref[0] === "#") {
      const hex = ref[1] === "x" || ref[1] === "X";
      const digits = ref.slice(hex ? 2 : 1).replace(/;$/, "").replace(/^0+(?=.)/, "");
      const num = digits.length > 12 ? Infinity : parseInt(digits, hex ? 16 : 10);
      if (Object.prototype.hasOwnProperty.call(T.invalid_charrefs, String(num))) return T.invalid_charrefs[String(num)];
      if ((num >= 0xd800 && num <= 0xdfff) || num > 0x10ffff) return "�";
      if (INVALID_POINTS.has(num)) return "";
      return String.fromCodePoint(num);
    }
    if (Object.prototype.hasOwnProperty.call(T.html5, ref)) return T.html5[ref];
    const cps = Array.from(ref);
    for (let x = cps.length - 1; x > 1; x--) {
      const head = cps.slice(0, x).join("");
      if (Object.prototype.hasOwnProperty.call(T.html5, head)) return T.html5[head] + cps.slice(x).join("");
    }
    return "&" + ref;
  });
}

/** str.splitlines(). */
function splitlines(s) {
  const lines = s.split(/\r\n|[\n\r\x0b\f\x1c\x1d\x1e\x85\u2028\u2029]/u);
  if (lines.length && lines[lines.length - 1] === "") lines.pop();
  return lines;
}

module.exports = { cpLen, cpSlice, cpAdvance, split, strip, stripChars, rstripChars, isspace, isascii, unescape, splitlines, WS_RX };
