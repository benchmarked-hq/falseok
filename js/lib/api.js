"use strict";
// API check: is this "200 OK" JSON answer the data, or an error, a block page or nothing at all? Same verdicts as
// checkPage; reads only the top-level object and one level down in an envelope key, never data rows.
const { checkPage, transport, finish, pyStr, search, signal, asBytes, statusOf, headersOf, looksBinary, retryAfter, startsWithBytes,
  LOGIN_TITLE, PACKED_HEADER, PACKED_START } = require("./page");
const { decode } = require("./decode");
const { rx } = require("./pyre");
const { cpLen, cpSlice, strip } = require("./text");
const { loads: pyLoads, dumps, floatRepr, JSONDecodeError } = require("./pyjson");
const { pyLower } = require("./memory");

/** JSON loads, with JSON nested too deep reported as unparseable JSON (as Python's check does), never thrown as a RangeError. */
function loads(text) {
  try {
    return pyLoads(text);
  } catch (e) {
    if (e instanceof RangeError) throw new JSONDecodeError("nested too deep", text, 0);
    throw e;
  }
}

const ENVELOPE = ["response", "result", "meta", "status", "header", "body"];
const TEXT_KEYS = ["message", "msg", "error_description", "error_message", "errorMessage", "detail", "title", "reason",
  "description", "errmsg", "error"];
const WORD_KEYS = [...TEXT_KEYS, "type", "code", "error_code", "errorCode", "status"];
const ERROR_FIELDS = ["error", "errors", "error_code", "errorCode", "error_message", "errorMessage", "message", "msg",
  "detail", "reason"];
const CODE_KEYS = ["status", "code", "statusCode", "status_code", "httpStatus", "http_status", "errorCode", "error_code"];
const RETRY_KEYS = ["retry_after", "retryAfter", "retry-after", "retry_after_seconds", "retryAfterSeconds"];
const COUNT_KEYS = new Set(["total", "count", "total_count", "totalCount", "totalResults", "total_results", "totalItems",
  "total_items", "size", "length", "num_results", "numResults", "found", "nbHits", "hits_total"]);
const PAGING_KEYS = new Set(["page", "pages", "per_page", "perPage", "page_size", "pageSize", "limit", "offset", "start",
  "next", "previous", "prev", "cursor", "next_cursor", "nextCursor", "has_more", "hasMore", "has_next", "hasNext",
  "total_pages", "totalPages", "took", "timed_out", "query", "q", "success", "ok", "status", "message", "error", "errors",
  "code", "version", "api_version", "kind", "type", "object", "url", "self"]);
const META_KEYS = new Set(["meta", "links", "_links", "pagination", "paging", "_meta", "page_info", "pageInfo", "headers", "params"]);
const COLLECTION_KEYS = new Set(["data", "results", "result", "items", "records", "rows", "hits", "entries", "list", "objects",
  "nodes", "edges", "value", "values", "content", "products", "docs", "documents", "elements", "response", "payload"]);

const HIJACK = rx(String.raw`\A(?:\)\]\}'?,?|while\s*\(\s*1\s*\)\s*;|for\s*\(\s*;\s*;\s*\)\s*;)\s*`, "", "");
const JSONP = rx(String.raw`\A(?:/\*\*/\s*)?[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*\s*\((.*)\)\s*;?\s*\Z`, "s", "");
const HTML = rx(String.raw`<(?:!doctype\s+html|html|head|body|title|meta|div|script|h1|p|center|pre|style|iframe|noscript)`
  + String.raw`(?=[\s/>])`, "i", "");
const CAPTCHA = rx("captcha|turnstile", "i", "");
const CHALLENGE = rx(String.raw`\bchallenge\b|\bbot (?:detection|protection)\b|verify (?:that )?you are (?:a )?human|`
  + "are you a robot", "i", "");
const RATE = rx(String.raw`\brate[ _-]?limit|\bquota\b|throttl|too many requests|limit exceeded|\brequests? limit`, "i", "");
const AUTH = rx(String.raw`unauthori[sz]ed|unauthenticated|not authenticated|\bauth(?:entication)? required|\blog ?in\b|`
  + String.raw`\bsign ?in\b|\btoken\b|not authed|invalid auth|api[ _-]?key|credential|session (?:expired|invalid)`, "i", "");
