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
const BOUND_AFTER_W = `(?![${WORD}])`;
const BOUND_BEFORE_W = `(?<![${WORD}])`;
const NBOUND = `(?:(?<=[${WORD}])(?=[${WORD}])|(?<![${WORD}])(?![${WORD}]))`;
const SYNTAX = "^$\\.*+?()[]{}|/-";
// re.I as Python means it: no JS "i" flag (its folding follows the engine's newer Unicode, and \w \b would need Node 23+
// modifiers to opt out). Every cased letter in a pattern becomes the class of its Python partners (classes.json "fold").
const FOLD = C.fold;
const FOLDKEYS = Object.keys(FOLD);
// re.A (inline (?a)): \s \w \d \b and re.I folding on ASCII only.
const WS_ASCII = "\\t\\n\\x0b\\f\\r ";
const WORD_ASCII = "0-9A-Z_a-z";
const DIGIT_ASCII = "0-9";
const BOUNDS = { bound: BOUND, after: BOUND_AFTER_W, before: BOUND_BEFORE_W, not: NBOUND };
const BOUNDS_ASCII = {
  bound: `(?:(?<=[${WORD_ASCII}])(?![${WORD_ASCII}])|(?<![${WORD_ASCII}])(?=[${WORD_ASCII}]))`,
  after: `(?![${WORD_ASCII}])`,
  before: `(?<![${WORD_ASCII}])`,
  not: `(?:(?<=[${WORD_ASCII}])(?=[${WORD_ASCII}])|(?<![${WORD_ASCII}])(?![${WORD_ASCII}]))`,
};
const VERBOSE_WS = " \t\n\r\x0b\f"; // what re.X skips outside a class

/** A RangeError for Python syntax that JavaScript (Node 18) cannot match the same way; marked `unsupported`. */
function unsupported(what) {
  const e = new RangeError(`${what} cannot be matched in JavaScript`);
  e.unsupported = true;
  return e;
}

/** Flags after an inline group's letters: on (aimsux) and off (imsx), checked as Python checks them. */
function inlineFlags(mode, on, off, scoped) {
  if (on.includes("L") || off.includes("L")) throw new Error("bad inline flags: cannot use 'L' flag with a str pattern");
  if (/[^aimsux]/.test(on) || /[^aimsux]/.test(off)) throw new Error("unknown flag");
  if (/[au]/.test(off)) throw new Error("bad inline flags: cannot turn off flags 'a', 'u' and 'L'");
  if (on.includes("a") && on.includes("u")) throw new Error("bad inline flags: flags 'a', 'u' and 'L' are incompatible");
  if ([...on].some((x) => off.includes(x))) throw new Error("bad inline flags: flag turned on and off");
  if (!scoped && off) throw new Error("missing :");
  const next = { ...mode };
  for (const x of on) next[x] = true;
  for (const x of off) next[x] = false;
  if (on.includes("u")) next.a = false;
  return next;
}

function isAsciiWord(c) {
  return c !== undefined && ((c >= "a" && c <= "z") || (c >= "A" && c <= "Z") || (c >= "0" && c <= "9") || c === "_");
}

function isOptionalAfter(src, pos) {
  const q = src[pos];
  return q === "?" || q === "*" || (q === "{" && /^\{0(?=[,}])/.test(src.slice(pos)));
}

/** A class "[...]" of exactly these characters. */
function setOf(chars) {
  return "[" + [...chars].map((ch) => `\\u{${ch.codePointAt(0).toString(16)}}`).join("") + "]";
}

/** The class of a character's re.I partners, or null when it has none (or when not matching case-insensitively). */
function partners(ch, icase, ascii = false) {
  if (icase && ascii) return /^[A-Za-z]$/.test(ch) ? setOf(ch.toUpperCase() + ch.toLowerCase()) : null;
  return icase && FOLD[ch] ? setOf(FOLD[ch]) : null;
}

/**
 * Translate a Python pattern (flags: string of "i", "s") into a JavaScript RegExp source. Inline flags as Python reads
 * them: (?aimsux) at the very start, scoped (?i:...) / (?-i:...), comments (?#...). Atomic groups, possessive
 * quantifiers, conditional groups and \N{...} throw a RangeError marked `unsupported`.
 */
