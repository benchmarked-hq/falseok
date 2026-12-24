"use strict";
// Page check: is this "200 OK" page real content, or a block page in disguise? (port of the Python falseok.page)
const zlib = require("zlib");
const { rx, escape, lowPrefilter } = require("./pyre");
const { cpLen, cpSlice, split, strip, stripChars, rstripChars, isspace, isascii, isWs, unescape, splitlines, WS_COLLAPSE } = require("./text");
const { decode } = require("./decode");
const { urlsplit, urljoin, unquote, parseQsl, hostname } = require("./url");

const PRIORITY = ["challenge", "captcha", "rate_limited", "login_wall", "consent_wall", "soft_block", "soft_404", "empty_shell"];
const VERDICTS = ["ok", "not_html", "invalid_payload", ...PRIORITY, "http_error", "missing_content",
  "wrong_page", "wrong_rows", "missing_rows"]; // the last three only from checkAnswer (answer.js)
const DEFAULT_MAX_TEXT = 3000;
// Title rules read only the first TITLE_SCAN characters (code points) of the title; the result's title stays whole.
const TITLE_SCAN = 10000;
const SHELL_TEXT = 300;
const SHELL_SCRIPTS = 20;
const SHELL_FRAME_TEXT = 120;
const SHELL_MARKUP = 60000;
const LOGIN_SIDE_TEXT = 800;
const MAIN_PAGE_TEXT = 3000;
const SIDE_TEXT = 600;
const FRAME_ONLY_TEXT = 25;
const TEMPLATE_LEFT_TEXT = 500; // unfilled {{placeholders}}: under this much text once they are taken out
const SURE_EMPTY_TEXT = 40;
const SURE_TEXT = 1000;
const SURE_PARAGRAPHS = 3;
const SURE_PARAGRAPH_TEXT = 120;
// A long explanation of a server failure can itself have paragraphs.
const SERVER_ERROR = rx(String.raw`^(?:http )?5\d\d(?:$|\s*[-:|])|\b(?:error|service (?:temporarily )?unavailable|bad gateway|gateway time[ -]?out|under maintenance|access denied|forbidden)\b`, "i", "");
const VENDOR_PAGE_TEXT = 50;
const HEAVY_RATIO = 30;
const HEAVY_SCRIPTS = 20;
const HEAVY_TEXT = 6000;
const FRAME_SCRIPTS = 4;
const PATH_WORD = 4;
const PATH_WORD_PREFIX = 5;
const LATIN_SHARE = 0.5;
const PATH_TITLE_THIRDS = 1;
const PATH_TEXT_THIRDS = 2;
const RESULT_COUNT_GAP = 40;

/** Tag names as [sS][cC]... (the Python patterns are written this way too). */
function anycase(names) {
  return names.replace(/(?<!\\)[a-z]/g, (c) => `[${c}${c.toUpperCase()}]`);
}

/** A tag's attributes up to its ">"; quotes count only after "=". */
function attrs(name) {
  return String.raw`[^>=]*(?:=[\t\n\r\f ]*(?=(?P<${name}>"[^"]*"|'[^']*'|))(?P=${name})[^>=]*)*`;
}
// When followed immediately by (?:>|$), attrs can never fail and never backtracks, so no atomic backreference is needed.
const ATTRS_END = String.raw`[^>=]*(?:=[\t\n\r\f ]*(?:"[^"]*"|'[^']*'|)[^>=]*)*`;

const NOT_FOUND_WORDS = new Set(["not-found-short", "not-found-text", "not-found-heading", "not-found-title", "not-found-title-long"]);
const INPUT_NAME = rx(String.raw`\bname[\t\n\r\f ]*=[\t\n\r\f ]*["']?([\w-]+)`, "i", "");
const INPUT_VALUE = rx(String.raw`\bvalue[\t\n\r\f ]*=[\t\n\r\f ]*(["'])(.*?)\1`, "is", "");
const WAY_ON = rx(String.raw`<(?:img|a[\t\n\r\f ][^>]*href)\b`, "i", "");

const SVG_WS = require("./pyre").WS;
const SVG_OPEN = new RegExp(`<[sS][vV][gG](?=[${SVG_WS}/>])`, "g");
const SVG_STOP = new RegExp(`<(?:\\/[sS][vV][gG]|(?:${anycase("body|main|article|section|p|div|h1|h2|h3|ul|table|footer")})(?=[${SVG_WS}/>]))`, "g");
const BLOCK_PREFIX = `</?(?:${anycase(
  String.raw`d(?:iv|d|t|l|etails|ialog)|l(?:i|abel|egend)|p(?:re)?|t(?:d|r|h(?:ead)?|able|body|itle|foot|extarea)|i(?:mg|nput)`
  + String.raw`|h(?:[1-6]|eader|r|tml)|b(?:r|utton|ody|lockquote)|ul|s(?:ection|elect|ummary)|f(?:ooter|orm|ig(?:ure|caption)`
  + String.raw`|ieldset)|a(?:rticle|side|ddress)|nav|o(?:ption|l)|main`)})`;
const BLOCK_TAG = new RegExp(`${BLOCK_PREFIX}(?:>|[\\t\\n\\r\\f /]${ATTRS_END}(?:>|$))`, "g");
const BLOCK_TEST = new RegExp(`${BLOCK_PREFIX}(?:>|[\\t\\n\\r\\f /])`);
const ANY_TAG = new RegExp(`<(?:/?[a-zA-Z]|[!?])${ATTRS_END}(?:>|$)|</(?![a-zA-Z])[^>]*(?:>|$)`, "g");
const INPUT_TAG = rx(String.raw`<${anycase("input")}(?=[\t\n\r\f />])(${attrs("a")})(?:>|\Z)`);
const MAIN_OPEN = rx(String.raw`<${anycase("main")}(?=[\t\n\r\f />])${attrs("a")}(?:>|\Z)`);
const MAIN_CLOSE = rx(String.raw`</${anycase("main")}(?=[\t\n\r\f />])[^>]*(?:>|\Z)`);
const FRAME_OPEN = rx(String.raw`<(${anycase("header|nav|footer")})(?=[\t\n\r\f />])${attrs("a")}(?:>|\Z)`);
const FRAME_CLOSE = {};
for (const t of ["header", "nav", "footer"]) FRAME_CLOSE[t] = rx(String.raw`</${anycase(t)}(?=[\t\n\r\f />])[^>]*(?:>|\Z)`);
const PAGE_LANDMARK = rx(String.raw`<(?:${anycase("header|nav|footer|main|article")})(?=[\t\n\r\f />])`, "", "");
const ARTICLE_OPEN = rx(String.raw`<${anycase("article")}(?=[\t\n\r\f />])`);
const ARTICLE_CLOSE = rx(String.raw`</${anycase("article")}(?=[\t\n\r\f />])[^>]*(?:>|\Z)`);
const NOT_FIELD = ["hidden", "submit", "button", "checkbox", "radio", "file", "image", "reset"];
const HEADING_OPEN = rx(String.raw`<[hH][12]${attrs("a")}>`, "", "y");
const HEADING_END = /<\/[hH][1-6](?=[\t\n\r\f />])/;
const LINK_TAG = rx(String.raw`<[aA](?=[\t\n\r\f />])(${attrs("a")})(?:>|\Z)`);
const ATTR = rx(String.raw`([^\t\n\r\f />"'=][^\t\n\r\f /=>]*)(?:[\t\n\r\f ]*=[\t\n\r\f ]*("[^"]*"|'[^']*'|[^>\t\n\r\f ]*))?`);
const MOUNT = rx(String.raw`id\s*=\s*["']?(?:root|app|__next|__nuxt|svelte|main-app)["'\s/>]`, "", "");
const EMPTY_MOUNT = rx(String.raw`id\s*=\s*["']?(?:root|app|__next|__nuxt|svelte|main-app)["']?(?=[\s/>])[^>]*>\s*</`, "", "");
const NOT_RENDERED = rx(String.raw`\{\{[^{}]{1,80}\}\}|\bloading\b`, "i", "");
const LOADING = rx(String.raw`\bloading\.\.\.|\bladataan\b|\bcarregando(?: \S+){0,2}\.\.\.|جاري التحميل`, "i", "");
const DOT_ROWS = rx(String.raw`(?:^| )\.{30,}(?: \.{30,}){2,}`, "", "");
const TEMPLATE = rx(String.raw`\{\{[^{}]{1,80}\}\}`);
const NO_RESULTS = rx(String.raw`nothing matched your search|\bno (?:matching )?(?:search )?results\b|\bkeine? suchergebnis|`
  + String.raw`\baucun r[ée]sultat|\baffichage de 0 r[ée]sultat|\bsin resultados\b|\bnessun risultato\b|\bgeen (?:zoek)?resultaten\b|`
  + String.raw`ничего не найдено|検索結果.{0,10}0件`, "i", "");
// one branch per tag instead of a \1 backreference: a backreference would need the JS "i" flag to close <A> with </a>
const LABELS = rx(String.raw`<(?:a(?=[\t\n\r\f />])[^>]*>.*?</a[\t\n\r\f ]*>|button(?=[\t\n\r\f />])[^>]*>.*?</button[\t\n\r\f ]*>)`, "is");
const JUMP_LINK = rx(String.raw`<a\b[^>]*\bhref\s*=\s*["']#[^"']*["'][^>]*>.{0,120}?</a\s*>`, "is");
const JUMP_PRE = new RegExp(`href[${SVG_WS}]*=[${SVG_WS}]*["']#`, "i");
const FORM = rx(String.raw`<${anycase("form")}(?=[\t\n\r\f />]).*?(?:</${anycase("form")}[^>]*>|\Z)`, "s");
const PLAIN_MAP = { "\u2019": "'", "\u2018": "'", "\u02bc": "'", "\u201c": '"', "\u201d": '"', "\u2026": "...", "\u200b": "" };
const SQUASH_SPECIAL = /[\u2018\u2019\u02bc\u201c\u201d\u2026\u200b\u200c\u200d\ufeff\u2060]/;
const PLAIN_RX = /[\u2018\u2019\u02bc\u201c\u201d\u2026\u200b]/g;
const ZW_RX = /[\u200c\u200d\ufeff\u2060]/;
const BAD_CHAR = /[\x00-\x08\x0b\x0e-\x1f�]/gu;

const LOGIN_PATH = rx(String.raw`(?:^|/)(?:log-?in|sign-?in|sign_in|logon|auth|authenticate|sso|oauth2?|authorize|uyegirisi)(?:\.[a-z0-9]+)?(?:/|$)`, "", "");
const LOGIN_TITLE = rx(String.raw`\b(?:log ?in|sign ?in|anmelden|connexion|iniciar sesi|accedi|accesso|prisijungti|zaloguj|`
  + String.raw`bejelentkez|войти|вход)|ログイン`, "i", "");