const DENIED = rx(String.raw`forbidden|access denied|permission|not allowed|\bblocked\b|\bbanned\b|\bdenied\b`, "i", "");
const NOT_FOUND = rx(String.raw`not[ _-]?found|no such|does not exist|doesn't exist|unknown (?:endpoint|resource|route)`, "i", "");
const RETRY_TEXT = /^[0-9]+(?:\.[0-9]+)?$/; // Python's re.fullmatch(r"\d+(?:\.\d+)?", ..., re.ASCII)
const BAD_STATUS = new Set(["error", "fail", "failed", "failure"]);

// Python values here: null, booleans, BigInt (int), Number (float), strings, arrays (list) and Map (dict).
const isDict = (v) => v instanceof Map;
const isNum = (v) => typeof v === "bigint" || typeof v === "number";
const get = (d, k) => (d.has(k) ? d.get(k) : null);
/** Python `v in (None, [], {}, "")`. */
const blank = (v) => v === null || v === "" || (Array.isArray(v) && !v.length) || (isDict(v) && !v.size);
/** Python `v not in (None, "", [], {}, False, 0)`. */
const filled = (v) => !(blank(v) || v === false || v === 0n || v === 0);

/** A JS value given by the caller in Python's shapes: integral numbers become int, objects dicts. Inside a Map (the
 * shape pyjson's loads gives, where int is already BigInt) a Number stays a float, so `0.0` reads as in Python. */
function toPy(v, typed = false) {
  if (typeof v === "number") return Number.isInteger(v) && !typed ? BigInt(v) : v;
  if (Array.isArray(v)) return v.map((x) => toPy(x, typed));
  if (v instanceof Map) return new Map(Array.from(v, ([k, x]) => [k, toPy(x, true)]));
  if (v && typeof v === "object") return new Map(Object.entries(v).map(([k, x]) => [k, toPy(x)]));
  return v === undefined ? null : v;
}

/** Python str() of a JSON value inside a message. */
function show(v) {
  return typeof v === "number" ? floatRepr(v) : pyStr(v);
}

/** A whole number from a number or a string of three ASCII digits 0-9; null otherwise, booleans too. */
function toInt(v) {
  if (typeof v === "boolean") return null;
  if (typeof v === "bigint") return v;
  if (typeof v === "number" && Number.isInteger(v)) return BigInt(v);
  if (typeof v === "string") {
    const s = strip(v);
    if (/^[0-9]{3}$/.test(s)) return BigInt(s);
  }
  return null;
}

/** An HTTP-like error code (400-599) from the usual keys of this object; a string counts only as `status`. */
function codeOf(d) {
  if (!isDict(d)) return null;
  for (const key of CODE_KEYS) {
    const v = get(d, key);
    if (typeof v === "string" && key !== "status") continue;
    const n = toInt(v);
    if (n !== null && n >= 400n && n <= 599n) return n;
  }
  return null;
}

/** The error's own words in this object, joined (at most a few hundred characters). */
function wordsOf(d) {
  const parts = [];
  for (const key of WORD_KEYS) {
    const v = get(d, key);
    if (typeof v === "string" && strip(v)) parts.push(cpSlice(strip(v), 200));
    else if (isDict(v)) {
      for (const x of [get(v, "message"), get(v, "type"), get(v, "code"), get(v, "reason")]) {
        if (typeof x === "string" && strip(x)) parts.push(cpSlice(strip(x), 200));
      }
    }
  }
  return cpSlice(parts.join(" | "), 600);
}

/** High for success: false (or ok: false) together with an error field; else `otherwise`. */
function pair(d, otherwise) {
  if (get(d, "success") === false || get(d, "ok") === false) {
    if (ERROR_FIELDS.some((k) => filled(get(d, k)))) return "high";
  }
  return otherwise;
}

/**
 * Seconds to wait from a retry-after field of the body, if one says so (ASCII digits only in a string); a value that is
 * not finite as a float (1e999, an int past 1e308) counts as absent, like Python.
 */