function translate(src, flags) {
  let mode = { i: flags.includes("i"), s: flags.includes("s"), m: false, x: false, a: false };
  const stack = []; // the mode to restore at each open group's ")"
  let out = "";
  let i = 0;
  let prevWord = false;
  let openedAt = -1; // out's length right after a group was opened (re.X: "( ?" must not become "(?")
  const n = src.length;
  while (i < n) {
    const c = src[i];
    const icase = mode.i;
    const ascii = mode.a;
    const S = ascii ? WS_ASCII : WS;
    const W = ascii ? WORD_ASCII : WORD;
    const D = ascii ? DIGIT_ASCII : DIGIT;
    const B = ascii ? BOUNDS_ASCII : BOUNDS;
    if (mode.x && VERBOSE_WS.includes(c)) { i++; prevWord = false; continue; }
    if (mode.x && c === "#") {
      const e = src.indexOf("\n", i);
      i = e < 0 ? n : e + 1;
      prevWord = false;
      continue;
    }
    if (c === "\\") {
      const d = src[i + 1];
      i += 2;
      if (d === "s") { out += `[${S}]`; prevWord = false; }
      else if (d === "S") { out += `[^${S}]`; prevWord = false; }
      else if (d === "w") { out += `[${W}]`; prevWord = !isOptionalAfter(src, i); }
      else if (d === "W") { out += `[^${W}]`; prevWord = false; }
      else if (d === "d") { out += `[${D}]`; prevWord = !isOptionalAfter(src, i); }
      else if (d === "D") { out += `[^${D}]`; prevWord = false; }
      else if (d === "b") {
        if (prevWord) out += B.after;
        else if (!mode.x && i < n && isAsciiWord(src[i]) && !isOptionalAfter(src, i + 1)
          && !src.startsWith("(?#", i + 1)) out += B.before;
        else out += B.bound;
        prevWord = false;
      }
      else if (d === "B") { out += B.not; prevWord = false; }
      else if (d === "Z") { out += "$"; prevWord = false; }
      else if (d === "A") { out += "^"; prevWord = false; }
      else if (d === "x") { out += code(src.substr(i, 2), icase, ascii); i += 2; prevWord = false; }
      else if (d === "u") { out += code(src.substr(i, 4), icase, ascii); i += 4; prevWord = false; }
      else if (d === "U") { out += code(src.substr(i, 8), icase, ascii); i += 8; prevWord = false; }
      else if (/[0-9]/.test(d)) { out += "\\" + d; prevWord = false; }
      else if ("tnrfv".includes(d)) { out += "\\" + d; prevWord = false; }
      else if (d === "N" && src[i] === "{") throw unsupported("named characters \\N{...}");
      else if (/[A-Za-z]/.test(d)) throw new Error("unsupported escape \\" + d);
      else { out += lit(d, icase, ascii); prevWord = false; }
      continue;
    }
    if (c === "[") {
      const r = klass(src, i, icase, ascii);
      out += r[0];
      i = r[1];
      prevWord = false;
      continue;
    }
    if (c === "(" && src.startsWith("(?#", i)) { // a comment: up to the first ")" that is not escaped
      let j = i + 3;
      while (j < n && src[j] !== ")") j += src[j] === "\\" ? 2 : 1;
      if (j >= n) throw new Error("missing ), unterminated comment");
      i = j + 1;
      prevWord = false;
      continue;
    }
    if (c === "(" && src[i + 1] === "?" && /^[A-OQ-Za-z-]/.test(src[i + 2] || "")) { // inline flags ((?P is a name)
      const m = /^\(\?([A-Za-z]*)(?:(-)([A-Za-z]*))?([:)])/.exec(src.slice(i, i + 40));
      if (!m || (m[2] && !m[3])) throw new Error("missing -, : or )");
      if (m[4] === ")") {
        if (out !== "" || stack.length) throw new Error("global flags not at the start of the expression");
        mode = inlineFlags(mode, m[1], m[3] || "", false);
      } else {
        stack.push(mode);
        mode = inlineFlags(mode, m[1], m[3] || "", true);
        out += "(?:";
        openedAt = out.length;
      }
      i += m[0].length;
      prevWord = false;
      continue;
    }
    if (c === "(" && src.startsWith("(?P<", i)) {
      stack.push(mode);
      out += "(?<";
      i += 4;
      prevWord = false;
      continue;
    }
    if (c === "(" && src.startsWith("(?P=", i)) {
      const e = src.indexOf(")", i);
      if (e < 0) throw new Error("missing ), unterminated name"); // else the loop would start over at 0, forever
      out += "\\k<" + src.slice(i + 4, e) + ">";
      i = e + 1;
      prevWord = false;
      continue;
    }
    if (c === "(" && src.startsWith("(?>", i)) throw unsupported("atomic groups (?>...)");
    if (c === "(" && src.startsWith("(?(", i)) throw unsupported("conditional groups (?(...)...)");
    if (c === "(") { stack.push(mode); out += "("; i++; openedAt = out.length; prevWord = false; continue; }
    if (c === ")") { if (stack.length) mode = stack.pop(); out += ")"; i++; prevWord = false; continue; }
    if (c === "^" && mode.m) { out += "(?<![^\\n])"; i++; prevWord = false; continue; }
    if (c === "$") { out += mode.m ? "(?![^\\n])" : "(?=\\n?$)"; i++; prevWord = false; continue; }
    if (c === ".") { out += mode.s ? "[^]" : "[^\\n]"; i++; prevWord = false; continue; }
    if (c === "{") {
      const m = /^\{(\d*)(?:(,)(\d*))?\}/.exec(src.slice(i));
      if (m && (m[1] || m[3]) && !(m[1] === "" && !m[2])) {
        out += `{${m[1] || "0"}${m[2] ? "," + m[3] : ""}}`;
        i += m[0].length;
        if (src[i] === "+") throw unsupported("possessive quantifiers (a++, a*+, a?+, a{m,n}+)");
      } else { out += "\\{"; i++; }
      prevWord = false;
      continue;
    }
    if (c === "}") { out += "\\}"; i++; prevWord = false; continue; }
    if (c === "]") { out += "\\]"; i++; prevWord = false; continue; } // a lone "]" is a literal in Python
    if ((c === "*" || c === "+" || c === "?") && src[i + 1] === "+") {
      throw unsupported("possessive quantifiers (a++, a*+, a?+, a{m,n}+)");
    }
    if ((c === "*" || c === "+" || c === "?") && out.length === openedAt && src[i - 1] !== "(") {
      throw new Error("nothing to repeat"); // re.X: "( ?" is a group opened, then a repeat of nothing
    }
    const ch = String.fromCodePoint(src.codePointAt(i));
    out += partners(ch, icase, ascii) || ch;
    i += ch.length;
    prevWord = isAsciiWord(ch) && !isOptionalAfter(src, i);
  }
  return out;
}