const LOGIN_HOST = rx(String.raw`^(?:login|auth|sso|accounts)\.`, "", "");
const CONSENT_HOST = rx(String.raw`^(?:consent|guce)\.`, "", "");
const CONSENT_PATH = rx(String.raw`(?:^|/)(?:consent|cookie-consent|cookies|gdpr|privacy-gate|cmp)(?:\.[a-z0-9]+)?(?:/|$)`, "", "");
const ERROR_PATH = rx(String.raw`(?:^|/)(?:404|500|errors?|error[-_]?page|page_error|notfound|not-found|page-not-found|pagenotfound)(?:\.[a-z0-9]+)?(?:/|$)`, "", "");
const HOME_PATH = rx(String.raw`^/(?:[a-z]{2}(?:[-_][a-z]{2,4})?(?:/|$))?(?:index\.[a-z0-9]+)?$`, "", "");
const PARAGRAPH = rx(String.raw`<p\b[^>]*>(.{0,4000}?)</p>`, "si");
const TAG = /<[^>]*>/g;
const GOOGLE_HOST = rx(String.raw`(?:^|\.)google(?:\.[a-z]{2,3}){1,2}$`, "", "");
const SEARCH_KEYS = ["q", "query", "search", "s", "k", "keyword", "keywords", "term", "text", "w"];
const PATH_EXT = rx(String.raw`\.[a-z0-9]{1,5}$`);
const ANY_LETTER = new RegExp(`[${require("./pyre").LETTER}]`, "gu"); // Python [^\W\d_]
const LATIN_LETTER = /[A-Za-zÀ-ɏ]/gu;
const SEARCH_PATH = rx(String.raw`(?:^|/)(?:search|s|find|results?|suche|recherche|buscar?|cerca|ricerca|zoeken|szukaj|cautare)(?:\.[a-z0-9]+)?(?:/|$)`, "", "");
const LINK_REL = rx(String.raw`<${anycase("link")}(?=[\t\n\r\f />])(${attrs("a")})(?:>|\Z)`);
const META_TAG = rx(String.raw`<${anycase("meta")}(?=[\t\n\r\f />])(${attrs("b")})(?:>|\Z)`);
const REFRESH_URL = rx(String.raw`[\t\n\r\f ]*[\d.]*[\t\n\r\f ]*[;,]?[\t\n\r\f ]*(?:url[\t\n\r\f ]*=[\t\n\r\f ]*)?(["']?)(.*)`, "is", "y");
const REDIRECT_TARGETS = [
  ["redirect-login", "login_wall", LOGIN_HOST, LOGIN_PATH],
  ["redirect-consent", "consent_wall", CONSENT_HOST, CONSENT_PATH],
  ["redirect-error", "soft_404", null, ERROR_PATH],
];
// soft_block signals that say the site itself failed for now, not that it refused this client: retry, not stop.
const TEMPORARY = new Set(["server-error-code", "under-maintenance", "php-fatal-error", "something-went-wrong",
  "unavailable-title"]);
/** The action for a failure that may pass: backoff when the server said when, else retry. */
function later(retryAfter) {
  return retryAfter !== null ? "backoff" : "retry";
}
const VERDICT_ACTION = {
  ok: "keep", empty_shell: "render_js", rate_limited: "backoff", challenge: "stop", captcha: "stop",
  soft_block: "stop", login_wall: "stop", consent_wall: "stop", soft_404: "drop",
};
const PACKED_START = [[0x1f, 0x8b], [0x78, 0x01], [0x78, 0x5e], [0x78, 0x9c], [0x78, 0xda], [0x28, 0xb5, 0x2f, 0xfd]];
const PACKED_HEADER = rx(String.raw`(?:^|[\s,])(?:x-)?(?:gzip|br|zstd|deflate|compress)(?:$|[\s,;])`, "i", "");
const SIGNAL_CONFIDENCE = {
  "http-429": "high", "redirect-block": "high", "access-denied": "high", "not-found-title": "high",
  "not-found-title-long": "high", "not-found-heading": "high", "error-404-heading": "high", "not-found-short": "high",
  "not-found-text": "high", "password-form": "medium", "redirect-login": "medium", "redirect-consent": "medium",
  "redirect-error": "medium", "redirect-home": "low", "lost-slug": "low", "too-little-text": "low", "main-empty": "low", "frame-only": "low",
  "not-rendered": "low", "search-lost": "low",
};
const RANK = { high: 2, medium: 1, low: 0 };

/** re.search from pos: the match or null. */
function search(re, s, pos = 0) {
  re.lastIndex = pos;
  return re.exec(s);
}

/** All non-overlapping matches (finditer). */
function* finditer(re, s, pos = 0) {
  re.lastIndex = pos;
  let m;
  while ((m = re.exec(s)) !== null) {
    yield m;
    if (m[0] === "") re.lastIndex++;
  }
}

/** re.sub with a string or a function of the match. */
function sub(re, repl, s) {
  re.lastIndex = 0;
  if (typeof repl === "string") return repl.includes("$") ? s.replace(re, () => repl) : s.replace(re, repl);
  const out = [];
  let last = 0;
  let m;
  while ((m = re.exec(s)) !== null) {
    out.push(s.slice(last, m.index), repl(m, s));
    last = m.index + m[0].length;
    if (m[0] === "") re.lastIndex++;
  }
  out.push(s.slice(last));
  return out.join("");
}

/** Remove <svg> blocks, keeping a space when a hidden <svg> holds a block tag. */
function stripSvg(s) {
  SVG_OPEN.lastIndex = 0;
  let m = SVG_OPEN.exec(s);
  if (!m) return s;
  const parts = [];
  let pos = 0;
  while (m !== null) {
    const start = m.index;
    const after = start + 4;
    let end;
    const gt = s.indexOf(">", after);
    if (gt > after && s.charCodeAt(gt - 1) === 47) {
      end = gt + 1;
    } else {
      SVG_STOP.lastIndex = after;
      const stop = SVG_STOP.exec(s);
      if (!stop) end = s.length;
      else if (s.charCodeAt(stop.index + 1) === 47) {
        const cgt = s.indexOf(">", stop.index + 5);
        end = cgt < 0 ? s.length : cgt + 1;
      } else end = stop.index;
    }
    if (start > pos) parts.push(s.slice(pos, start));
    if (BLOCK_TEST.test(s.slice(start, end))) parts.push(" ");
    pos = end;
    SVG_OPEN.lastIndex = pos;
    m = SVG_OPEN.exec(s);
  }
  if (pos < s.length) parts.push(s.slice(pos));
  return parts.join("");
}

/** Spaces squashed, curly quotes made plain, lone zero-width joiners dropped. */
function squash(text) {
  text = strip(text).replace(WS_COLLAPSE, " ");
  if (SQUASH_SPECIAL.test(text)) {
    const gap = text.includes("\u200b");
    text = text.replace(PLAIN_RX, (c) => PLAIN_MAP[c]);
    if (gap) text = strip(text).replace(WS_COLLAPSE, " ");
    if (ZW_RX.test(text)) {
      text = split(text).filter((w) => stripChars(w, "\u200c\u200d\ufeff\u2060")).join(" ");
    }
  }
  return text;
}

/** The visible text of some markup. */
function visible(markup) {
  return squash(unescape(stripSvg(markup).replace(BLOCK_TAG, " ").replace(ANY_TAG, "")));
}

/** Attributes of a tag as {lowercase name: value with quotes stripped}, last one winning. */
function attrMap(s) {
  const out = {};
  for (const m of finditer(ATTR, s)) out[m[1].toLowerCase()] = stripChars(m[2] || "", "\"'");
  return out;
}

/** Where a comment whose "<!--" ends at i stops: after the first "-->" or "--!>", else at the end (same as the regex). */
function commentEnd(s, i) {
  for (let j = s.indexOf("--", i); j >= 0; j = s.indexOf("--", j + 1)) {
    if (s[j + 2] === ">") return j + 3;
    if (s[j + 2] === "!" && s[j + 3] === ">") return j + 4;
  }
  return s.length;
}

function isOpenSep(c) {
  return c === 62 || c === 47 || isWs(c);
}

function eqAsciiLower(s, at, word) {
  for (let k = 0; k < word.length; k++) {
    if ((s.charCodeAt(at + k) | 32) !== word.charCodeAt(k)) return false;
  }
  return true;
}

/** Scan attributes up to ">" or EOF (identical to attrs("a")(?:>|\Z)); monotonic quote flags keep hostile inputs O(n). */
function scanAttrsEnd(s, p, n, st) {
  let gt = s.indexOf(">", p);
  let eq = s.indexOf("=", p);
  if (eq < 0 || (gt >= 0 && eq > gt)) return gt < 0 ? n : gt + 1;
  for (;;) {
    p = eq + 1;
    while (p < n) {
      const w = s.charCodeAt(p);
      if (w === 32 || w === 9 || w === 10 || w === 12 || w === 13) p++;
      else break;
    }
    if (p < n) {
      const q = s.charCodeAt(p);
      if (q === 34) {
        if (!st.noDQ) {
          const cl = s.indexOf('"', p + 1);
          if (cl >= 0) {
            p = cl + 1;
            if (gt >= 0 && p > gt) gt = s.indexOf(">", p);
            eq = s.indexOf("=", p);
            if (eq < 0 || (gt >= 0 && eq > gt)) return gt < 0 ? n : gt + 1;
            continue;
          }
          st.noDQ = true;
        }
        p++;
      } else if (q === 39) {
        if (!st.noSQ) {
          const cl = s.indexOf("'", p + 1);
          if (cl >= 0) {
            p = cl + 1;
            if (gt >= 0 && p > gt) gt = s.indexOf(">", p);
            eq = s.indexOf("=", p);
            if (eq < 0 || (gt >= 0 && eq > gt)) return gt < 0 ? n : gt + 1;
            continue;
          }
          st.noSQ = true;
        }
        p++;
      }
    }
    if (gt >= 0 && p > gt) gt = s.indexOf(">", p);
    eq = s.indexOf("=", p);
    if (eq < 0 || (gt >= 0 && eq > gt)) return gt < 0 ? n : gt + 1;
  }
}

/** Find closing </tag(?=[\s/>])[^>]*(?:>|\Z) from pos; returns [start, end] or null. */
function findCloseTag(s, tag, pos) {
  const n = s.length;
  const tlen = tag.length;
  let i = s.indexOf("</", pos);
  while (i >= 0) {
    const after = i + 2 + tlen;
    if (after < n && isOpenSep(s.charCodeAt(after)) && eqAsciiLower(s, i + 2, tag)) {
      const gt = s.charCodeAt(after) === 62 ? after : s.indexOf(">", after);
      return [i, gt < 0 ? n : gt + 1];
    }
    i = s.indexOf("</", i + 2);
  }
  return null;
}

