"use strict";
// Python's urllib.parse (urlsplit, urljoin, unquote, parse_qsl), ported as is: WHATWG URL reads addresses differently.
const net = require("net");

const SCHEME_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789+-.";
const USES_RELATIVE = ["", "ftp", "http", "gopher", "nntp", "imap", "wais", "file", "https", "shttp", "mms", "prospero",
  "rtsp", "rtsps", "rtspu", "sftp", "svn", "svn+ssh", "ws", "wss"];
const USES_NETLOC = ["", "ftp", "http", "gopher", "nntp", "telnet", "imap", "wais", "file", "mms", "https", "shttp",
  "snews", "prospero", "rtsp", "rtsps", "rtspu", "rsync", "svn", "svn+ssh", "sftp", "nfs", "git", "git+ssh", "ws", "wss",
  "itms-services"];
const USES_PARAMS = ["", "ftp", "hdl", "prospero", "http", "imap", "https", "shttp", "rtsp", "rtsps", "rtspu", "sip",
  "sips", "mms", "sftp", "tel"];

/** str.partition. */
function partition(s, sep) {
  const i = s.indexOf(sep);
  return i < 0 ? [s, "", ""] : [s.slice(0, i), sep, s.slice(i + sep.length)];
}

/** str.rpartition. */
function rpartition(s, sep) {
  const i = s.lastIndexOf(sep);
  return i < 0 ? ["", "", s] : [s.slice(0, i), sep, s.slice(i + sep.length)];
}