/** A \\x, \\u or \\U escape given its hex digits: the character, with its re.I partners when matching case-insensitively. */
function code(hex, icase, ascii = false) {
  const ch = String.fromCodePoint(parseInt(hex, 16));
  return partners(ch, icase, ascii) || `\\u{${parseInt(hex, 16).toString(16)}}`;
}

/** A literal punctuation character, escaped when JavaScript needs it. */
function lit(d, icase, ascii = false) {
  if (d === "-") return "-";
  if (SYNTAX.includes(d)) return "\\" + d;
  return partners(d, icase, ascii) || d;
}

/** Translate one character class starting at src[i] ("["); returns [js, next index]. */
function klass(src, i, icase, ascii = false) {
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
  let set = false; // the last item was \s, \w or \d: it cannot start a range
  let dash = false; // the last item was a range's "-": a set cannot end it
  while (i < src.length) {
    let c = src[i];
    if (c === "]" && !first) { i++; break; }
    first = false;
    if (c === "\\") {
      const d = src[i + 1];
      i += 2;
      if (dash && (d === "s" || d === "w" || d === "d")) throw new Error(`bad character range -\\${d}`);
      set = d === "s" || d === "w" || d === "d";
      dash = false;
      if (d === "s") out += ascii ? WS_ASCII : WS;
      else if (d === "w") out += ascii ? WORD_ASCII : WORD;
      else if (d === "d") out += ascii ? DIGIT_ASCII : DIGIT;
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
      if (set) throw new Error(`bad character range \\${src[i - 1]}-`);
      out += "-";
      open = spans.length > 0;
      dash = true;
      i++;
      continue;
    }
    set = false;
    dash = false;
    c = String.fromCodePoint(src.codePointAt(i));
    take(c.codePointAt(0));
    if (c === "[" || c === "]" || c === "/" || c === "{" || c === "}" || c === "(" || c === ")" || c === "|") out += "\\" + c;
    else out += c;
    items++;
    i += c.length;
  }
  if (icase && ascii) { // re.A: only the ASCII letters fold
    let extra = "";
    for (const [lo, hi] of spans) {
      for (let cp = Math.max(lo, 65); cp <= Math.min(hi, 122); cp++) {
        const ch = String.fromCharCode(cp);
        if (/[A-Za-z]/.test(ch)) extra += ch === ch.toLowerCase() ? ch.toUpperCase() : ch.toLowerCase();
      }
    }
    for (const ch of new Set(extra)) out += `\\u{${ch.codePointAt(0).toString(16)}}`;
  } else if (icase) {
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
    // Expanded character classes cannot make a captured string case insensitive.
    // Use native folding for globally insensitive backreferences only.
    const fold = /\\[1-9]/.test(pattern) && (flags.includes("i") || /^\(\?[imsux]*i[imsux]*\)/.test(pattern))
      && !/\(\?[imsux]*-[imsux]*i/.test(pattern);
    r = new RegExp(translate(pattern, flags), (fold ? "iu" : "u") + js);
    cache.set(key, r);
  }
  return r;
}

/** Python re.escape. */
function escape(s) {
  return s.replace(/[()[\]{}?*+\-|^$\\.&~# \t\n\r\x0b\f]/g, "\\$&");
}

function escLitStr(s) {
  let out = "";
  for (let i = 0; i < s.length; i++) {
    const c = s[i];
    out += SYNTAX.includes(c) ? "\\" + c : c;
  }
  return out;
}

function lowPartners(ch) {
  const f = FOLD[ch];
  if (!f) return escLitStr(ch.toLowerCase());
  const lows = new Set();
  for (const c of f) lows.add(c.toLowerCase());
  if (lows.size === 1) return escLitStr([...lows][0]);
  let hasMulti = false;
  for (const l of lows) if (l.length > 1) hasMulti = true;
  if (hasMulti) return "(?:" + [...lows].map(escLitStr).join("|") + ")";
  return "[" + [...lows].map((l) => (l === "]" || l === "\\" || l === "-" || l === "^" || l === "/" ? "\\" + l : l)).join("") + "]";
}

const lowCache = new Map();

/**
 * A fast, sound superset RegExp to test against `haystack.toLowerCase()` for re.I patterns with \b/\B/\w/\W.
 * Guaranteed: if `rx(pattern, flags)` matches `s`, then `lowPrefilter(pattern, flags)` matches `s.toLowerCase()`.
 * Returns null if no pre-filter is needed or the pattern uses constructs not widened here.
 */
function lowPrefilter(src, flags = "i") {
  if (!flags.includes("i") || !/\\[bBwW]/.test(src)) return null;
  const key = flags + "\u0000" + src;
  if (lowCache.has(key)) return lowCache.get(key);
  let res = null;
  if (!/[\ud800-\udfff]/.test(src)) {
    const dotall = flags.includes("s");
    let out = "";
    let i = 0;
    let ok = true;
    const n = src.length;
    while (i < n && ok) {
      const c = src[i];
      if (c === "\\") {
        const d = src[i + 1];
        i += 2;
        if (d === "b" || d === "B") { /* drop zero-width boundary -> sound superset */ }
        else if (d === "s") out += `[${WS}]`;
        else if (d === "S") out += `[^${WS}]`;
        else if (d === "w") out += "[0-9a-z_\\x80-\\uffff]";
        else if (d === "W") out += "[^0-9a-z_]";
        else if (d === "d") out += "[0-9\\x80-\\uffff]";
        else if (d === "D") out += "[^0-9]";
        else if (d === "Z") out += "$";
        else if (d === "A") out += "^";
        else if (d === "x") { out += lowPartners(String.fromCharCode(parseInt(src.substr(i, 2), 16))); i += 2; }
        else if (d === "u") { out += lowPartners(String.fromCharCode(parseInt(src.substr(i, 4), 16))); i += 4; }
        else if (d === "U" || /[0-9]/.test(d)) ok = false;
        else if ("tnrfv".includes(d)) out += "\\" + d;
        else if (/[A-Za-z]/.test(d)) ok = false;
        else out += lowPartners(d);
        continue;
      }
      if (c === "[") {
        let cls = "[";
        let neg = false;
        i++;
        if (src[i] === "^") { cls += "^"; neg = true; i++; }
        let first = true;
        const extra = [];
        while (i < n && ok) {
          const ch = src[i];
          if (ch === "]" && !first) { i++; break; }
          first = false;
          if (ch === "\\") {
            const d = src[i + 1];
            i += 2;
            if (d === "s") cls += WS;
            else if (d === "w") { if (neg) ok = false; else cls += "0-9a-z_\\x80-\\uffff"; }
            else if (d === "d") { if (neg) ok = false; else cls += "0-9\\x80-\\uffff"; }
            else if (d === "x" || d === "u") {
              const len = d === "x" ? 2 : 4;
              const ch2 = String.fromCharCode(parseInt(src.substr(i, len), 16));
              if (neg) {
                if (FOLD[ch2]) ok = false;
                else cls += "\\" + d + src.substr(i, len);
              } else {
                const f = FOLD[ch2];
                if (f) {
                  for (const p of f) {
                    const lp = p.toLowerCase();
                    if (lp.length > 1) extra.push(lp);
                    else cls += lp === "]" || lp === "\\" || lp === "-" || lp === "^" || lp === "/" ? "\\" + lp : lp;
                  }
                } else cls += "\\" + d + src.substr(i, len);
              }
              i += len;
            }
            else if (d === "b") cls += "\\x08";
            else if ("tnrfv".includes(d)) cls += "\\" + d;
            else if (/[A-Za-z0-9]/.test(d)) ok = false;
            else cls += "\\" + d;
            continue;
          }
          if (ch === "-" && !first && src[i + 1] !== "]") { ok = false; break; }
          if (neg) {
            if (FOLD[ch]) { ok = false; break; }
            cls += ch === "/" ? "\\/" : ch;
          } else {
            const f = FOLD[ch];
            if (f) {
              for (const p of f) {
                const lp = p.toLowerCase();
                if (lp.length > 1) extra.push(lp);
                else cls += lp === "]" || lp === "\\" || lp === "-" || lp === "^" || lp === "/" ? "\\" + lp : lp;
              }
            } else cls += ch === "/" ? "\\/" : ch.toLowerCase();
          }
          i++;
        }
        cls += "]";
        if (extra.length) {
          const uniq = [...new Set(extra)];
          out += `(?:${cls}|${uniq.map(escLitStr).join("|")})`;
        } else out += cls;
        continue;
      }
      if (c === "(" && src[i + 1] === "?") {
        if (src.startsWith("(?:", i)) { out += "(?:"; i += 3; continue; }
        if (src.startsWith("(?P<", i)) {
          const end = src.indexOf(">", i);
          if (end < 0) { ok = false; break; }
          out += "(?:";
          i = end + 1;
          continue;
        }
        if (src.startsWith("(?<=", i)) {
          const end = src.indexOf(")", i);
          if (end < 0 || src.slice(i + 4, end).includes("(")) { ok = false; break; }
          i = end + 1;
          continue;
        }
        ok = false;
        break;
      }
      if (c === "$") { out += "(?=\\n?$)"; i++; continue; }
      if (c === ".") { out += dotall ? "[\\s\\S]" : "[^\\n]"; i++; continue; }
      if (c === "{") {
        const m = /^\{(\d*)(?:(,)(\d*))?\}/.exec(src.slice(i));
        if (m && (m[1] || m[3]) && !(m[1] === "" && !m[2])) {
          const lo = m[1] ? Number(m[1]) : 0;
          if (m[2]) {
            const hi = m[3] ? String(Number(m[3]) * 2) : "";
            out += `{${lo},${hi}}`;
          } else out += `{${lo},${lo * 2}}`;
          i += m[0].length;
        } else { out += "\\{"; i++; }
        continue;
      }
      if (c === "(" || c === ")" || c === "|" || c === "*" || c === "+" || c === "?" || c === "^") {
        out += c;
        i++;
        continue;
      }
      out += lowPartners(c);
      i++;
    }
    if (ok) {
      if (out.includes("[^0-9a-z_]*") && out.includes("[0-9a-z_\\x80-\\uffff")) {
        out = out.replace(/\^\[\^0-9a-z_\]\*/g, "");
      }
      try {
        res = new RegExp(out);
      } catch (e) {
        res = null;
      }
    }
  }
  lowCache.set(key, res);
  return res;
}

module.exports = { translate, rx, escape, lowPrefilter, WS, WORD, DIGIT, LETTER };