function retryField(...objs) {
  for (const o of objs) {
    if (!isDict(o)) continue;
    for (const key of RETRY_KEYS) {
      const v = get(o, key);
      let n = null;
      if (isNum(v) && v >= 0) n = Number(v);
      else if (typeof v === "string" && RETRY_TEXT.test(strip(v))) n = Number(strip(v));
      if (n !== null && Number.isFinite(n)) return n;
    }
  }
  return null;
}

/** One result with every field checkApi sets (the page-only fields stay empty). */
function result(verdict, reason, signals, sent, kind, action, confidence, now, length = 0, retry = null) {
  return { get ok() { return this.verdict === "ok"; }, verdict, reason, vendor: null, title: "", text_length: length, signals, action, confidence,
    retry_after: retry !== null ? retry : retryAfter(sent, now), content_kind: kind, canonical_url: null,
    meta_refresh: null, script_count: 0 };
}

/** Map an error (its code and its words) to the closest page verdict, with its action. */
function error(code, words, found, sent, kind, confidence, where, now, length = 0, data = null) {
  const bareStatus = !found.length && !words;
  if (!found.length) found = [["api-http-status", code !== null ? `status ${code}` : "error status"]];
  if (words) words = words.replace(/_/g, " ");
  const n = code === null ? null : Number(code);
  let verdict;
  let action;
  if (bareStatus) [verdict, action] = ["http_error", "drop"]; // checked applies the shared HTTP decision
  else if (search(CAPTCHA, words)) [verdict, action] = ["captcha", "stop"];
  else if (search(CHALLENGE, words)) [verdict, action] = ["challenge", "stop"];
  else if (n === 429 || search(RATE, words)) [verdict, action] = ["rate_limited", "backoff"];
  else if (n === 401 || n === 407) [verdict, action] = ["login_wall", "stop"];
  else if (n === 403) [verdict, action] = [search(AUTH, words) && !search(DENIED, words) ? "login_wall" : "soft_block", "stop"];
  else if (n === 404 || n === 410) [verdict, action] = ["soft_404", "drop"];
  else if (n === null && (search(AUTH, words) || search(LOGIN_TITLE, words))) [verdict, action] = ["login_wall", "stop"];
  else if (n === null && search(DENIED, words)) [verdict, action] = ["soft_block", "stop"];
  else if (n === null && search(NOT_FOUND, words)) [verdict, action] = ["soft_404", "drop"];
  else {
    verdict = "http_error";
    action = n === null || n >= 500 || n === 408 || n === 425 ? "retry" : "drop";
  }
  let retry = retryField(where, isDict(where) ? get(where, "error") : null, data);
  if (retry === null) retry = retryAfter(sent, now);
  if (verdict === "http_error" && action === "retry" && retry !== null) action = "backoff";
  const signals = found.map(([id, detail]) => signal(id, verdict, detail));
  const said = words ? `: ${cpSlice(words, 120)}` : "";
  return result(verdict, `${found[0][0]} (${found[0][1]}${said})`, signals, sent, kind, action, confidence, now, length, retry);
}

/** True for an answer that holds nothing: null, "", [], {}, or an object of empty collections, zero counts and paging. */
function empty(v, depth) {
  if (blank(v)) return true;
  if (!isDict(v) || depth > 2) return false;
  let saw = false;
  for (const [key, val] of v) {
    if (META_KEYS.has(key)) continue;
    if (Array.isArray(val)) {
      if (val.length) return false;
      saw = true;
    } else if (isDict(val)) {
      if (!empty(val, depth + 1)) return false;
      saw = true;
    } else if (COLLECTION_KEYS.has(key) && val === null) saw = true;
    else if (COUNT_KEYS.has(key)) {
      if (positive(val)) return false;
    } else if (!PAGING_KEYS.has(key)) return false;
  }
  return saw;
}