/** The page roughly as a browser shows it: title, visible text, a few counts (read whole). */
class Page {
  /** Run the first pass over the whole page. */
  constructor(raw) {
    this.raw = raw;
    const out = [];
    const hidden = [];
    let pos = 0;
    let depth = 0;
    let first = 0;
    let title = null;
    let scripts = 0;
    const n = raw.length;
    const st = { noDQ: false, noSQ: false };
    let lt = raw.indexOf("<", 0);
    while (lt >= 0) {
      if (lt + 3 >= n) break;
      const c1 = raw.charCodeAt(lt + 1);
      let kind = 0; // 1=comment, 2=skip, 3=raw
      let isEnd = false;
      let tag = "";
      let tagEnd = 0;
      if (c1 === 33) {
        if (raw.charCodeAt(lt + 2) === 45 && raw.charCodeAt(lt + 3) === 45) kind = 1;
      } else if (c1 === 47) {
        const c2 = raw.charCodeAt(lt + 2) | 32;
        if (c2 === 110 && lt + 10 < n && isOpenSep(raw.charCodeAt(lt + 10)) && eqAsciiLower(raw, lt + 3, "oscript")) {
          kind = 2; isEnd = true; tagEnd = lt + 10;
        } else if (c2 === 116 && lt + 10 < n && isOpenSep(raw.charCodeAt(lt + 10)) && eqAsciiLower(raw, lt + 3, "emplate")) {
          kind = 2; isEnd = true; tagEnd = lt + 10;
        }
      } else {
        const lc = c1 | 32;
        if (lc === 115) {
          const c2 = raw.charCodeAt(lt + 2) | 32;
          if (c2 === 99 && lt + 7 < n && isOpenSep(raw.charCodeAt(lt + 7)) && eqAsciiLower(raw, lt + 3, "ript")) {
            kind = 3; tag = "script"; tagEnd = lt + 7;
          } else if (c2 === 116 && lt + 6 < n && isOpenSep(raw.charCodeAt(lt + 6)) && eqAsciiLower(raw, lt + 3, "yle")) {
            kind = 3; tag = "style"; tagEnd = lt + 6;
          }
        } else if (lc === 116) {
          const c2 = raw.charCodeAt(lt + 2) | 32;
          if (c2 === 105 && lt + 6 < n && isOpenSep(raw.charCodeAt(lt + 6)) && eqAsciiLower(raw, lt + 3, "tle")) {
            kind = 3; tag = "title"; tagEnd = lt + 6;
          } else if (c2 === 101) {
            if (lt + 9 < n && isOpenSep(raw.charCodeAt(lt + 9)) && eqAsciiLower(raw, lt + 3, "mplate")) {
              kind = 2; tagEnd = lt + 9;
            } else if (lt + 9 < n && isOpenSep(raw.charCodeAt(lt + 9)) && eqAsciiLower(raw, lt + 3, "xtarea")) {
              kind = 3; tag = "textarea"; tagEnd = lt + 9;
            }
          }
        } else if (lc === 110) {
          if ((raw.charCodeAt(lt + 2) | 32) === 111) {
            const c3 = raw.charCodeAt(lt + 3) | 32;
            if (c3 === 115 && lt + 9 < n && isOpenSep(raw.charCodeAt(lt + 9)) && eqAsciiLower(raw, lt + 4, "cript")) {
              kind = 2; tagEnd = lt + 9;
            } else if (c3 === 101 && lt + 8 < n && isOpenSep(raw.charCodeAt(lt + 8)) && eqAsciiLower(raw, lt + 4, "mbed")) {
              kind = 3; tag = "noembed"; tagEnd = lt + 8;
            } else if (c3 === 102 && lt + 9 < n && isOpenSep(raw.charCodeAt(lt + 9)) && eqAsciiLower(raw, lt + 4, "rames")) {
              kind = 3; tag = "noframes"; tagEnd = lt + 9;
            }
          }
        } else if (lc === 105) {
          if (lt + 7 < n && isOpenSep(raw.charCodeAt(lt + 7)) && eqAsciiLower(raw, lt + 2, "frame")) {
            kind = 3; tag = "iframe"; tagEnd = lt + 7;
          }
        } else if (lc === 120) {
          if (lt + 4 < n && isOpenSep(raw.charCodeAt(lt + 4)) && eqAsciiLower(raw, lt + 2, "mp")) {
            kind = 3; tag = "xmp"; tagEnd = lt + 4;
          }
        }
      }
      if (!kind) {
        lt = raw.indexOf("<", lt + 1);
        continue;
      }
      if (lt > pos) out.push(raw.slice(pos, lt));
      if (kind === 1) {
        pos = commentEnd(raw, lt + 4);
        lt = raw.indexOf("<", pos);
        continue;
      }
      if (kind === 2) {
        const gt = raw.charCodeAt(tagEnd) === 62 ? tagEnd : raw.indexOf(">", tagEnd);
        const end = gt < 0 ? n : gt + 1;
        if (!isEnd) {
          if (!depth) first = out.length;
          depth++;
          out.push(raw.slice(lt, end));
        } else {
          out.push(raw.slice(lt, end));
          if (depth) {
            depth--;
            if (!depth) hidden.push([first, out.length]);
          }
        }
        pos = end;
        lt = raw.indexOf("<", pos);
        continue;
      }
      const end = raw.charCodeAt(tagEnd) === 62 ? tagEnd + 1 : scanAttrsEnd(raw, tagEnd, n, st);
      pos = end;
      let stop;
      if (tag === "script" && raw.startsWith("</script>", pos)) {
        stop = pos;
        pos += 9;
      } else {
        const e = findCloseTag(raw, tag, pos);
        if (e) {
          stop = e[0];
          pos = e[1];
        } else stop = pos = n;
      }
      if (tag === "script") {
        scripts++;
        out.push(raw.slice(lt, end), "</script>");
        lt = raw.indexOf("<", pos);
        continue;
      }
      out.push(raw.slice(lt, end));
      if (tag === "title" && title === null) {
        title = raw.slice(end, stop);
        out.push(" ");
      } else if (tag === "iframe" || tag === "noembed" || tag === "noframes") {
        out.push(" ");
      } else if (tag !== "style") {
        let body = raw.slice(end, stop);
        if (tag !== "textarea" && tag !== "title" && body.includes("&")) body = body.replace(/&/g, "&amp;");
        out.push(body.includes("<") ? body.replace(/</g, "&lt;") : body);
      }
      out.push(`</${tag}>`);
      lt = raw.indexOf("<", pos);
    }
    if (pos < n) out.push(raw.slice(pos));
    if (depth) hidden.push([first, out.length]);
    this._out = out;
    if (!hidden.length) {
      this._markup = out.join("");
      this.shown = this._markup;
    } else {
      this._markup = null;
      const parts = [];
      let prev = 0;
      for (const [a, b] of hidden) {
        for (let k = prev; k < a; k++) parts.push(out[k]);
        parts.push(BLOCK_TEST.test(out.slice(a, b).join("")) ? " " : "");
        prev = b;
      }
      for (let k = prev; k < out.length; k++) parts.push(out[k]);
      this.shown = parts.join("");
    }
    this.scripts = scripts;
    this.text = visible(this.shown);
    this.title = squash(unescape(title || ""));
    this.textLength = cpLen(this.text);
  }

  get markup() {
    if (this._markup === null) this._markup = this._out.join("");
    return this._markup;
  }

  /** The markup before its first "<body" (or "<BODY"), all of it when neither. */
  head() {
    if (this._markup !== null) {
      let at = this._markup.indexOf("<body");
      if (at < 0) at = this._markup.indexOf("<BODY");
      return at >= 0 ? this._markup.slice(0, at) : this._markup;
    }
    const out = this._out;
    let tail = "";
    let totalLen = 0;
    for (let i = 0; i < out.length; i++) {
      const chunk = out[i];
      if (!chunk) continue;
      if (tail) {
        const bridge = tail + chunk.slice(0, 4);
        const b = bridge.indexOf("<body");
        if (b >= 0) {
          const cut = totalLen - tail.length + b;
          return out.slice(0, i + 1).join("").slice(0, cut);
        }
      }
      const idx = chunk.indexOf("<body");
      if (idx >= 0) {
        if (i === 0) return chunk.slice(0, idx);
        const pre = out.slice(0, i);
        pre.push(chunk.slice(0, idx));
        return pre.join("");
      }
      totalLen += chunk.length;
      tail = chunk.length >= 4 ? chunk.slice(-4) : (tail + chunk).slice(-4);
    }
    const m = this.markup;
    const at = m.indexOf("<BODY");
    return at >= 0 ? m.slice(0, at) : m;
  }

  /** The text of the page's first short <h1> and <h2> headings. */
  get headings() {
    if (this._headings) return this._headings;
    const found = [];
    const shown = this.shown;
    let tries = 0;
    for (const mark of ["<h", "<H"]) {
      let at = shown.indexOf(mark);
      while (at >= 0 && tries < 400 && found.length < 40) {
        const c = shown[at + 2];
        const d = shown[at + 3];
        if ((c === "1" || c === "2") && d !== undefined && "\t\n\r\f />".includes(d)) {
          tries++;
          let piece = cpSlice(shown, 700, at);
          if ((piece.includes("<svg") || piece.includes("<SVG")) && !search(HEADING_END, piece)) {
            piece = cpSlice(stripSvg(cpSlice(shown, 20000, at)), 700);
          }
          const opened = search(HEADING_OPEN, piece, 0);
          const start = opened ? opened.index + opened[0].length - 1 : -1;
          const end = search(HEADING_END, piece);
          if (start > 0 && end && start < end.index) {
            const inner = piece.slice(start + 1, end.index);
            const text = inner.includes("<") ? visible(inner) : squash(unescape(inner));
            const len = cpLen(text);
            if (len > 0 && len <= 120) found.push(text);
          }
        }
        at = shown.indexOf(mark, at + 2);
      }
    }
    this._headings = found;
    return found;
  }

  /** (markup inside <main>, markup around it), or null. */
  main() {
    const shown = this.shown;
    const start = search(MAIN_OPEN, shown);
    if (!start) return null;
    const sEnd = start.index + start[0].length;
    let end = null;
    for (const e of finditer(MAIN_CLOSE, shown, sEnd)) end = { index: e.index, end: e.index + e[0].length };
    const stop = end ? end.index : shown.length;
    const rest = shown.slice(0, start.index) + " " + shown.slice(end ? end.end : shown.length);
    return [shown.slice(sEnd, stop), rest];
  }

  /** Characters of text inside an empty-looking <main>, or null. */
  mainEmpty(minText, tlen) {
    const found = this.main();
    if (!found) return null;
    const [area, rest] = found;
    const inside = cpLen(visible(area));
    if (!(inside < minText && tlen - inside >= minText) || mainLinks(area) || mainFields(area)) return null;
    if (cpLen(visible(unframed(rest))) >= SIDE_TEXT || (inside && search(NO_RESULTS, visible(area)))) return null;
    return inside;
  }

  /** Characters of text outside header, menus and footer when that is (almost) nothing, else null. */
  frameOnly(tlen) {
    if (!search(FRAME_OPEN, this.shown)) return null;
    let un = unframed(this.shown);
    if (un.includes("#") && JUMP_PRE.test(un)) un = sub(JUMP_LINK, " ", un);
    const outside = cpLen(visible(un));
    if (outside >= FRAME_ONLY_TEXT) return null;
    return 2 * cpLen(visible(sub(LABELS, " ", this.shown))) < tlen ? outside : null;
  }

  /** Password fields on the page. */
  get passwordInputs() {
    let found = 0;
    for (const tag of finditer(INPUT_TAG, this.markup)) {
      if (!tag[0].endsWith(">")) continue;
      if (!tag[1].toLowerCase().includes("password")) continue;
      const a = attrMap(tag[1]);
      if ((a.type || "").toLowerCase() === "password") found++;
    }
    return found;
  }

  get mountPoint() {
    return !!search(MOUNT, this.markup);
  }

  get notRendered() {
    return !!(search(EMPTY_MOUNT, this.markup) || search(NOT_RENDERED, this.text)
      || cpLen(visible(unframed(this.shown))) < SHELL_FRAME_TEXT);
  }

  get textOutsideForms() {
    return cpLen(visible(sub(FORM, formBox, this.shown)));
  }
}

/** Links inside <main>, menus left out. */
function mainLinks(area) {
  let n = 0;
  for (const tag of finditer(LINK_TAG, unframed(area))) if (tag[1].toLowerCase().includes("href")) n++;
  return n;
}

/** Typing fields inside <main>; disabled ones do not count. */
function mainFields(area) {
  let n = 0;
  for (const tag of finditer(INPUT_TAG, area)) {
    const a = attrMap(tag[1]);
    if (!NOT_FIELD.includes((a.type || "").toLowerCase()) && !("disabled" in a)) n++;
  }
  return n;
}

/** The markup without its <header>, <nav> and <footer> elements. */
function unframed(markup) {
  const parts = [];
  let pos = 0;
  let at = 0;
  const never = new Set();
  const articles = markup.includes("<article") || markup.includes("<ARTICLE") ? articleSpans(markup) : [];
  for (;;) {
    const m = search(FRAME_OPEN, markup, at);
    if (!m) break;
    const tag = m[1].toLowerCase();
    const mEnd = m.index + m[0].length;
    if (never.has(tag) || (tag !== "nav" && articles.some(([a, b]) => a < m.index && m.index < b))) {
      at = mEnd;
      continue;
    }
    const e = closeOf(markup, tag, mEnd);
    if (e === null) {
      never.add(tag);
      at = mEnd;
      continue;
    }
    parts.push(markup.slice(pos, m.index), " ");
    pos = at = e;
  }
  parts.push(markup.slice(pos));
  return parts.join("");
}

/** Where the element opened just before `at` ends, nesting counted; null if never. */
function closeOf(markup, tag, at) {
  let depth = 1;
  const close = FRAME_CLOSE[tag];
  for (;;) {
    const e = search(close, markup, at);
    if (!e) return null;
    const upto = markup.slice(0, e.index);
    let same = 0;
    for (const o of finditer(FRAME_OPEN, upto, at)) if (o[1].toLowerCase() === tag) same++;
    depth += same - 1;
    if (depth <= 0) return e.index + e[0].length;
    at = e.index + e[0].length;
  }
}

