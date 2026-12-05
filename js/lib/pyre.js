"use strict";
// Python `re` patterns rewritten for JavaScript, so a pattern matches the same text in both.
// Covers what falseok uses: \s \w \d \b \Z $ . on Unicode text, (?P<name>), {,n}, re.I with i/ı/İ.

// Python's str whitespace (str.isspace, str.split, re's \s).
const WS = "\\t\\n\\x0b\\f\\r\\x1c-\\x1f \\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000";
// Python's \w: alphanumeric (str.isalnum) or "_".
// Python's \w, \d and letters as explicit ranges from its own Unicode tables (classes.json): the JS engine's Unicode is
// newer, and a class must not grow with it.
const C = require("./classes.json");
const WORD = C.word;
const DIGIT = C.digit;
const LETTER = C.letter;
const BOUND = `(?:(?<=[${WORD}])(?![${WORD}])|(?<![${WORD}])(?=[${WORD}]))`;
const NBOUND = `(?:(?<=[${WORD}])(?=[${WORD}])|(?<![${WORD}])(?![${WORD}]))`;
const SYNTAX = "^$\\.*+?()[]{}|/-";
// re.I as Python means it: no JS "i" flag (its folding follows the engine's newer Unicode, and \w \b would need Node 23+
// modifiers to opt out). Every cased letter in a pattern becomes the class of its Python partners (classes.json "fold").
const FOLD = C.fold;
const FOLDKEYS = Object.keys(FOLD);

/** A class "[...]" of exactly these characters. */
function setOf(chars) {
  return "[" + [...chars].map((ch) => `\\u{${ch.codePointAt(0).toString(16)}}`).join("") + "]";
}

/** The class of a character's re.I partners, or null when it has none (or when not matching case-insensitively). */
function partners(ch, icase) {
  return icase && FOLD[ch] ? setOf(FOLD[ch]) : null;
}

/** Translate a Python pattern (flags: string of "i", "s") into a JavaScript RegExp source. */
function translate(src, flags) {
  const icase = flags.includes("i");
  const dotall = flags.includes("s");
  let out = "";
  let i = 0;
  const n = src.length;
  while (i < n) {
    const c = src[i];
    if (c === "\\") {
      const d = src[i + 1];
      i += 2;
      if (d === "s") out += `[${WS}]`;
      else if (d === "S") out += `[^${WS}]`;
      else if (d === "w") out += `[${WORD}]`;
      else if (d === "W") out += `[^${WORD}]`;
      else if (d === "d") out += `[${DIGIT}]`;
      else if (d === "D") out += `[^${DIGIT}]`;
      else if (d === "b") out += BOUND;
      else if (d === "B") out += NBOUND;
      else if (d === "Z") out += "$";
      else if (d === "A") out += "^";
      else if (d === "x") { out += code(src.substr(i, 2), icase); i += 2; }
      else if (d === "u") { out += code(src.substr(i, 4), icase); i += 4; }
      else if (d === "U") { out += code(src.substr(i, 8), icase); i += 8; }
      else if (/[0-9]/.test(d)) out += "\\" + d;
      else if ("tnrfv".includes(d)) out += "\\" + d;
      else if (/[A-Za-z]/.test(d)) throw new Error("unsupported escape \\" + d);
      else out += lit(d, icase);
      continue;
    }
    if (c === "[") {
      const r = klass(src, i, icase);
      out += r[0];
      i = r[1];
      continue;
    }
    if (c === "(" && src.startsWith("(?P<", i)) { out += "(?<"; i += 4; continue; }
    if (c === "(" && src.startsWith("(?P=", i)) {
      const e = src.indexOf(")", i);
      out += "\\k<" + src.slice(i + 4, e) + ">";
      i = e + 1;
      continue;
    }
    if (c === "(" && src.startsWith("(?>", i)) throw new Error("atomic group");
    if (c === "$") { out += "(?=\\n?$)"; i++; continue; }
    if (c === ".") { out += dotall ? "[^]" : "[^\\n]"; i++; continue; }
    if (c === "{") {
      const m = /^\{(\d*)(?:(,)(\d*))?\}/.exec(src.slice(i));
      if (m && (m[1] || m[3]) && !(m[1] === "" && !m[2])) {
        out += `{${m[1] || "0"}${m[2] ? "," + m[3] : ""}}`;
        i += m[0].length;
      } else { out += "\\{"; i++; }
      continue;
    }
    if (c === "}") { out += "\\}"; i++; continue; }
    const ch = String.fromCodePoint(src.codePointAt(i));
    out += partners(ch, icase) || ch;
    i += ch.length;
  }
  return out;
}