/** An error envelope in this object: [signal id, detail, code, words, confidence, the object with the words] or null. */
function envelope(d, ctype) {
  const st = toInt(get(d, "status"));
  const bad = st !== null && st >= 400n ? st : null;
  if (ctype.includes("problem+json") || (bad && (d.has("title") || d.has("type") || d.has("detail")))) {
    return ["api-problem-details", `problem details${bad ? `, status ${bad}` : ""}`, bad, wordsOf(d), "high", d];
  }
  const errors = get(d, "errors");
  if ((Array.isArray(errors) || isDict(errors)) && !blank(errors)) {
    const first = Array.isArray(errors) ? errors[0] : errors;
    const sub = isDict(first) ? first : new Map([["message", first]]);
    const inner = codeOf(sub);
    const data = get(d, "data");
    const partial = d.has("data") && data !== null && !empty(data, 1);
    const n = Array.isArray(errors) ? errors.length : errors.size;
    const detail = `${n} error${n !== 1 ? "s" : ""}` + (partial ? " beside partial data" : "");
    return ["api-errors", detail, inner, wordsOf(sub) || wordsOf(d), partial ? "low" : "medium", sub];
  }
  const err = get(d, "error");
  const asInt = toInt(err);
  if (asInt !== null && !(err === 0n || err === 0)) {
    const inner = asInt >= 400n && asInt <= 599n ? asInt : codeOf(d);
    return ["api-error-field", `error: ${show(err)}`, inner, wordsOf(d), pair(d, "medium"), d];
  }
  if (err === true || (typeof err === "string" && strip(err)) || (isDict(err) && err.size)) {
    const sub = isDict(err) ? err : d;
    let inner = isDict(err) ? codeOf(err) : null;
    inner = inner !== null ? inner : codeOf(d);
    const shown = typeof err === "string" ? "a text" : err === true ? "true" : "an object";
    const words = [wordsOf(sub), sub !== d ? wordsOf(d) : ""].filter(Boolean).join(" | ");
    return ["api-error-field", `error field (${shown})`, inner, words, pair(d, "medium"), d];
  }
  for (const key of ["success", "ok"]) {
    if (get(d, key) === false) return [`api-${key}-false`, `${key}: false`, codeOf(d), wordsOf(d), pair(d, "medium"), d];
  }
  const stText = get(d, "status");
  if (typeof stText === "string" && BAD_STATUS.has(pyLower(strip(stText)))) {
    return ["api-status-error", `status: ${cpSlice(stText, 20)}`, codeOf(d), wordsOf(d), "medium", d];
  }
  const inner = codeOf(d);
  if (inner !== null && inner >= 400n && get(d, "success") !== true && get(d, "ok") !== true) {
    const words = wordsOf(d);
    if (d.size <= 4 || wordsOf(new Map(Array.from(d).filter(([k]) => k !== "title")))) { // a title is no message
      if (!Array.from(d).some(([k, v]) => COLLECTION_KEYS.has(k) && !blank(v))) {
        return ["api-error-code", `code ${inner} in the body`, inner, words, words ? "medium" : "low", d];
      }
    }
  }
  return null;
}

/** The verdict for a parsed JSON value: an error envelope first, then an error status, then an empty answer. */
function judge(data, code, sent, ctype, emptyIsError, length, now) {
  let found = isDict(data) ? envelope(data, ctype) : null;
  if (found === null && isDict(data)) {
    for (const key of ENVELOPE) {
      const inner = get(data, key);
      if (isDict(inner)) {
        found = envelope(inner, ctype);
        if (found !== null) {
          found = [found[0], `${key}.${found[1]}`, ...found.slice(2)];
          break;
        }
      }
    }
  }
  if (found !== null) {
    const [id, detail, innerCode, words, confidence, where] = found;
    const use = innerCode !== null ? innerCode : code !== null && code >= 400 ? code : null;
    return error(use, words, [[id, detail]], sent, "data", confidence, where, now, length, data);
  }
  if (code !== null && code >= 400) {
    const words = isDict(data) ? wordsOf(data) : "";
    return error(code, words, [], sent, "data", "medium", isDict(data) ? data : new Map(), now, length, data);
  }
  if (empty(data, 0)) {
    const sig = signal("api-empty-result", "empty_shell", `empty answer: ${cpSlice(dumps(data, { ensureAscii: false }), 80)}`);
    if (emptyIsError) {
      return result("empty_shell", `api-empty-result (${sig.detail})`, [sig], sent, "data", "retry", "medium", now, length);
    }
    return result("ok", `an empty answer (${sig.detail})`, [sig], sent, "data", "keep", "low", now, length);
  }
  return result("ok", "JSON with no error sign", [], sent, "data", "keep", "medium", now, length);
}