/** (start, end) of each <article> element. */
function articleSpans(markup) {
  const spans = [];
  let at = 0;
  for (;;) {
    const m = search(ARTICLE_OPEN, markup, at);
    if (!m) return spans;
    const e = search(ARTICLE_CLOSE, markup, m.index + m[0].length);
    const end = e ? e.index + e[0].length : markup.length;
    spans.push([m.index, end]);
    at = end;
  }
}

/** What shows the app's content never arrived on a page with enough text; "" if nothing. */
function unrendered(reader, tlen) {
  if ((tlen < 600 && reader.scripts >= (tlen < 300 ? 4 : 10)) || (tlen < 800 && reader.scripts >= SHELL_SCRIPTS)
      || (tlen < 500 && reader.mountPoint)) {
    const m = search(LOADING, reader.text);
    if (m) return `loading note "${m[0]}"`;
  }
  if (tlen < 3000 && reader.scripts >= FRAME_SCRIPTS && reader.text.includes("......") && search(DOT_ROWS, reader.text)) {
    return "rows of dot placeholders";
  }
  if (tlen < MAIN_PAGE_TEXT && reader.scripts >= FRAME_SCRIPTS && reader.text.includes("{{")) {
    // the 500-character cap counts the text left once the placeholders are taken out (as Python's _unrendered)
    let n = 0, used = 0;
    for (const m of finditer(TEMPLATE, reader.text)) { n++; used += cpLen(m[0]); }
    if (n >= 2 && tlen - used < TEMPLATE_LEFT_TEXT) return "unfilled {{template}} placeholders";
  }
  return "";
}

/** A <form> cut out as a box, unless it wraps the page itself. */
function formBox(m) {
  const form = m[0];
  return search(PAGE_LANDMARK, form) || form.includes("__VIEWSTATE") ? form : " ";
}

// The captcha widget rules and the "are you human" label beside one: a form's captcha guards that form (page.py).
const WIDGET_IDS = new Set(["recaptcha-widget", "hcaptcha-widget", "turnstile-widget"]);
const FORM_GUARDS = new Set([...WIDGET_IDS, "are-you-human"]);
const FORM_OPEN = rx(String.raw`<${anycase("form")}(?=[\t\n\r\f />])`);
const FORM_END = rx(String.raw`</${anycase("form")}(?=[\t\n\r\f />])`);
const TEXTAREA_TAG = rx(String.raw`<${anycase("textarea")}(?=[\t\n\r\f />])([^>]*)>`);
const WIDGET_NAME = rx("g-recaptcha|h-captcha|cf-turnstile", "i");
const NAME_CHAR = rx(String.raw`[\w-]`, "", "y");
const GLOBAL_RX = new WeakMap();

/** Fields of a form the visitor types into, the captcha's own left out (its answer box and response fields). */
function fillFields(form) {
  let n = 0;
  for (const tag of finditer(INPUT_TAG, form)) {
    const low = tag[1].toLowerCase();
    if (low.includes("captcha") || low.includes("turnstile")) continue;
    const a = attrMap(tag[1]);
    if (!NOT_FIELD.includes((a.type || "").toLowerCase()) && !("disabled" in a)) n++;
  }
  for (const tag of finditer(TEXTAREA_TAG, form)) {
    const low = tag[1].toLowerCase();
    if (!low.includes("captcha") && !low.includes("turnstile") && !low.includes("disabled")) n++;
  }
  return n;
}

/** Python's s.rfind(ch, lo, hi). */
function rfind(s, ch, lo, hi) {
  if (hi <= lo) return -1;
  const i = s.lastIndexOf(ch, hi - 1);
  return i >= lo ? i : -1;
}

/** A name character (Python's [\w-]) at index i, or in the code point that ends right before it (after = false). */
function nameChar(s, i, after) {
  if (!after) {
    if (i <= 0) return false;
    const c = s.charCodeAt(i - 1);
    i -= c >= 0xdc00 && c <= 0xdfff && i >= 2 && s.charCodeAt(i - 2) >= 0xd800 && s.charCodeAt(i - 2) <= 0xdbff ? 2 : 1;
  }
  NAME_CHAR.lastIndex = i;
  return NAME_CHAR.test(s);
}

/** The first match of a widget rule `re` in the markup that can be a gate (inside a tag, the widget's own class
 * name, none of its matches inside a form the visitor fills in), or null; as page.py's _widget_gate. */
const SHORT_MARKERS = new Set(["cf-chl-opt", "aws-waf", "akamai-bm-verify", "perimeterx", "kasada"]);

function vendorMatch(rule, reader, raw) {
  for (const tag of reader.markup.matchAll(/<[a-zA-Z][^<>]*/g)) {
    const m = search(rule._rx, tag[0]);
    if (m) return m;
  }
  if (rule.id === "perimeterx" || rule.id === "akamai-bm-verify") return null;
  for (const script of raw.matchAll(/<script\b[^<>]*>(.*?)(?:<\/script\s*>|$)/gis)) {
    const code = script[1].trimStart();
    if (code && !'[{"'.includes(code[0])) {
      const m = search(rule._rx, code);
      if (m) return m;
    }
  }
  return null;
}

function widgetGate(re, mk) {
  // a rule's _rx is compiled without "g" (exec always from 0): its global twin walks the matches, made once per rule
  let g = GLOBAL_RX.get(re);
  if (!g) GLOBAL_RX.set(re, g = new RegExp(re.source, re.flags + "g"));
  re = g;
  let first = null;
  let seen = 0, start = null, closed = false;
  const judged = new Map();
  let upto = 0, lt = -1, gt = -1;
  // The next "<form" and "</form" found so far (undefined: not searched yet): one pass over the page in all.
  let nf, ne;
  for (const m of finditer(re, mk)) {
    const at = m.index;
    lt = Math.max(lt, rfind(mk, "<", upto, at));
    gt = Math.max(gt, rfind(mk, ">", upto, at));
    upto = at;
    if (lt <= gt) continue; // in the page's text, not in a tag
    const name = search(WIDGET_NAME, m[0]);
    if (name) {
      const a = at + name.index, b = a + name[0].length;
      if (nameChar(mk, b, true) || nameChar(mk, a, false)) continue;
    }
    if (nf === undefined) nf = search(FORM_OPEN, mk, 0);
    // Python searches mk[seen:at]: the "<form" and the character after it lie before at
    while (nf !== null && nf.index + 5 < at) {
      start = nf.index;
      closed = false;
      nf = search(FORM_OPEN, mk, nf.index + nf[0].length);
    }
    if (start !== null && !closed) {
      const from = Math.max(start, seen);
      if (ne === undefined || (ne !== null && ne.index < from)) ne = search(FORM_END, mk, from);
      closed = ne !== null && ne.index + 6 < at;
    }
    seen = at;
    if (start !== null && !closed) {
      if (!judged.has(start)) {
        const end = search(FORM_END, mk, at);
        judged.set(start, fillFields(mk.slice(start, end ? end.index : mk.length)) > 0);
      }
      if (judged.get(start)) return null; // the page's captcha guards a form the visitor fills in
    }
    if (first === null) first = m;
  }
  return first;
}

/** The header rules' signals alone, for a body that cannot be read as a page. */
function transport(signatures, sent, status, off = new Set(), allowed = null) {
  if (sent.size && signatures === null) signatures = DEFAULT ??= loadSignatures();
  const told = sent.size ? headerSignals(signatures, sent) : [];
  return responseVerdict(told, status, off, allowed);
}

function responseVerdict(told, status, off, allowed) {
  if (status === 429) told.push(signal("http-429", "rate_limited", "status 429"));
  const signals = told.filter(x => !off.has(x.id) && !allowed?.has(x.category));
  if (signals.length) {
    const top = PRIORITY.find(c => signals.some(x => x.category === c));
    const first = signals.find(x => x.category === top);
    return { verdict: top, reason: `${first.id} (${first.detail})`, signals, vendor: first.vendor };
  }
  if (status !== null && status >= 400) return { verdict: "http_error", reason: `HTTP status ${status}` };
  return null;
}

function headerSignals(signatures, sent) {
  const found = [];
  if (!sent.size) return found;
  for (const s of signatures) {
    if (s.in !== "header") continue;
    const value = sent.get(s._header || strip(String(s.header || "")).toLowerCase());
    if (value !== undefined && search(s._rx, value)) {
      found.push(signal(s.id, s.category, `header: "${s.header}: ${cpSlice(value, 80)}"`, s.vendor === undefined ? null : s.vendor));
    }
  }
  return found;
}

/** Raw bytes as a Buffer, or null for text. */
function asBytes(html) {
  if (Buffer.isBuffer(html)) return html;
  if (html instanceof Uint8Array) return Buffer.from(html.buffer, html.byteOffset, html.byteLength);
  if (html instanceof ArrayBuffer) return Buffer.from(html);
  return null;
}

/** Python's json.loads accepts NaN and Infinity; JSON.parse does not. */
function pyJsonValid(body) {
  try {
    JSON.parse(body);
    return true;
  } catch (e) { /* maybe NaN or Infinity */ }
  if (!/NaN|Infinity/.test(body)) return false;
  const fixed = body.replace(/"(?:[^"\\]|\\[^])*"|-?Infinity|NaN/g,
    (t) => (t[0] === '"' ? t : t === "NaN" ? " null" : t[0] === "-" ? " -1e999" : " 1e999"));
  try {
    JSON.parse(fixed);
    return true;
  } catch (e) {
    return false;
  }
}

/** A JSON or XML answer, not an HTML page. */
function isData(text, contentType) {
  const body = strip(text);
  if (body[0] === "{" || body[0] === "[") return pyJsonValid(body);
  const low = cpSlice(body, 2048).toLowerCase();
  if (low.includes("<html") || low.includes("<body") || low.includes("<head")) return false;
  const ctype = contentType.toLowerCase();
  return low.startsWith("<") && ((ctype.includes("xml") && !ctype.includes("xhtml")) || low.startsWith("<?xml"));
}

function looksBinary(text) {
  const head = cpSlice(text, 4096);
  if (!head) return false;
  return (head.match(BAD_CHAR) || []).length / cpLen(head) > 0.05;
}

/** A PDF or office file by its own first bytes. */
function isDocument(text) {
  if (text.length < 256 && cpLen(text) < 128) return false; // 256+ units are 128+ code points
  if (text.startsWith("%PDF-")) return true;
  const start = cpSlice(text, 1024);
  return text.startsWith("PK\x03\x04") && (start.includes("[Content_Types].xml") || start.includes("mimetypeapplication/vnd.oasis"));
}

/** Python int(str(x).strip()) for a status code, or null. */
function pyInt(s) {
  s = strip(s);
  if (!/^[+-]?[0-9]+(?:_[0-9]+)*$/.test(s)) return null;
  return parseInt(s.replace(/_/g, ""), 10);
}

/** The status as an int in 100-599, or null. */
function statusOf(status) {
  if (status === null || status === undefined) return null;
  const code = pyInt(typeof status === "boolean" ? (status ? "True" : "False") : String(status));
  return code !== null && code >= 100 && code <= 599 ? code : null;
}

/** Bytes as Latin-1 text. */
function latin1(b) {
  return Buffer.from(b).toString("latin1");
}