/** Python's _check_bracketed_host: a valid IPv6 or IPvFuture address, else throws. */
function checkBracketedHost(host) {
  if (host.startsWith("v")) {
    if (!/^v[a-fA-F0-9]+\.[a-zA-Z0-9\-._~!$&'()*+,;=:]+$/.test(host)) throw new Error("IPvFuture address is invalid");
  } else if (!net.isIPv6(host.split("%")[0])) {
    throw new Error("invalid IPv6");
  }
}

/** urlsplit: [scheme, netloc, path, query, fragment]; throws where Python raises ValueError. */
function urlsplit(url) {
  url = url.replace(/^[\x00-\x20]+/, "").replace(/[\t\r\n]/g, "");
  let scheme = "";
  let netloc = "";
  let query = "";
  let fragment = "";
  const i = url.indexOf(":");
  if (i > 0 && /^[A-Za-z]/.test(url)) {
    let ok = true;
    for (const c of url.slice(0, i)) if (!SCHEME_CHARS.includes(c)) { ok = false; break; }
    if (ok) { scheme = url.slice(0, i).toLowerCase(); url = url.slice(i + 1); }
  }
  if (url.slice(0, 2) === "//") {
    let delim = url.length;
    for (const c of "/?#") {
      const w = url.indexOf(c, 2);
      if (w >= 0) delim = Math.min(delim, w);
    }
    netloc = url.slice(2, delim);
    url = url.slice(delim);
    if ((netloc.includes("[") && !netloc.includes("]")) || (netloc.includes("]") && !netloc.includes("["))) {
      throw new Error("Invalid IPv6 URL");
    }
    if (netloc.includes("[") && netloc.includes("]")) {
      const hp = rpartition(netloc, "@")[2];
      const [before, open, bracketed] = partition(hp, "[");
      let host;
      if (open) {
        if (before) throw new Error("Invalid IPv6 URL");
        const [h, , port] = partition(bracketed, "]");
        if (port && !port.startsWith(":")) throw new Error("Invalid IPv6 URL");
        host = h;
      } else host = partition(hp, ":")[0];
      checkBracketedHost(host);
    }
  }
  if (url.includes("#")) [url, fragment] = [url.slice(0, url.indexOf("#")), url.slice(url.indexOf("#") + 1)];
  if (url.includes("?")) [url, query] = [url.slice(0, url.indexOf("?")), url.slice(url.indexOf("?") + 1)];
  if (netloc && /[^\x00-\x7f]/.test(netloc)) {
    const n = netloc.replace(/[@:#?]/g, "");
    const n2 = n.normalize("NFKC");
    if (n !== n2) for (const c of "/?#@:") if (n2.includes(c)) throw new Error("netloc contains invalid characters");
  }
  return [scheme, netloc, url, query, fragment];
}

/** The .hostname of a urlsplit result (lowercase, zone kept), or null. */
function hostname(netloc) {
  const hostinfo = rpartition(netloc, "@")[2];
  const [, open, bracketed] = partition(hostinfo, "[");
  const host = open ? partition(bracketed, "]")[0] : partition(hostinfo, ":")[0];
  if (!host) return null;
  const [h, pct, zone] = partition(host, "%");
  return h.toLowerCase() + pct + zone;
}

/** urlparse: urlsplit plus ;params. */
function urlparse(url, defScheme) {
  let [scheme, netloc, path, query, fragment] = urlsplit(url);
  if (!scheme) scheme = defScheme;
  let params = "";
  if (USES_PARAMS.includes(scheme) && path.includes(";")) {
    let i;
    if (path.includes("/")) {
      i = path.indexOf(";", path.lastIndexOf("/"));
    } else i = path.indexOf(";");
    if (i >= 0) { params = path.slice(i + 1); path = path.slice(0, i); }
  }
  return [scheme, netloc, path, params, query, fragment];
}

/** urlunsplit. */
function urlunsplit(scheme, netloc, url, query, fragment) {
  if (netloc || (scheme && USES_NETLOC.includes(scheme) && url.slice(0, 2) !== "//")) {
    if (url && url[0] !== "/") url = "/" + url;
    url = "//" + (netloc || "") + url;
  }
  if (scheme) url = scheme + ":" + url;
  if (query) url = url + "?" + query;
  if (fragment) url = url + "#" + fragment;
  return url;
}

/** urlunparse. */
function urlunparse(scheme, netloc, url, params, query, fragment) {
  if (params) url = url + ";" + params;
  return urlunsplit(scheme, netloc, url, query, fragment);
}

/** urljoin. */
function urljoin(base, url) {
  if (!base) return url;
  if (!url) return base;
  const [bscheme, bnetloc, bpath, bparams, bquery] = urlparse(base, "");
  let [scheme, netloc, path, params, query, fragment] = urlparse(url, bscheme);
  if (scheme !== bscheme || !USES_RELATIVE.includes(scheme)) return url;
  if (USES_NETLOC.includes(scheme)) {
    if (netloc) return urlunparse(scheme, netloc, path, params, query, fragment);
    netloc = bnetloc;
  }
  if (!path && !params) {
    path = bpath;
    params = bparams;
    if (!query) query = bquery;
    return urlunparse(scheme, netloc, path, params, query, fragment);
  }
  const baseParts = bpath.split("/");
  if (baseParts[baseParts.length - 1] !== "") baseParts.pop();
  let segments;
  if (path[0] === "/") segments = path.split("/");
  else {
    segments = baseParts.concat(path.split("/"));
    if (segments.length > 2) {
      segments = [segments[0], ...segments.slice(1, -1).filter(Boolean), segments[segments.length - 1]];
    }
  }
  const resolved = [];
  for (const seg of segments) {
    if (seg === "..") resolved.pop();
    else if (seg === ".") continue;
    else resolved.push(seg);
  }
  const last = segments[segments.length - 1];
  if (last === "." || last === "..") resolved.push("");
  return urlunparse(scheme, netloc, resolved.join("/") || "/", params, query, fragment);
}

/** _unquote_impl on an ASCII run, then UTF-8 with replacement. */
function unquoteAscii(s) {
  const bits = s.split("%");
  if (bits.length === 1) return s;
  const bytes = [];
  const push = (t) => { for (let i = 0; i < t.length; i++) bytes.push(t.charCodeAt(i)); };
  push(bits[0]);
  for (const item of bits.slice(1)) {
    if (/^[0-9a-fA-F]{2}/.test(item)) {
      bytes.push(parseInt(item.slice(0, 2), 16));
      push(item.slice(2));
    } else {
      bytes.push(0x25);
      push(item);
    }
  }
  return new TextDecoder("utf-8").decode(Uint8Array.from(bytes));
}

/** unquote. */
function unquote(s) {
  if (!s.includes("%")) return s;
  return s.replace(/[\x00-\x7f]+/g, unquoteAscii);
}

/** parse_qsl(qs, keep_blank_values=True). */
function parseQsl(qs) {
  if (!qs) return [];
  const r = [];
  for (const nv of qs.split("&")) {
    if (!nv) continue;
    const [name, , value] = partition(nv, "=");
    r.push([unquote(name.replace(/\+/g, " ")), unquote(value.replace(/\+/g, " "))]);
  }
  return r;
}

module.exports = { urlsplit, urljoin, unquote, parseQsl, hostname };
