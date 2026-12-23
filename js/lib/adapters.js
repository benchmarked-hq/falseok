"use strict";
// checkPage from an HTTP client's response: body, status, headers and both addresses are read from it.
// Duck-typed, no client library is loaded. Known shapes: fetch Response, undici.request, axios, got.
const { checkPage } = require("./page");

const has = (v) => v !== undefined && v !== null;

/** obj[name], or undefined when obj is not an object or reading fails (a getter may throw). */
function get(obj, name) {
  if (obj === null || (typeof obj !== "object" && typeof obj !== "function")) return undefined;
  try {
    return obj[name];
  } catch {
    return undefined;
  }
}

/** An address as text, from a string or a URL object; undefined when empty or when it has no text form at all. */
function addr(v) {
  if (!has(v)) return undefined;
  let s;
  try {
    s = typeof v === "string" ? v : typeof v === "object" && has(get(v, "href")) ? String(v.href) : String(v);
  } catch (e) {
    if (e instanceof TypeError) return undefined; // an object without toString (null prototype): no address
    throw e;
  }
  return s === "" ? undefined : s;
}

/** A body usable by checkPage: a string or bytes (an ArrayBuffer becomes bytes); undefined otherwise. */
function usable(v) {
  if (typeof v === "string" || v instanceof Uint8Array) return v;
  if (v instanceof ArrayBuffer) return new Uint8Array(v);
  if (ArrayBuffer.isView(v)) return new Uint8Array(v.buffer, v.byteOffset, v.byteLength);
  return undefined;
}

function bodyOf(res) {
  for (const name of ["rawBody", "data", "body"]) {
    const v = usable(get(res, name));
    if (v !== undefined) return v;
  }
  const data = get(res, "data"); // axios parsed the JSON for us
  if (data !== null && typeof data === "object") {
    try {
      return JSON.stringify(data);
    } catch {
      /* not serialisable: no body */
    }
  }
  throw new TypeError("checkResponse could not read a body from this response; pass it as the second argument "
    + "(for example await res.text()), or use checkFetch(res) for a fetch Response");
}

/** Headers as given, except a plain object with array values (undici, got: repeated headers) becomes pairs. */
function headersOf(res) {
  let h = get(res, "headers");
  if (!has(h) || typeof h !== "object") return has(h) ? h : undefined;
  if (typeof h.toJSON === "function" && typeof h.get === "function" && !(h instanceof Map) && typeof h.entries !== "function") {
    try {
      h = h.toJSON(); // axios AxiosHeaders
    } catch {
      return h;
    }
  }
  if (Object.getPrototypeOf(h) !== Object.prototype && Object.getPrototypeOf(h) !== null) return h;
  if (!Object.values(h).some(Array.isArray)) return h;
  const pairs = [];
  for (const [name, value] of Object.entries(h)) {
    for (const v of Array.isArray(value) ? value : [value]) pairs.push([name, v]);
  }
  return pairs;
}

function history(res) {
  const h = get(get(res, "context"), "history"); // undici.request with redirects
  return Array.isArray(h) && h.length ? h : null;
}

/** The address first asked for. */
function firstUrl(res) {
  const asked = addr(get(res, "requestUrl")); // got
  if (asked !== undefined) return asked;
  const h = history(res);
  if (h) return addr(h[0]);
  const config = get(res, "config"); // axios
  const url = addr(get(config, "url"));
  if (url === undefined) return undefined;
  const base = addr(get(config, "baseURL"));
  if (base === undefined || /^([a-z][a-z\d+\-.]*:)?\/\//i.test(url)) return url;
  return `${base.replace(/\/+$/, "")}/${url.replace(/^\/+/, "")}`;
}

/** The address the redirects ended at. */
function finalUrl(res) {
  const own = get(res, "url"); // fetch, got
  if (typeof own === "string" && own !== "") return own;
  const h = history(res);
  if (h) return addr(h[h.length - 1]);
  const request = get(res, "request"); // axios: node's IncomingMessage, or the browser's XMLHttpRequest
  return addr(get(get(request, "res"), "responseUrl")) ?? addr(get(request, "responseURL"));
}

/** [body, checkPage options] read from res; explicit values win, a missing piece is left out. */
function responseValues(res, body, options = {}) {
  const html = has(body) ? usable(body) ?? body : bodyOf(res);
  const status = get(res, "status") ?? get(res, "statusCode");
  const found = {
    status: typeof status === "function" ? undefined : status,
    headers: headersOf(res),
    url: firstUrl(res),
    finalUrl: finalUrl(res),
  };
  const opts = { ...(options || {}) };
  for (const [k, v] of Object.entries(found)) {
    if (!has(opts[k]) && has(v)) opts[k] = v;
    else if (!has(opts[k])) delete opts[k];
  }
  for (const k of ["disableIds", "allowCategories"]) { // a generator is read twice: by the page rules and by jsonError
    if (has(opts[k]) && typeof opts[k].next === "function") opts[k] = Array.from(opts[k]);
  }
  return [html, opts];
}

/** result, or checkApi's verdict when an "ok" body is JSON that carries an error ({"error": "rate limit"}). */
function jsonError(result, body, opts) {
  if (!result.ok || result.content_kind !== "data") return result;
  const { status, headers, url, finalUrl, now } = opts;
  const api = require("./api").checkApi(body, { status, headers, url, finalUrl, now });
  const names = (v) => new Set(!has(v) ? [] : typeof v === "string" ? [v] : v);
  const off = names(opts.disableIds);
  if (api.ok || api.verdict === "invalid_payload" || names(opts.allowCategories).has(api.verdict)
    || api.signals.some((s) => off.has(s.id))) return result;
  if (result.expected !== undefined) api.expected = result.expected;
  return api;
}

/**
 * checkPage for an HTTP client's response: body, status, headers, url (first asked for) and finalUrl (where the
 * redirects ended) are read from res. Works with a fetch Response (pass the body: its stream is async), the result of
 * undici.request (pass the body), axios and got responses. Options given here (status, headers, url, finalUrl, minText,
 * ...) win; undefined or null means "read it". TypeError when no body can be found.
 */
function checkResponse(res, body, options) {
  const [html, opts] = responseValues(res, body, options);
  return jsonError(checkPage(html, opts), html, opts);
}

/** checkResponse for a fetch Response, reading a clone's bytes so the caller can still read the body. */
async function checkFetch(res, options) {
  const clone = get(res, "clone");
  if (typeof clone !== "function") throw new TypeError("checkFetch needs a fetch Response (one with clone())");
  const body = new Uint8Array(await clone.call(res).arrayBuffer());
  return checkResponse(res, body, options);
}

function checkApiResponse(res, body, options) {
  const [data, opts] = responseValues(res, body, options);
  return require("./api").checkApi(data, opts);
}

async function checkFetchApi(res, options) {
  return checkApiResponse(res, await res.clone().arrayBuffer(), options);
}

module.exports = { jsonError, checkApiResponse, checkFetchApi, checkResponse, checkFetch, responseValues };