/** Response headers as {lowercase name: value}, from an object, a Map, a list of pairs or the raw text. */
function headersOf(headers) {
  if (!headers) return new Map();
  if (typeof headers === "object" && headers.constructor === Object
      && !(typeof headers.entries === "function" && typeof headers.get === "function")) {
    const out = new Map();
    for (const key in headers) {
      if (!Object.prototype.hasOwnProperty.call(headers, key)) continue;
      let value = headers[key];
      if (value === null || value === undefined) continue;
      if (typeof value !== "string") {
        const vb = asBytes(value);
        value = vb ? latin1(vb) : String(value);
      }
      const name = strip(key).toLowerCase();
      value = strip(value);
      out.set(name, out.has(name) ? `${out.get(name)}, ${value}` : value);
    }
    return out;
  }
  const mapLike = typeof headers === "object" && typeof headers.entries === "function" && typeof headers.get === "function";
  if (typeof headers === "object" && !Array.isArray(headers) && !mapLike && asBytes(headers) === null
      && Object.keys(headers).length === 0) return new Map();
  if (Array.isArray(headers) && headers.length === 0) return new Map();
  const b = asBytes(headers);
  if (b) headers = latin1(b);
  const out = new Map();
  let pairs;
  if (typeof headers === "string") {
    pairs = [];
    for (const line of splitlines(headers)) {
      if (line.slice(0, 5).toUpperCase() === "HTTP/") pairs = [];
      else if (line.includes(":")) {
        const i = line.indexOf(":");
        pairs.push([line.slice(0, i), line.slice(i + 1)]);
      }
    }
  } else if (headers instanceof Map) pairs = Array.from(headers.entries());
  else if (Array.isArray(headers)) pairs = headers;
  else if (typeof headers.entries === "function" && typeof headers.get === "function") pairs = Array.from(headers.entries());
  else if (typeof headers === "object") pairs = Object.entries(headers);
  else return new Map();
  for (const pair of pairs) {
    if (!Array.isArray(pair) || pair.length !== 2) continue;
    let [name, value] = pair;
    if (asBytes(name)) name = latin1(name);
    if (asBytes(value)) value = latin1(value);
    if (typeof name !== "string" || value === null || value === undefined) continue;
    name = strip(name).toLowerCase();
    value = strip(String(value));
    out.set(name, out.has(name) ? `${out.get(name)}, ${value}` : value);
  }
  return out;
}

/** An address as [host without "www.", lowercase path, query pairs, raw query, path as written]; null if unreadable. */
function parts(address) {
  let p;
  try {
    p = urlsplit(address);
  } catch (e) {
    return null;
  }
  let host = hostname(p[1]) || "";
  const pairs = parseQsl(p[3]);
  if (host.startsWith("www.")) host = host.slice(4);
  const path = p[2] || "/";
  return [host, path.toLowerCase(), pairs, p[3], path];
}

/** Two parts tuples equal. */
function sameParts(a, b) {
  return JSON.stringify(a) === JSON.stringify(b);
}

function shownAddr(p, other) {
  const host = p[0] !== other[0] ? `//${p[0]}` : "";
  return cpSlice(host + p[4] + (p[3] ? `?${p[3]}` : ""), 80);
}

function isTarget(rule, p) {
  const [sid, , hostRx, pathRx] = rule;
  if (search(pathRx, p[1]) || (hostRx !== null && search(hostRx, p[0]))) return true;
  return sid === "redirect-error" && p[2].some(([k]) => k.toLowerCase() === "aspxerrorpath");
}

function termKept(term, p) {
  term = split(term.toLowerCase()).join(" ");
  if (!term) return true;
  const where = [unquote(p[4]).toLowerCase(), ...p[2].map(([, v]) => v.toLowerCase())];
  const forms = [term, term.split(" ").join("-"), term.split(" ").join("+"), term.split(" ").join("_")];
  return forms.some((f) => where.some((w) => w.includes(f)));
}

function canonicalUrl(markup, page) {
  for (const tag of finditer(LINK_REL, markup)) {
    if (!tag[1].toLowerCase().includes("canonical")) continue;
    const a = attrMap(tag[1]);
    if (!split((a.rel || "").toLowerCase()).includes("canonical") || !strip(a.href || "")) continue;
    try {
      return urljoin(page, strip(unescape(a.href)));
    } catch (e) {
      return null;
    }
  }
  return null;
}

function metaRefresh(markup, page) {
  for (const tag of finditer(META_TAG, markup)) {
    if (!tag[1].toLowerCase().includes("refresh")) continue;
    const a = {};
    for (const m of finditer(ATTR, tag[1])) {
      const value = m[2] || "";
      a[m[1].toLowerCase()] = value === "" || value[0] === '"' || value[0] === "'" ? value.slice(1, -1) : value;
    }
    if (strip(a["http-equiv"] || "").toLowerCase() !== "refresh") continue;
    const m = search(REFRESH_URL, unescape(a.content || ""), 0);
    let target = m[2];
    if (m[1] && target.includes(m[1])) target = target.slice(0, target.indexOf(m[1]));
    target = strip(target);
    if (!target) return null;
    try {
      return urljoin(page, target);
    } catch (e) {
      return null;
    }
  }
  return null;
}

function signal(id, category, detail, vendor = null) {
  return { id, category, detail, vendor };
}

/** Python str() of an option value. */
function pyStr(v) {
  if (v === null || v === undefined) return "None";
  if (v === true) return "True";
  if (v === false) return "False";
  return String(v);
}

function addressSignals(url, finalUrl) {
  const found = [];
  let page;
  try {
    if (url && finalUrl) finalUrl = urljoin(pyStr(url), pyStr(finalUrl));
    page = pyStr(finalUrl || url);
  } catch (e) {
    return found;
  }
  const at = parts(page);
  if (at === null) return found;
  const was = url && finalUrl ? parts(pyStr(url)) : null;
  if (was !== null && !sameParts(was, at)) {
    const pair = `redirect: "${shownAddr(was, at)}" -> "${shownAddr(at, was)}"`;
    if (was[0] !== at[0] || was[1] !== at[1]) {
      for (const rule of REDIRECT_TARGETS) {
        if (isTarget(rule, at) && !isTarget(rule, was)) found.push(signal(rule[0], rule[1], pair));
      }
      if (!search(HOME_PATH, was[1]) && search(HOME_PATH, at[1])) found.push(signal("redirect-home", "soft_404", pair));
    }
    if (at[1].startsWith("/sorry/") && search(GOOGLE_HOST, at[0]) && !was[1].startsWith("/sorry/")) {
      found.push(signal("redirect-block", "captcha", pair));
    } else if (at[3].includes("__cf_chl_") && !was[3].includes("__cf_chl_")) {
      found.push(signal("redirect-block", "challenge", pair, "Cloudflare"));
    }
    if (search(SEARCH_PATH, at[1])) {
      const asked = new Map(was[2].map(([k, v]) => [k.toLowerCase(), v]));
      const kept = new Map(at[2].map(([k, v]) => [k.toLowerCase(), v]));
      for (const key of SEARCH_KEYS) {
        if (strip(asked.get(key) || "") && !strip(kept.get(key) || "") && !termKept(asked.get(key), at)) {
          found.push(signal("search-lost", "empty_shell", `search "${key}" lost, ${pair}`));
          break;
        }
      }
    }
  }
  return found;
}

const MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec", "january", "february",
  "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"];
const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
const ZONES = { UT: 0, UTC: 0, GMT: 0, Z: 0, AST: -400, ADT: -300, EST: -500, EDT: -400, CST: -600, CDT: -500, MST: -700,
  MDT: -600, PST: -800, PDT: -700 };

/** email.utils.parsedate_to_datetime as epoch milliseconds (UTC when no zone); null where Python raises. */
function parseHttpDate(value) {
  if (!value) return null;
  let data = split(value);
  if (!data.length) return null;
  if (data[0].endsWith(",") || DAYS.includes(data[0].toLowerCase())) data.shift();
  else {
    const i = data[0].lastIndexOf(",");
    if (i >= 0) data[0] = data[0].slice(i + 1);
  }
  if (data.length === 3) {
    const stuff = data[0].split("-");
    if (stuff.length === 3) data = stuff.concat(data.slice(1));
  }
  if (data.length === 4) {
    const s = data[3];
    let i = s.indexOf("+");
    if (i === -1) i = s.indexOf("-");
    if (i > 0) data.splice(3, 1, s.slice(0, i), s.slice(i));
    else data.push("");
  }
  if (data.length < 5) return null;
  let [dd, mm, yy, tm, tz] = data.slice(0, 5);
  if (!(dd && mm && yy)) return null;
  mm = mm.toLowerCase();
  if (!MONTHS.includes(mm)) {
    [dd, mm] = [mm, dd.toLowerCase()];
    if (!MONTHS.includes(mm)) return null;
  }
  let mon = MONTHS.indexOf(mm) + 1;
  if (mon > 12) mon -= 12;
  if (dd.endsWith(",")) dd = dd.slice(0, -1);
  if (yy.indexOf(":") > 0) [yy, tm] = [tm, yy];
  if (yy.endsWith(",")) {
    yy = yy.slice(0, -1);
    if (!yy) return null;
  }
  if (!/^[0-9]/.test(yy)) [yy, tz] = [tz, yy];
  if (!tm) return null; // IndexError in Python
  if (tm.endsWith(",")) tm = tm.slice(0, -1);
  let t = tm.split(":");
  let thh;
  let tmm;
  let tss;
  if (t.length === 2) [thh, tmm, tss] = [t[0], t[1], "0"];
  else if (t.length === 3) [thh, tmm, tss] = t;
  else if (t.length === 1 && t[0].includes(".")) {
    t = t[0].split(".");
    if (t.length === 2) [thh, tmm, tss] = [t[0], t[1], "0"];
    else if (t.length === 3) [thh, tmm, tss] = t;
    else return null;
  } else return null;
  const nums = [yy, dd, thh, tmm, tss].map(pyInt);
  if (nums.includes(null)) return null;
  let [y, d, h, mi, s] = nums;
  if (y < 100) y += y > 68 ? 1900 : 2000;
  let off = null;
  tz = tz.toUpperCase();
  if (tz in ZONES) off = ZONES[tz];
  else {
    off = pyInt(tz);
    if (off === 0 && tz.startsWith("-")) off = null;
  }
  if (off) {
    const sign = off < 0 ? -1 : 1;
    off = Math.abs(off);
    off = sign * (Math.floor(off / 100) * 3600 + (off % 100) * 60);
    if (Math.abs(off) >= 86400) return null;
  }
  if (y < 1 || y > 9999 || h > 23 || mi > 59 || s > 59 || h < 0 || mi < 0 || s < 0 || d < 1) return null;
  const dim = new Date(Date.UTC(2000, mon, 0)).getUTCDate();
  const leap = (y % 4 === 0 && y % 100 !== 0) || y % 400 === 0;
  if (d > (mon === 2 ? (leap ? 29 : 28) : dim)) return null;
  const dt = new Date(0);
  dt.setUTCFullYear(y, mon - 1, d);
  dt.setUTCHours(h, mi, s, 0);
  return dt.getTime() - (off || 0) * 1000;
}

/** Python round(): halves to even. */
function roundHalfEven(x) {
  const f = Math.floor(x);
  const diff = x - f;
  if (diff > 0.5) return f + 1;
  if (diff < 0.5) return f;
  return f % 2 === 0 ? f : f + 1;
}

/** Seconds from the Retry-After header; null if absent or unreadable. now: epoch ms. */
function retryAfter(sent, now) {
  const value = strip(sent.get("retry-after") || "");
  if (/[^\x00-\x7f]/.test(value)) return null; // any non-ASCII character: not readable
  if (/^[0-9]+(?:\.[0-9]+)?$/.test(value)) {
    const n = parseFloat(value);
    return Number.isFinite(n) ? n : null; // 400 digits overflow to Infinity: not readable
  }
  const when = parseHttpDate(value);
  if (when === null) return null;
  return Math.max(0, roundHalfEven((when - now) / 1000));
}

function signalConfidence(sig, tlen, signals) {
  if (sig.detail.startsWith('header: "')) return "high";
  if (sig.vendor) {
    if (tlen >= VENDOR_PAGE_TEXT && sig.detail.startsWith('html: "')
        && !signals.some((x) => x.vendor === sig.vendor && x !== sig)) return "medium";
    return "high";
  }
  if (sig.id === "too-little-text" && (sig.detail === "the response is empty" || tlen < SURE_EMPTY_TEXT)) return "high";
  return SIGNAL_CONFIDENCE[sig.id] || "medium";
}