/** An HTML page where JSON was expected: the page check judges it, and the mismatch is noted. */
function html(body, code, headers, url, finalUrl, ctype, now) {
  const res = checkPage(body, { status: code, headers, url, finalUrl, now });
  const note = `HTML where JSON was expected${ctype ? " (sent as " + ctype.split(";")[0] + ")" : ""}`;
  res.signals.push(signal("api-html-not-json", res.ok ? "invalid_payload" : res.verdict, note));
  if (res.verdict === "ok") {
    res.verdict = "invalid_payload";
    res.action = "drop";
    res.reason = `api-html-not-json (${note}; no block sign on the page)`;
    res.confidence = "low";
  } else {
    res.reason = `${res.reason}; ${note}`;
  }
  return res;
}

/**
 * Return a verdict for one response from a JSON endpoint, as a plain object with the keys of checkPage's result.
 * body: the response as bytes or text, or JSON already parsed (an object or an array). Options: status, headers, url,
 * finalUrl as for checkPage; emptyIsError: an empty answer is empty_shell (action "retry") instead of a low-confidence
 * "ok"; now (epoch ms for Retry-After dates); expect: what a good answer must contain, as for checkPage
 * ({ keys: ["data.items", "items.0.id"] } asks for dotted paths that exist and are not null in the parsed JSON);
 * expectMore: the previous page said there was more, so an "ok" answer with no items (see hollow) is empty_shell with
 * low confidence, action "retry", signal api-empty-after-more.
 */
function checkApi(body, opts = {}) {
  return checked(body, null, opts);
}

/** checkApi's whole work; seen (an object, or null) receives the decoded text and the parsed JSON. */
function checked(body, seen, opts) {
  let rule = null;
  if (opts.expect !== undefined && opts.expect !== null) rule = require("./expect").prepare(opts.expect);
  if (seen === null && (rule !== null || opts.expectMore)) seen = {};
  const code = statusOf(opts.status);
  const sent = headersOf(opts.headers);
  let res = checkApiCore(body, opts, seen, code, sent);
  if (!res.signals.some(s => s.id === "api-html-not-json")) {
    const evidence = transport(null, sent, code);
    if (evidence && (evidence.signals || ["binary","compressed","empty"].includes(res.content_kind)
        || (res.verdict === "http_error" && res.signals[0]?.id === "api-http-status"))) {
      if (!evidence.signals) evidence.signals = res.content_kind === "data"
        ? [signal("api-http-status", "http_error", `status ${code}`)] : [];
      const retry = res.retry_after;
      finish(Object.assign(res, evidence), code, sent, false, res.content_kind, [null,null,0], opts.now ?? Date.now());
      if (retry !== null) {
        res.retry_after = retry;
        if (res.action === "retry") res.action = "backoff";
      }
    }
  }
  if (opts.expectMore && res.verdict === "ok" && seen.data !== undefined && hollow(seen.data)) {
    res = quietEmpty(res, signal("api-empty-after-more", "empty_shell", "no items, although the previous page said there were more"));
  }
  if (rule === null) return res;
  return require("./expect").apply(res, rule, seen.text === undefined ? "" : seen.text, seen.data);
}

/** An "ok" answer turned into empty_shell (low confidence, action "retry") by a context signal; any other verdict only
 * gets the signal. Never a block verdict: the context makes the empty answer suspect, it does not prove a block. */
function quietEmpty(res, sig) {
  res.signals.push(sig);
  if (res.verdict === "ok") {
    res.verdict = "empty_shell";
    res.action = "retry";
    res.confidence = "low";
    res.reason = `${sig.id} (${sig.detail})`;
  }
  return res;
}

function positive(v) {
  return typeof v === "string" ? /^[0-9]+$/.test(v) && /[1-9]/.test(v) : isNum(v) && v > 0;
}

function hollow(data) {
  return collectionState(data) === "empty";
}

function collectionState(data) {
  let uncertain = false;
  const stack = [[data, 0]];
  let saw = false;
  while (stack.length) {
    const [v, depth] = stack.pop();
    if (Array.isArray(v)) {
      if (v.length) return "populated";
      saw = true;
    } else if (isDict(v) && v.size && depth >= 6) {
      uncertain = true;
    } else if (isDict(v)) {
      for (const [key, val] of v) {
        if (COUNT_KEYS.has(key) && positive(val)) uncertain = true;
        if (Array.isArray(val) || isDict(val)) stack.push([val, depth + 1]);
      }
    }
  }
  return saw && !uncertain ? "empty" : "unknown";
}