/** A \\x, \\u or \\U escape given its hex digits: the character, with its re.I partners when matching case-insensitively. */
function code(hex, icase) {
  const ch = String.fromCodePoint(parseInt(hex, 16));
  return partners(ch, icase) || `\\u{${parseInt(hex, 16).toString(16)}}`;
}

/** A literal punctuation character, escaped when JavaScript needs it. */
function lit(d, icase) {
  if (d === "-") return "-";
  if (SYNTAX.includes(d)) return "\\" + d;
  return partners(d, icase) || d;
}

/** Translate one character class starting at src[i] ("["); returns [js, next index]. */
function klass(src, i, icase) {
  let out = "[";
  i++;
  if (src[i] === "^") { out += "^"; i++; }
  let first = true;
  let items = 0;
  const spans = []; // [from, to] code points written so far, for the re.I partners added at the end
  let open = false; // the last "-" was a range operator: the next item is its end
  const take = (cp) => {
    if (open) { spans[spans.length - 1][1] = cp; open = false; } else spans.push([cp, cp]);
  };
  while (i < src.length) {
    let c = src[i];
    if (c === "]" && !first) { i++; break; }
    first = false;
    if (c === "\\") {
      const d = src[i + 1];
      i += 2;
      if (d === "s") out += WS;
      else if (d === "w") out += WORD;
      else if (d === "d") out += DIGIT;
      else if (d === "x" || d === "u") {
        const len = d === "x" ? 2 : 4;
        out += "\\" + d + src.substr(i, len);
        take(parseInt(src.substr(i, len), 16));
        i += len;
      }
      else if (d === "b") out += "\\x08";
      else if ("tnrfv".includes(d)) out += "\\" + d;
      else if (/[A-Za-z0-9]/.test(d)) throw new Error("unsupported class escape \\" + d);
      else out += SYNTAX.includes(d) ? "\\" + d : d;
      items++;
      continue;
    }
    if (c === "-" && items > 0 && src[i + 1] !== "]") {
      out += "-";
      open = spans.length > 0;
      i++;
      continue;
    }
    c = String.fromCodePoint(src.codePointAt(i));
    take(c.codePointAt(0));
    if (c === "[" || c === "/" || c === "{" || c === "}" || c === "(" || c === ")" || c === "|") out += "\\" + c;
    else out += c;
    items++;
    i += c.length;
  }
  if (icase) {
    let extra = "";
    for (const [lo, hi] of spans) {
      if (lo === hi) { const f = FOLD[String.fromCodePoint(lo)]; if (f) extra += f; continue; }
      for (const k of FOLDKEYS) { const cp = k.codePointAt(0); if (cp >= lo && cp <= hi) extra += FOLD[k]; }
    }
    for (const ch of new Set(extra)) out += `\\u{${ch.codePointAt(0).toString(16)}}`;
  }
  return [out + "]", i];
}

const cache = new Map();

/** A compiled RegExp for a Python pattern; flags "i"/"s" as in re.I/re.S, plus JS "g" or "y". */
function rx(pattern, flags = "", js = "g") {
  const key = flags + "\u0000" + js + "\u0000" + pattern;
  let r = cache.get(key);
  if (!r) {
    r = new RegExp(translate(pattern, flags), "u" + js);
    cache.set(key, r);
  }
  return r;
}

/** Python re.escape. */
function escape(s) {
  return s.replace(/[()[\]{}?*+\-|^$\\.&~# \t\n\r\x0b\f]/g, "\\$&");
}

module.exports = { translate, rx, escape, WS, WORD, DIGIT, LETTER };