/** True when the markup holds `need` paragraphs of SURE_PARAGRAPH_TEXT+ visible characters. */
function showsContent(raw, need = SURE_PARAGRAPHS) {
  if (!raw.includes("<p") && !raw.includes("<P")) return false;
  let found = 0;
  for (const m of finditer(PARAGRAPH, raw)) {
    const body = m[1];
    if (cpLen(body) >= SURE_PARAGRAPH_TEXT && cpLen(strip(body.replace(TAG, ""))) >= SURE_PARAGRAPH_TEXT) {
      found++;
      if (found >= need) return true;
    }
  }
  return false;
}

/** Lowercase text with accents (and every letter outside a-z) dropped. */
function fold(text) {
  return text.normalize("NFKD").replace(/[^\x00-\x7f]/g, "").toLowerCase();
}

function pathWords(path) {
  const segs = unquote(path).split("/").reverse();
  const last = segs.find((s) => s) || "";
  const words = sub(PATH_EXT, "", fold(last)).match(/[a-z]+/g) || [];
  return words.filter((w) => w.length >= PATH_WORD).map((w) => w.slice(0, PATH_WORD_PREFIX));
}

function countIn(words, s) {
  return words.filter((w) => s.includes(w)).length;
}

function wordsMissing(words, result, reader) {
  words = Array.from(new Set(words));
  if (!words.length) return false; // no word asked for: none can be missing
  const title = fold(result.title);
  if (3 * countIn(words, title) > PATH_TITLE_THIRDS * words.length) return false;
  const text = reader.text;
  const sample = result.title + cpSlice(text, 3000);
  let latin = 0;
  let nonAscii = 0;
  for (const c of sample) {
    if (c > "\x7f") nonAscii++;
    else if ((c >= "a" && c <= "z") || (c >= "A" && c <= "Z")) latin++;
  }
  if (!latin || latin < LATIN_SHARE * (latin + nonAscii)) {
    const letters = (sample.match(ANY_LETTER) || []).length;
    if (!letters || (sample.match(LATIN_LETTER) || []).length < LATIN_SHARE * letters) return false;
  }
  const low = fold(text);
  if (3 * countIn(words, low) <= PATH_TEXT_THIRDS * words.length) return true;
  const outside = fold(visible(sub(LABELS, " ", reader.shown)));
  return 3 * countIn(words, outside) <= PATH_TEXT_THIRDS * words.length;
}

function showsResults(term, title, text) {
  const first = text.indexOf(term);
  if (text.indexOf(term, first + term.length) >= 0 || search(NO_RESULTS, text)) return true;
  const e = escape(term);
  const near = rx(`\\d[^.!?\\n]{0,${RESULT_COUNT_GAP}}${e}|${e}[^.!?\\n]{0,${RESULT_COUNT_GAP}}\\d`, "", "");
  return search(near, title) !== null || search(near, text) !== null;
}

function addresses(url, finalUrl) {
  const was = url ? parts(pyStr(url)) : null;
  let at = was;
  if (finalUrl && finalUrl !== url) {
    try {
      at = parts(urljoin(url ? pyStr(url) : "", pyStr(finalUrl)));
    } catch (e) {
      at = null; // an unreadable final address (urljoin raises, e.g. "http://[zz]/") counts as absent
    }
  }
  return [was, at, was || at];
}

function fragments(words, n) {
  const seen = new Set();
  for (const word of words) {
    for (let i = 0; i + n <= word.length; i++) seen.add(word.slice(i, i + n));
  }
  return [...seen];
}

// Test the requested name against the site's spelling in links and other markup.
function lostSlug(url, page, canonical, reader) {
  const was = parts(pyStr(url)), at = parts(page);
  if (!was || !at || !was[0] || was[0] !== at[0] || was[3] || at[3]) return null;
  const path = rstripChars(was[1], "/");
  const parent = path.substring(0, path.lastIndexOf("/"));
  const leaf = path.slice(path.lastIndexOf("/") + 1);
  if (leaf.length > 256 || /[^a-z0-9._+-]/.test(leaf)) return null;
  const stem = sub(PATH_EXT, "", leaf);
  if (!/[-_+]/.test(stem)) return null;
  const original = rstripChars(was[4], "/");
  if (/^[a-f0-9._+-]+$/.test(stem) || /[a-z][A-Z]/.test(original.slice(original.lastIndexOf("/") + 1))) return null;
  const words = stem.match(/[a-z]+/g) || [];
  const grams = fragments(words, 4);
  if (grams.length < 6) return null;
  const moved = rstripChars(at[1], "/") !== path;
  const target = moved || !canonical ? at : parts(canonical);
  if (!target || target[0] !== was[0] || target[3] || (moved && search(HOME_PATH, target[1]))) return null;
  const dest = rstripChars(target[1], "/");
  const replaced = dest !== path && (path.startsWith(dest + "/") || dest.substring(0, dest.lastIndexOf("/")) === parent);
  if (dest !== path) {
    const address = fold(unquote(dest + " " + (canonical || "")));
    if (grams.some(g => address.includes(g))) return null;
  }
  const shown = fold(reader.title + " " + reader.text);
  if (grams.some(g => shown.includes(g))) return null;
  const markup = fold(reader.markup).split(stem).join(" ");
  const triples = fragments(words, 3);
  const hits = countIn(triples, markup);
  if (3 * hits >= triples.length) return null;
  if (replaced && grams.length >= 8) {
    const source = moved ? "redirect" : "canonical link";
    return signal("lost-slug", "soft_404", source + " points elsewhere and the page lacks the requested name");
  }
  // With weaker address evidence skip sparse pages and transliterations.
  if (6 * hits > triples.length || grams.some(g => markup.includes(g))) return null;
  const pairs = fragments(words, 2);
  if (4 * countIn(pairs, markup) > 3 * pairs.length) return null;
  const sample = cpSlice(reader.text, 3000);
  const letters = (sample.match(ANY_LETTER) || []).length;
  if (!letters || (sample.match(LATIN_LETTER) || []).length < LATIN_SHARE * letters) return null;
  const seen = new Set();
  for (const m of markup.slice(0, 65536).matchAll(/(?=([a-z]{2}))/g)) seen.add(m[1]);
  if (seen.size < 256) return null;
  return signal("lost-slug", "soft_404", "requested name absent and its spelling is unusual across the page");
}