/** checkApi without expect; seen (an object, or null) receives the decoded text and the parsed JSON. */
function checkApiCore(body, opts, seen, code, sent) {
  const now = opts.now === undefined ? Date.now() : opts.now;
  const url = opts.url === undefined ? null : opts.url;
  const finalUrl = opts.finalUrl === undefined ? null : opts.finalUrl;
  const emptyIsError = !!opts.emptyIsError;
  const ctype = pyLower(sent.get("content-type") || "");
  let packed = !!search(PACKED_HEADER, sent.get("content-encoding") || "");
  if (body !== null && body !== undefined && typeof body === "object" && !asBytes(body)) {
    const data = toPy(body);
    if (seen !== null) {
      seen.text = require("./pyjson").dumps(data, { ensureAscii: false });
      seen.data = data;
    }
    return judge(data, code, sent, ctype, emptyIsError, 0, now);
  }
  if (body === null || body === undefined) body = Buffer.alloc(0);
  let text;
  const bytes = asBytes(body);
  if (bytes) {
    packed = packed || PACKED_START.some((p) => startsWithBytes(bytes, p));
    text = decode(bytes, sent.has("content-type") ? sent.get("content-type") : null);
  } else text = String(body);
  text = text.replace(/^﻿+/, "");
  if (seen !== null) seen.text = text;
  const stripped = strip(text);
  if (!stripped) {
    if (code === 204 || (code !== null && code < 300 && sent.get("content-length") === "0" && code !== 200)) {
      return result("ok", "no content, as the status says", [], sent, "empty", "keep", "medium", now);
    }
    const sig = signal("api-empty-body", "empty_shell", "the response is empty");
    return result("empty_shell", "api-empty-body (the response is empty, JSON was expected)", [sig], sent, "empty", "retry", "medium", now);
  }
  if (looksBinary(stripped)) {
    const sig = signal("api-not-json", "invalid_payload", "binary or compressed data");
    return result("invalid_payload", "api-not-json (binary or compressed data, not JSON)", [sig], sent,
      packed ? "compressed" : "binary", packed ? "decompress" : "drop", "medium", now);
  }
  if (stripped[0] === "<") {
    if (search(HTML, cpSlice(stripped, 2048))) return html(body, code, sent, url, finalUrl, ctype, now);
    if (code !== null && code >= 400) return error(code, cpSlice(stripped, 300), [], sent, "data", "medium", new Map(), now);
    const sig = signal("api-not-json", "invalid_payload", "XML or markup where JSON was expected");
    return result("invalid_payload", "api-not-json (XML or markup where JSON was expected)", [sig], sent, "data", "drop", "medium", now);
  }
  const hijack = search(HIJACK, stripped);
  const cleaned = hijack ? stripped.slice(hijack[0].length) : stripped;
  let data;
  try {
    data = loads(cleaned);
  } catch (e) {
    const m = search(JSONP, cleaned);
    let parsed = false;
    if (m) {
      try {
        data = loads(m[1]);
        parsed = true;
      } catch (e2) {
        // unparseable too: falls through to the verdict below
      }
    }
    if (!parsed) {
      if (code !== null && code >= 400) return error(code, cpSlice(stripped, 300), [], sent, "data", "medium", new Map(), now);
      const pos = e.pos || 0;
      const cut = (cleaned === "" || '{["'.includes(String.fromCodePoint(cleaned.codePointAt(0)))) && pos >= cpLen(cleaned) - 1;
      const detail = cut ? `JSON cut off at character ${pos}` : `not valid JSON (${cpSlice(e.message, 80)})`;
      const sig = signal(cut ? "api-truncated" : "api-not-json", "invalid_payload", detail);
      return result("invalid_payload", `${sig.id} (${detail})`, [sig], sent, "data", cut ? "retry" : "drop", "medium", now);
    }
  }
  if (seen !== null) seen.data = data;
  return judge(data, code, sent, ctype, emptyIsError, cpLen(text), now);
}

module.exports = { COLLECTION_KEYS, collectionState, checkApi, checked, hollow, quietEmpty };