/** Distinct paths in this document's same-host navigation. */
function linkedPaths(reader, page, host, requested) {
  const paths = new Set();
  for (const tag of finditer(LINK_TAG, reader.shown)) {
    const href = strip(unescape(attrMap(tag[1]).href || ""));
    if (!href || /^[?#]/.test(href)) continue;
    let link;
    try {
      link = parts(urljoin(page, href));
    } catch (e) {
      continue;
    }
    if (link && link[0] === host) {
      const path = rstripChars(link[1], "/");
      // Sort and jump links on the current document can echo any path.
      if (path && (path !== requested || !(link[3] || href.includes("#")))) paths.add(path);
    }
  }
  return [...paths];
}

function unlinkedName(url, page, reader) {
  const was = parts(pyStr(url)), at = parts(page);
  if (!was || !at || !was[0] || was[0] !== at[0] || was[3]) return null;
  const path = rstripChars(was[1], "/");
  const parent = path.substring(0, path.lastIndexOf("/"));
  const leaf = path.slice(path.lastIndexOf("/") + 1);
  const original = rstripChars(was[4], "/");
  if (!/^[a-z0-9._+-]{6,256}$/.test(leaf) || /[a-z][A-Z]/.test(original.slice(original.lastIndexOf("/") + 1))) return null;
  const stem = sub(PATH_EXT, "", leaf);
  const dest = rstripChars(at[1], "/");
  const moved = dest !== path;
  if ((at[3] && !moved) || (moved && (dest.includes(stem) || search(HOME_PATH, at[1])))) return null;
  const sibling = p => p.substring(0, p.lastIndexOf("/")) === parent;
  if (/^[0-9]+$/.test(leaf)) {
    if (reader.raw.includes(leaf) || at[3]) return null;
    const paths = linkedPaths(reader, page, was[0], path);
    const ids = paths.filter(sibling)
      .map(p => p.slice(p.lastIndexOf("/") + 1)).filter(n => /^[0-9]+$/.test(n));
    const replaced = paths.includes(dest) && sibling(dest) && ids.includes(dest.slice(dest.lastIndexOf("/") + 1));
    if ((ids.length >= 5 || replaced) && ids.every(n => leaf.length >= n.length + 2)) {
      return signal("lost-slug", "soft_404", "requested ID absent and longer than the linked IDs under this path");
    }
    return null;
  }
  if (/^[a-f0-9._+-]+$/.test(stem)) return null;
  const words = stem.match(/[a-z]+/g) || [];
  const triples = fragments(words, 3), quads = fragments(words, 4);
  if (triples.length < 5) return null;
  const supported = text => 8 * countIn(triples, text) > triples.length || 16 * countIn(quads, text) > quads.length;
  let visible = fold(reader.title + " " + reader.text);
  const echo = stem.replace(/[-_+]/g, " ");
  const reflected = echo !== stem && triples.length >= 8 && fold(reader.title).includes(echo);
  if (reflected) visible = visible.split(echo).join(" ");
  if (supported(visible) || words.some(w => w.length >= 5 && visible.includes(w))) return null;
  const paths = linkedPaths(reader, page, was[0], path);
  if (paths.length < 4 || paths.includes(path)) return null;
  const linked = paths.map(p => p.startsWith(path + "/") ? p.slice(path.length) : p).join(" ");
  if (supported(linked) || (reflected && triples.some(g => visible.includes(g) || linked.includes(g)))) return null;
  const sample = cpSlice(reader.text, 3000);
  const latin = (sample.match(LATIN_LETTER) || []).length >= LATIN_SHARE * (sample.match(ANY_LETTER) || []).length;
  if (!latin) {
    if (paths.length < 32 || fragments(linked.match(/[a-z]+/g) || [], 3).length < 128) return null;
    const markup = fold(reader.markup).split(stem).join(" ");
    if (3 * countIn(triples, markup) >= triples.length) return null;
  }
  if (reflected || paths.length < 32) {
    if (!moved && triples.length < 8 && paths.filter(sibling).length < 5) return null;
    const pairs = fragments(words, 2);
    if ([linked, visible].some(text => 2 * countIn(pairs, text) > pairs.length)) return null;
  }
  if (reflected) return signal("lost-slug", "soft_404", "requested name only echoed and unlike the site's linked paths");
  return signal("lost-slug", "soft_404", "requested name missing and unlike the site's linked paths");
}

function namedLanding(url, finalUrl, title) {
  const [was, at] = addresses(url, finalUrl);
  if (!was || !at || was[3] || at[3] || search(SEARCH_PATH, was[1])) return false;
  const path = rstripChars(was[1], "/");
  const parent = path.substring(0, path.lastIndexOf("/"));
  const name = path.slice(path.lastIndexOf("/") + 1).replace(/[-_]/g, "");
  if (!/^[a-z]{5,100}$/.test(name)) return false;
  if (was[0] !== at[0] && name === at[0].split(".")[0].replace(/-/g, "")) return true;
  const lead = fold(title).split(/[|:/]| - /, 1)[0];
  return parent === rstripChars(at[1], "/") && name === lead.replace(/[-_ ']/g, "");
}

function searchTerms(was, at, asked) {
  let terms = [];
  for (const p of [was, at]) {
    if (!p) continue;
    for (const [k, v] of p[2]) if (SEARCH_KEYS.includes(k.toLowerCase()) && strip(v)) terms.push(strip(v).toLowerCase());
  }
  if (!terms.length && search(SEARCH_PATH, asked[1])) {
    terms = asked[2].filter(([, v]) => fullmatch(QUERY_WORDS_FULL, strip(v))).map(([, v]) => strip(v).toLowerCase());
  }
  return terms;
}
const QUERY_WORDS_FULL = new RegExp(`^(?:[${require("./pyre").LETTER}][${require("./pyre").WORD} -]*)$`, "u");

function fullmatch(re, s) {
  return re.test(s);
}

function searchAnswered(signals, raw, title, reader, url, finalUrl) {
  if (!signals.every((x) => NOT_FOUND_WORDS.has(x.id) && !x.detail.includes("404"))) return false;
  title = title.toLowerCase();
  if (url || finalUrl) {
    const [was, at, asked] = addresses(url, finalUrl);
    const terms = asked !== null ? searchTerms(was, at, asked) : [];
    return terms.length > 0 && (title.includes(terms[0]) || reader.text.toLowerCase().includes(terms[0]));
  }
  for (const tag of finditer(INPUT_TAG, raw)) {
    const name = search(INPUT_NAME, tag[0]);
    const value = search(INPUT_VALUE, tag[0]);
    const term = value ? strip(unescape(value[2])).toLowerCase() : "";
    if (term && name && SEARCH_KEYS.includes(name[1].toLowerCase()) && title.includes(term)) return true;
  }
  return false;
}

function okDoubt(result, reader, raw, url, finalUrl, content) {
  let was = null;
  let at = null;
  let asked = null;
  if (url || finalUrl) [was, at, asked] = addresses(url, finalUrl);
  if (asked !== null) {
    const terms = searchTerms(was, at, asked);
    if (terms.length) {
      const term = terms[0];
      const low = reader.text.toLowerCase();
      const first = low.indexOf(term);
      if (first < 0 || low.indexOf(term, first + term.length) < 0) {
        if (!low.includes(term) || !showsResults(term, result.title.toLowerCase(), low)) return true;
      }
    }
    if (!search(HOME_PATH, asked[1])) {
      const canonical = result.canonical_url ? parts(result.canonical_url) : null;
      if (canonical !== null && search(HOME_PATH, canonical[1]) && canonical[0] === asked[0]) return true;
      if ((search(LOGIN_PATH, (at || asked)[1]) || search(LOGIN_TITLE, result.title)) && reader.passwordInputs) return true;
      const words = !asked[3] ? pathWords(asked[4]) : [];
      if (words.length) {
        const same = asked[0] + "\u0000" + rstripChars(asked[1], "/");
        const elsewhere = [at, canonical].filter((p) => p !== null && p[0] + "\u0000" + rstripChars(p[1], "/") !== same)
          .map((p) => fold(unquote(p[0] + p[4])));
        if (elsewhere.length && !elsewhere.some((e) => words.some((w) => e.includes(w)))) return true;
        if (wordsMissing(words, result, reader)) return true;
      }
    }
  }
  const least = result.text_length;
  if (content) return false;
  let rawLen = -1;
  if (least < SHELL_TEXT && reader.scripts >= FRAME_SCRIPTS && raw.length >= SHELL_MARKUP) {
    const enough = raw.length >= 2 * SHELL_MARKUP || (rawLen = cpLen(raw)) >= SHELL_MARKUP;
    if (enough && !showsContent(raw, 1)) return true;
  }
  if (least >= HEAVY_TEXT || reader.scripts < HEAVY_SCRIPTS) return false;
  const heavyBound = HEAVY_RATIO * least;
  if (raw.length <= heavyBound) return false;
  if (raw.length <= 2 * heavyBound) {
    if (rawLen < 0) rawLen = cpLen(raw);
    if (rawLen <= heavyBound) return false;
  }
  return !showsContent(raw, 1);
}

/** A string copied out of the page: a piece cut from a long string keeps the whole string alive in V8 (a result held
 * in a list held its page: 2.4 GB for 10,000 results); joining it to a space and cutting that off makes a copy of the
 * piece only. null and short strings pass as they are. */
function own(s) {
  return typeof s === "string" && s.length > 12 ? (" " + s).slice(1) : s;
}

function finish(result, status, sent, packed, kind, facts, now) {
  result.content_kind = kind;
  [result.canonical_url, result.meta_refresh, result.script_count] = facts;
  result.canonical_url = own(result.canonical_url);
  result.meta_refresh = own(result.meta_refresh);
  result.retry_after = retryAfter(sent, now);
  const verdict = result.verdict;
  if (verdict === "not_html") {
    result.action = packed ? "decompress" : "drop";
    result.confidence = "high";
    return result;
  }
  if (verdict === "http_error") {
    if ([401, 403, 407, 451].includes(status)) result.action = "stop";
    else if ([408, 425, 429].includes(status) || (status || 0) >= 500) result.action = later(result.retry_after);
    else result.action = "drop";
    const long5xx = (status || 0) >= 500 && result.text_length > DEFAULT_MAX_TEXT;
    result.confidence = long5xx ? "medium" : "high";
    return result;
  }
  result.action = VERDICT_ACTION[verdict];
  if (verdict === "soft_block" && result.signals.every((x) => x.category !== "soft_block" || TEMPORARY.has(x.id))) {
    result.action = later(result.retry_after); // down for now, not a refusal
  }
  if (verdict === "ok") {
    result.confidence = result.text_length > DEFAULT_MAX_TEXT && result.title ? "high" : "medium";
    return result;
  }
  const tlen = result.text_length;
  const signals = result.signals;
  const levels = {};
  for (const x of signals) levels[x.id] = signalConfidence(x, tlen, signals);
  let top = null;
  for (const x of signals) {
    if (x.category !== verdict) continue;
    if (top === null || RANK[levels[x.id]] > RANK[top]) top = levels[x.id];
  }
  if (top === "medium") {
    const vendor = signals.some((x) => x.category === verdict && x.vendor && levels[x.id] === "medium");
    const agree = new Set(signals.filter((x) => levels[x.id] !== "low" || (x.category === verdict && !vendor)).map((x) => x.id));
    if (agree.size >= 2) top = "high";
  }
  result.confidence = top;
  return result;
}

/** Validate one rule and compile it; throws naming the rule. */
function checkRule(s, n, defaultId) {
  const where = `signature #${n + 1} (${s && typeof s === "object" ? s.id || "no id" : String(s)})`;
  if (!s || typeof s !== "object" || typeof s.pattern !== "string" || !s.pattern) throw new Error(`${where}: needs a non-empty 'pattern'`);
  if (!PRIORITY.includes(s.category)) throw new Error(`${where}: 'category' must be one of ${PRIORITY.join(", ")}`);
  const inn = s.in === undefined ? "text" : s.in;
  if (!["title", "text", "html", "header", "heading"].includes(inn)) throw new Error(`${where}: 'in' must be title, text, html, header or heading`);
  const out = Object.assign({}, s);
  if (inn === "header") {
    if (typeof s.header !== "string" || !strip(s.header)) throw new Error(`${where}: a header rule needs 'header'`);
    out._header = strip(s.header).toLowerCase();
  }
  try {
    const pat = s.regex ? s.pattern : escape(s.pattern);
    out._rx = rx(pat, "i", "");
    out._low = inn !== "html" && inn !== "header" ? lowPrefilter(pat, "i") : null;
  } catch (e) {
    throw new Error(`${where}: bad regex (${e.message})`);
  }
  if (out.id === undefined) out.id = defaultId;
  return out;
}

function namesOf(values) {
  return typeof values === "string" ? new Set([values]) : new Set(values);
}

/** Load the rule list (the bundled one, or a list of rule objects), with extra rules and ids left out. */
function loadSignatures({ signatures, extraSignatures, disableIds } = {}) {
  let raw = signatures === undefined || signatures === null ? require("../signatures.json") : signatures;
  let sigs = Array.isArray(raw) ? raw : raw && raw.signatures;
  if (!Array.isArray(sigs)) throw new Error("signatures: expected a list, or an object with a 'signatures' list");
  sigs = sigs.map((s, n) => checkRule(s, n, `rule-${n + 1}`));
  if (extraSignatures !== undefined && extraSignatures !== null) {
    const extra = Array.isArray(extraSignatures) ? extraSignatures : extraSignatures.signatures;
    if (!Array.isArray(extra)) throw new Error("signatures: expected a list, or an object with a 'signatures' list");
    const at = new Map(sigs.map((s, i) => [s.id, i]));
    extra.forEach((s0, n) => {
      const s = checkRule(s0, n, `extra-${n + 1}`);
      if (at.has(s.id)) sigs[at.get(s.id)] = s;
      else {
        at.set(s.id, sigs.length);
        sigs.push(s);
      }
    });
  }
  if (disableIds !== undefined && disableIds !== null) {
    const off = namesOf(disableIds);
    sigs = sigs.filter((s) => !off.has(s.id));
  }
  return sigs;
}

let DEFAULT = null;

function startsWithBytes(b, prefix) {
  if (b.length < prefix.length) return false;
  return prefix.every((x, i) => b[i] === x);
}

/** Refuse only what used to crash checkPage (wrong-typed options), with a message naming the option; whatever 0.5 took stays. */
function checkOptions(opts) {
  const m = opts.minText;
  if (m !== undefined) {
    try {
      void (m <= 0); // 0.5 coerced numeric strings, null, arrays and objects like a comparison does; a Symbol threw
    } catch (e) {
      throw new TypeError("min_text must be a number");
    }
  }
  const iterable = (v) => v !== null && v !== undefined && typeof v[Symbol.iterator] === "function";
  const s = opts.signatures;
  if (s !== undefined && s !== null && !iterable(s)) throw new TypeError("signatures must be a list of rules");
  for (const [name, v] of [["disable_ids", opts.disableIds], ["allow_categories", opts.allowCategories]]) {
    if (v === undefined || v === null || typeof v === "string") continue;
    if (!iterable(v)) throw new TypeError(`${name} must be a string or a list of strings`);
  }
}

/**
 * Return a verdict for one HTML page, as a plain object with the keys of Python's PageResult.to_dict().
 * html: a string, or the raw bytes (Buffer / Uint8Array). Options: status, headers, url, finalUrl, minText, signatures,
 * disableIds, allowCategories, now (epoch ms for Retry-After dates; default Date.now()), expect (what a good page must
 * contain: a string, a list of strings, a RegExp, or { all, any, pattern, keys }; see docs/expect.md).
 */
function checkPage(html, opts = {}) {
  checkOptions(opts);
  const expect = opts.expect === undefined || opts.expect === null ? null : require("./expect").prepare(opts.expect);
  const minText = opts.minText === undefined ? 150 : opts.minText;
  const url = opts.url === undefined ? null : opts.url;
  const finalUrl = opts.finalUrl === undefined ? null : opts.finalUrl;
  const disableIds = opts.disableIds === undefined ? null : opts.disableIds;
  const now = opts.now === undefined ? Date.now() : opts.now;
  const off = disableIds !== null ? namesOf(disableIds) : new Set();
  let allowed = null;
  if (opts.allowCategories !== undefined && opts.allowCategories !== null) {
    allowed = namesOf(opts.allowCategories);
    const bad = Array.from(allowed).filter((c) => !PRIORITY.includes(c)).map((c) => `'${c}'`).sort();
    if (bad.length) throw new Error(`unknown category ${bad.join(", ")}: valid ones are ${PRIORITY.join(", ")}`);
  }
  let signatures = opts.signatures;
  if (signatures === undefined || signatures === null) {
    if (DEFAULT === null) DEFAULT = loadSignatures();
    signatures = DEFAULT;
  } else if (signatures.length && !signatures[0]._rx) signatures = loadSignatures({ signatures });
  const status = statusOf(opts.status);
  const sent = headersOf(opts.headers);
  const enc = sent.get("content-encoding") || "";
  let packed = !!search(PACKED_HEADER, enc);
  const bytes = asBytes(html);
  if (bytes) {
    let b = bytes;
    packed = packed || PACKED_START.some((p) => startsWithBytes(b, p));
    if (enc.toLowerCase().includes("deflate") && b[0] !== 0x78) {
      try {
        b = zlib.inflateRawSync(b);
      } catch (e) { /* kept as received */ }
    }
    html = decode(b, sent.has("content-type") ? sent.get("content-type") : null);
  }
  const raw = html || "";
  const result = {
    get ok() { return this.verdict === "ok"; },
    verdict: "ok", reason: "no block signal found", vendor: null, title: "", text_length: 0, signals: [], action: "",
    confidence: "", retry_after: null, content_kind: "", canonical_url: null, meta_refresh: null, script_count: 0,
  };
  const document = isDocument(raw);
  const binary = !document && looksBinary(raw);
  if (document || binary) {
    const kind = document ? "document" : packed ? "compressed" : "binary";
    const evidence = transport(signatures, sent, status, off, allowed);
    if (evidence) Object.assign(result, evidence);
    else if (document) result.reason = "a whole document (PDF or office file), not an HTML page";
    else {
      result.verdict = "not_html";
      result.reason = "binary or compressed data, not an HTML page";
    }
    finish(result, status, sent, packed, kind, [null, null, 0], now);
    if (document && result.ok) result.confidence = "high";
    return expect === null ? result : require("./expect").apply(result, expect, raw);
  }

  const data = isData(raw, sent.get("content-type") || "");
  const reader = new Page(raw);
  const title = reader.title;
  const tlen = reader.textLength;
  // cpSlice walks only as far as the cut, so a huge title is never fully scanned; shorter titles come back whole.
  const scanned = cpSlice(title, TITLE_SCAN);
  let both = null;
  let scannedLow = null;
  let bothLow = null;
  let headsLow = null;
  let signals = [];
  let heads = null;
  for (const s of signatures) {
    const where = s.in === undefined ? "text" : s.in;
    const maxText = s.max_text === undefined ? DEFAULT_MAX_TEXT : s.max_text;
    if (data && where === "html") continue; // Keep wording checks, skip markup inside values.
    if (where === "header") {
      const value = sent.size ? sent.get(s._header || strip(String(s.header || "")).toLowerCase()) : undefined;
      if (value !== undefined && search(s._rx, value)) {
        signals.push(signal(s.id, s.category, `header: "${s.header}: ${cpSlice(value, 80)}"`, s.vendor === undefined ? null : s.vendor));
      }
      continue;
    }
    if (tlen > maxText) continue;
    if (where === "heading") {
      if (heads === null) heads = reader.headings;
      if (s._low) {
        if (headsLow === null) headsLow = heads.map((h) => h.toLowerCase());
        for (let i = 0; i < heads.length; i++) {
          if (s._low.test(headsLow[i]) && search(s._rx, heads[i])) {
            signals.push(signal(s.id, s.category, `heading: "${cpSlice(heads[i], 80)}"`, s.vendor === undefined ? null : s.vendor));
            break;
          }
        }
      } else {
        for (const head of heads) {
          if (search(s._rx, head)) {
            signals.push(signal(s.id, s.category, `heading: "${cpSlice(head, 80)}"`, s.vendor === undefined ? null : s.vendor));
            break;
          }
        }
      }
      continue;
    }
    let hay;
    if (where === "title") {
      if (s._low) {
        if (scannedLow === null) scannedLow = scanned.toLowerCase();
        if (!s._low.test(scannedLow)) continue;
      }
      hay = scanned;
    } else if (where === "text") {
      if (both === null) both = `${scanned} ${reader.text}`;
      if (s._low) {
        if (bothLow === null) bothLow = both.toLowerCase();
        if (!s._low.test(bothLow)) continue;
      }
      hay = both;
    } else {
      hay = raw;
    }
    let m = search(s._rx, hay);
    if (m && SHORT_MARKERS.has(s.id)) m = vendorMatch(s, reader, raw);
    if (m && WIDGET_IDS.has(s.id)) m = widgetGate(s._rx, reader.markup); // read again in the markup a browser reads
    if (m) signals.push(signal(s.id, s.category, `${where}: "${cpSlice(m[0], 80)}"`, s.vendor === undefined ? null : s.vendor));
  }

  if (data) {
    Object.assign(result, responseVerdict(signals, status, off, allowed));
    result.text_length = tlen;
    finish(result, status, sent, packed, "data", [null, null, 0], now);
    return expect === null ? result : require("./expect").apply(result, expect, raw);
  }

  if (title.toLowerCase() === "radware block page" && (signals.some(x => x.id === "hcaptcha-widget")
      || /\b(?:src|href)\s*=\s*["'](?:https?:)?\/\/(?:[a-z0-9-]+\.)*radware\.com\//i.test(reader.markup))) {
    signals.unshift(signal("radware-block", "captcha", 'title: "Radware Block Page"', "Radware"));
  }
  if (url || finalUrl) signals.push(...addressSignals(url, finalUrl));
  if (status === 429) signals.push(signal("http-429", "rate_limited", "status 429"));
  const captcha = () => signals.some((x) => x.category === "captcha");
  const passwords = tlen < 1500 || captcha() ? reader.passwordInputs : 0;
  if (passwords >= 2 || (passwords && tlen >= LOGIN_SIDE_TEXT && captcha() && reader.textOutsideForms >= LOGIN_SIDE_TEXT)) {
    signals = signals.filter((x) => !FORM_GUARDS.has(x.id)); // a vendor's gate, a header or a captcha title stays
  } else if (tlen < 1500 && passwords && (tlen < LOGIN_SIDE_TEXT || reader.textOutsideForms < LOGIN_SIDE_TEXT)) {
    signals = signals.filter((x) => !FORM_GUARDS.has(x.id)); // the captcha box guards the login form
    signals.push(signal("password-form", "login_wall", `password field, only ${tlen} chars of text`));
  }
  const appShell = minText <= tlen && tlen < SHELL_TEXT && reader.scripts >= SHELL_SCRIPTS && reader.notRendered;
  const filled = !!raw && !isspace(raw);
  let kind = filled ? "html" : "empty";
  if (!filled && status !== null && status >= 400) {
    // An error status with nothing under it: the status says it all (http_error below), not an empty page.
  } else if (tlen < minText || appShell) {
    let detail;
    if (!filled) detail = "the response is empty";
    else if (reader.mountPoint || reader.scripts) detail = `${tlen} chars of text, ${reader.scripts} scripts: an app that never rendered`;
    else detail = `only ${tlen} chars of visible text`;
    signals.push(signal("too-little-text", "empty_shell", detail));
  } else if (tlen < MAIN_PAGE_TEXT && reader.scripts) {
    const inside = reader.mainEmpty(minText, tlen);
    if (inside !== null) {
      signals.push(signal("main-empty", "empty_shell",
        `only ${inside} chars of text inside <main> (${tlen} on the page, ${reader.scripts} scripts): the content never rendered`));
    } else if (reader.scripts >= FRAME_SCRIPTS) {
      const outside = reader.frameOnly(tlen);
      if (outside !== null) {
        signals.push(signal("frame-only", "empty_shell", `only ${outside} chars of text outside header, menus and footer (${tlen} on the page, `
          + `${reader.scripts} scripts): the content never rendered`));
      }
    }
  }
  if (signals.length && (disableIds !== null || (allowed && allowed.size))) {
    // What the caller turned off is gone before the test below: a disabled main-empty leaves room for not-rendered.
    signals = signals.filter((x) => !off.has(x.id) && (!(allowed && allowed.size) || !allowed.has(x.category)));
  }
  if (tlen >= minText && reader.scripts && !signals.some((x) => x.category === "empty_shell")) {
    const note = unrendered(reader, tlen);
    if (note) signals.push(signal("not-rendered", "empty_shell", `${note}, ${tlen} chars, ${reader.scripts} scripts`));
  }

  let canonical = null;
  let refresh = null;
  const head = reader.head();
  const hasCanonical = head.includes("anonical") || head.includes("ANONICAL");
  const hasRefresh = head.includes("efresh") || head.includes("EFRESH");
  // Require substantial paragraphs even on long pages. Keep CDN errors and check the requested address.
  let full5xx = !signals.length && status >= 500 && !(status >= 520 && status < 530)
    && !!title && tlen >= SURE_TEXT && showsContent(reader.shown)
    && !search(SERVER_ERROR, scanned) && !search(SERVER_ERROR, cpSlice(reader.text, SURE_TEXT))
    && !reader.headings.some((h) => search(SERVER_ERROR, h));
  const checkSlug = !signals.length && url && (status === null || (status >= 200 && status < 300) || full5xx);
  if (hasCanonical || hasRefresh || checkSlug) {
    let page;
    try {
      page = url && finalUrl ? urljoin(pyStr(url), pyStr(finalUrl)) : finalUrl || url ? pyStr(finalUrl || url) : "";
    } catch (e) {
      page = "";
    }
    if (hasCanonical) canonical = canonicalUrl(head, page);
    if (hasRefresh) refresh = metaRefresh(head, page);
    if (checkSlug && page) {
      const lost = lostSlug(url, page, canonical, reader) || unlinkedName(url, page, reader);
      if (lost && full5xx) full5xx = false;
      else if (lost) signals.push(lost);
    }
  }

  if (signals.length && (disableIds !== null || (allowed && allowed.size))) {
    signals = signals.filter((x) => !off.has(x.id) && (!(allowed && allowed.size) || !allowed.has(x.category)));
  }
  result.signals = signals;
  result.title = own(title);
  result.text_length = tlen;
  if (signals.length) {
    const cats = new Set(signals.map((x) => x.category));
    const top = PRIORITY.find((c) => cats.has(c));
    const inTop = signals.filter((x) => x.category === top);
    result.verdict = top;
    result.reason = `${inTop[0].id} (${inTop[0].detail})`;
    const v = inTop.find((x) => x.vendor);
    result.vendor = v ? v.vendor : null;
    if (top === "soft_404" && (status === null || status < 400) && searchAnswered(signals, raw, title, reader, url, finalUrl)) {
      result.verdict = "ok";
      result.vendor = null;
      result.reason = `a search that found nothing (${inTop[0].id} (${inTop[0].detail}))`;
    } else if (signals.length === 1 && signals[0].id === "redirect-home" && url && finalUrl
        && (status === null || (status >= 200 && status < 300)) && namedLanding(url, finalUrl, title)) {
      result.verdict = "ok";
      result.vendor = null;
      result.reason = "the landing page matches the requested name";
    }
  } else if (status !== null && status >= 400) {
    result.verdict = "http_error";
    result.reason = `HTTP status ${status}`;
  }
  finish(result, status, sent, packed, kind, [canonical, refresh, reader.scripts], now);
  if (full5xx && !okDoubt(result, reader, raw, url, finalUrl, true)) {
    result.verdict = "ok";
    result.confidence = "low";
    result.action = "keep";
    result.reason = `error status over a full page (HTTP ${status})`;
  }
  let content = false;
  if (result.confidence === "medium" && result.verdict === "ok" && tlen >= SURE_TEXT && title && showsContent(raw)) {
    result.confidence = "high";
    content = true;
  }
  if (result.confidence === "high" && result.verdict === "ok"
      && (result.signals.length || okDoubt(result, reader, raw, url, finalUrl, content))) {
    result.confidence = "medium";
  } else if (result.verdict === "empty_shell" && result.confidence === "high" && tlen > 0 && tlen < SURE_EMPTY_TEXT
      && (status === null || status < 400) && result.signals.every((x) => x.id === "too-little-text") && search(WAY_ON, raw)) {
    result.confidence = "low";
  }
  if (result.verdict === "empty_shell" && !reader.scripts) {
    // No script at all: a browser would show the same page. A temporary status (202: accepted, not ready): try again
    // later; else drop it.
    const temporary = status !== null && ([202, 408, 425, 429].includes(status) || status >= 500);
    result.action = temporary ? later(result.retry_after) : "drop";
  }
  if (opts._handover) opts._handover.reader = reader; // site memory reuses the text read here
  return expect === null ? result : require("./expect").apply(result, expect, raw);
}

module.exports = {
  checkPage, loadSignatures, VERDICTS, PRIORITY, transport, finish,
  // internal, for memory.js and api.js
  Page, parts, squash, pyStr, search, signal, asBytes, statusOf, headersOf, looksBinary, retryAfter, startsWithBytes,
  HOME_PATH, LOGIN_TITLE, PACKED_HEADER, PACKED_START,
  // and for answer.js
  addresses, termKept, INPUT_NAME, INPUT_TAG, INPUT_VALUE, NO_RESULTS,
};
