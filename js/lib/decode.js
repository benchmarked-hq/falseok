"use strict";
// Bytes to text the way the Python version reads them: gunzip/zlib, BOM, strict UTF-8, declared charset, cp1252.
const os = require("os");
const zlib = require("zlib");
const { isUtf8 } = require("buffer");
const T = require("./tables.json");
const { strip } = require("./text");
const { rx } = require("./pyre");

const IS_LE = os.endianness() === "LE";
const TD_UTF8_LOOSE = new TextDecoder("utf-8", { ignoreBOM: true });
const TD_UTF8_FATAL = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true });
const TD_UTF16_LE = new TextDecoder("utf-16le", { ignoreBOM: true });
const TD_UTF16_BE = new TextDecoder("utf-16be", { ignoreBOM: true });
const TD_MULTI = new Map();

function multiDecoder(label) {
  let d = TD_MULTI.get(label);
  if (!d) {
    d = new TextDecoder(label, { ignoreBOM: true });
    TD_MULTI.set(label, d);
  }
  return d;
}

function asBuf(data) {
  return Buffer.isBuffer(data) ? data : Buffer.from(data.buffer, data.byteOffset, data.byteLength);
}

let CRC_TABLE = null;

/** CRC-32 of a buffer (zlib.crc32 only exists from Node 22.2, so the table version is used everywhere). */
function crc32(buf) {
  if (!CRC_TABLE) {
    CRC_TABLE = new Int32Array(256);
    for (let n = 0; n < 256; n++) {
      let c = n;
      for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
      CRC_TABLE[n] = c;
    }
  }
  let crc = -1;
  for (let i = 0; i < buf.length; i++) crc = CRC_TABLE[(crc ^ buf[i]) & 0xff] ^ (crc >>> 8);
  return (crc ^ -1) >>> 0;
}

const ALIAS = {
  "iso-8859-1": "cp1252", "iso8859-1": "cp1252", "latin1": "cp1252", "latin-1": "cp1252", "ascii": "cp1252",
  "us-ascii": "cp1252", "iso-8859-9": "cp1254", "iso-8859-11": "cp874", "tis-620": "cp874", "windows-874": "cp874",
  "gb2312": "gbk", "gb_2312-80": "gbk", "x-gbk": "gbk", "shift_jis": "cp932", "shift-jis": "cp932", "sjis": "cp932",
  "x-sjis": "cp932", "windows-31j": "cp932", "euc-kr": "cp949", "ks_c_5601-1987": "cp949", "x-euc-jp": "euc_jp",
};
const MODULES = new Set(T.modules);

/** Python's gzip.decompress: every member, CRC and size checked, zero padding allowed; null on any error. */
function gunzip(data) {
  const parts = [];
  let at = 0;
  for (;;) {
    if (at >= data.length) return Buffer.concat(parts);
    if (data.length - at < 2) return null;
    if (data[at] !== 0x1f || data[at + 1] !== 0x8b) return null;
    if (data.length - at < 10) return null;
    if (data[at + 2] !== 8) return null;
    const flag = data[at + 3];
    let p = at + 10;
    if (flag & 4) {
      if (p + 2 > data.length) return null;
      p += 2 + data[p] + data[p + 1] * 256;
    }
    for (const bit of [8, 16]) {
      if (flag & bit) {
        while (p < data.length && data[p] !== 0) p++;
        if (p >= data.length) return null;
        p++;
      }
    }
    if (flag & 2) p += 2;
    if (p > data.length) return null;
    let res;
    try {
      res = zlib.inflateRawSync(data.subarray(p), { info: true });
    } catch (e) {
      return null;
    }
    const used = res.engine.bytesWritten;
    p += used;
    if (p + 8 > data.length) return null;
    const crc = data.readUInt32LE(p);
    const size = data.readUInt32LE(p + 4);
    if (crc !== crc32(res.buffer) || size !== (res.buffer.length >>> 0)) return null;
    parts.push(res.buffer);
    at = p + 8;
    while (at < data.length && data[at] === 0) at++;
  }
}

/** Python's codec name lookup: the codec module name, or null (LookupError). */
function lookup(name) {
  let s = name.toLowerCase().replace(/ /g, "-");
  let norm = "";
  let punct = false;
  for (const c of s) {
    if (/[\p{L}\p{N}.]/u.test(c)) {
      if (punct && norm) norm += "_";
      if (c < "\x80") norm += c;
      punct = false;
    } else punct = true;
  }
  const aliased = T.aliases[norm] || T.aliases[norm.replace(/\./g, "_")];
  for (const mod of aliased ? [aliased, norm] : [norm]) {
    if (!mod || mod.includes(".")) continue;
    if (MODULES.has(mod)) return mod;
  }
  return null;
}

// Double-byte codecs decoded from Python's own tables (cjk.json, loaded on first use): WHATWG decoders map some
// bytes differently and replace broken ones differently.
const CJK_SET = new Set(["gbk", "gb2312", "cp932", "shift_jis", "euc_jp", "cp949", "euc_kr", "big5", "cp950", "johab"]);
const NONE_CODE = 0xffff;
let CJK = null;
const CJK_TABLES = Object.create(null);
const SINGLE_TABLES = Object.create(null);

/** The double-byte tables, read once. */
function cjk() {
  if (CJK === null) CJK = require("./cjk.json");
  return CJK;
}

function u16ToString(view, len) {
  if (IS_LE) return Buffer.from(view.buffer, view.byteOffset, len * 2).toString("utf16le");
  let out = "";
  for (let p = 0; p < len; p += 8192) {
    out += String.fromCharCode.apply(null, view.subarray(p, Math.min(p + 8192, len)));
  }
  return out;
}

function singleU16(codec, table) {
  let u = SINGLE_TABLES[codec];
  if (!u) {
    u = new Uint16Array(256);
    for (let i = 0; i < 256; i++) u[i] = table.charCodeAt(i);
    SINGLE_TABLES[codec] = u;
  }
  return u;
}

function cjkU16(codec) {
  let ct = CJK_TABLES[codec];
  if (!ct) {
    const t = cjk()[codec];
    const single = new Uint16Array(256);
    for (let i = 0; i < 256; i++) {
      const c = t.single.charCodeAt(i);
      single[i] = c === NONE_CODE ? 0xfffd : c;
    }
    const pairs = new Array(256);
    for (const [k, row] of Object.entries(t.pairs)) {
      const r = new Uint16Array(256);
      for (let i = 0; i < 256; i++) r[i] = row.charCodeAt(i);
      pairs[Number(k)] = r;
    }
    const triples = new Array(256);
    for (const [k, row] of Object.entries(t.triples)) {
      const r = new Uint16Array(256);
      for (let i = 0; i < 256; i++) r[i] = row.charCodeAt(i);
      triples[Number(k)] = r;
    }
    ct = { single, pairs, triples };
    CJK_TABLES[codec] = ct;
  }
  return ct;
}

/** A double-byte codec with Python's "replace": the longest valid sequence (3, 2, 1 bytes), else U+FFFD for one byte. */
function decodeCjk(data, codec) {
  const n = data.length;
  if (!n) return "";
  const { single, pairs, triples } = cjkU16(codec);
  const view = new Uint16Array(n);
  let k = 0;
  let i = 0;
  while (i < n) {
    const b = data[i];
    if (b < 0x80) {
      view[k++] = b;
      i++;
      continue;
    }
    if (b === 0x8f && i + 2 < n) {
      const row = triples[data[i + 1]];
      if (row !== undefined) {
        const ch = row[data[i + 2]];
        if (ch !== NONE_CODE) {
          view[k++] = ch;
          i += 3;
          continue;
        }
      }
    }
    if (i + 1 < n) {
      const row = pairs[b];
      if (row !== undefined) {
        const ch = row[data[i + 1]];
        if (ch !== NONE_CODE) {
          view[k++] = ch;
          i += 2;
          continue;
        }
      }
    }
    view[k++] = single[b];
    i++;
  }
  return u16ToString(view, k);
}

/** UTF-32 with Python's "replace": a BOM picks the order ("utf_32" only), invalid units and a short tail become U+FFFD. */
function decodeUtf32(data, codec) {
  let le = codec !== "utf_32_be";
  let i = 0;
  if (codec === "utf_32" && data.length >= 4) {
    if (data[0] === 0xff && data[1] === 0xfe && data[2] === 0 && data[3] === 0) i = 4;
    else if (data[0] === 0 && data[1] === 0 && data[2] === 0xfe && data[3] === 0xff) { le = false; i = 4; }
  }
  const out = [];
  for (; i + 4 <= data.length; i += 4) {
    const c = le ? data.readUInt32LE(i) : data.readUInt32BE(i);
    out.push(c > 0x10ffff || (c >= 0xd800 && c <= 0xdfff) ? "�" : String.fromCodePoint(c));
  }
  if (i < data.length) out.push("�");
  return out.join("");
}

const B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

/** UTF-7 with Python's "replace", ported from CPython's decoder (errors, absorbed "-", lone surrogates kept). */
function decodeUtf7(data) {
  const out = [];
  const n = data.length;
  let s = 0;
  let inShift = false;
  let bits = 0;
  let buf = 0;
  let surrogate = 0;
  while (s < n) {
    const ch = data[s];
    if (inShift) {
      const v = B64.indexOf(String.fromCharCode(ch));
      if (ch < 128 && v >= 0) {
        buf = buf * 64 + v;
        bits += 6;
        s++;
        if (bits >= 16) {
          const outCh = Math.floor(buf / 2 ** (bits - 16)) & 0xffff;
          bits -= 16;
          buf %= 2 ** bits;
          if (surrogate) {
            if (outCh >= 0xdc00 && outCh <= 0xdfff) {
              out.push(String.fromCharCode(surrogate, outCh));
              surrogate = 0;
              continue;
            }
            out.push(String.fromCharCode(surrogate));
            surrogate = 0;
          }
          if (outCh >= 0xd800 && outCh <= 0xdbff) surrogate = outCh;
          else out.push(String.fromCharCode(outCh));
        }
        continue;
      }
      inShift = false;
      if (bits > 0 && (bits >= 6 || buf !== 0)) {
        s++;
        out.push("�");
        continue;
      }
      if (surrogate && ch <= 127 && ch !== 0x2b) out.push(String.fromCharCode(surrogate));
      surrogate = 0;
      if (ch === 0x2d) s++;
      continue;
    }
    if (ch === 0x2b) {
      s++;
      if (s < n && data[s] === 0x2d) {
        s++;
        out.push("+");
      } else if (s < n && !(data[s] < 128 && B64.includes(String.fromCharCode(data[s])))) {
        s++;
        out.push("�");
      } else {
        inShift = true;
        surrogate = 0;
        bits = 0;
        buf = 0;
      }
    } else if (ch <= 127) {
      out.push(String.fromCharCode(ch));
      s++;
    } else {
      s++;
      out.push("�");
    }
  }
  if (inShift && (surrogate || bits >= 6 || (bits > 0 && buf !== 0))) out.push("�");
  return out.join("");
}

/** bytes.decode(codec, "replace"); throws for a codec Python would not decode with. */
function decodeWith(data, codec) {
  const table = T.single[codec];
  if (table !== undefined) {
    const n = data.length;
    if (!n) return "";
    const u = singleU16(codec, table);
    const view = new Uint16Array(n);
    for (let i = 0; i < n; i++) view[i] = u[data[i]];
    return u16ToString(view, n);
  }
  if (CJK_SET.has(codec)) return decodeCjk(data, codec);
  if (codec === "utf_32" || codec === "utf_32_le" || codec === "utf_32_be") return decodeUtf32(data, codec);
  if (codec === "utf_7") return decodeUtf7(data);
  const label = T.multi[codec];
  if (label === "utf-16") {
    // Python: a BOM picks the order and is dropped, else little-endian
    if (data[0] === 0xfe && data[1] === 0xff) return TD_UTF16_BE.decode(data.subarray(2));
    if (data[0] === 0xff && data[1] === 0xfe) return TD_UTF16_LE.decode(data.subarray(2));
    return TD_UTF16_LE.decode(data);
  }
  if (label) return multiDecoder(label).decode(data);
  throw new Error("unsupported codec " + codec);
}

const CHARSET_IN_TYPE = rx("charset\\s*=\\s*[\"']?([\\w.:-]+)", "i", "");
const META_CHARSET = /<meta[^>]+charset=["']?([A-Za-z0-9_-]+)/i;

/** (text, isUtf8): the page's text, as Python's _decode makes it. */
function decode(data, charset) {
  if (data[0] === 0x1f && data[1] === 0x8b) {
    const out = gunzip(data);
    if (out) data = out;
  } else if (data[0] === 0x78 && data.length > 2 && (data[0] * 256 + data[1]) % 31 === 0) {
    try {
      data = zlib.inflateSync(data);
    } catch (e) { /* kept as received */ }
  }
  if (data[0] === 0xef && data[1] === 0xbb && data[2] === 0xbf) {
    return TD_UTF8_LOOSE.decode(data.subarray(3));
  }
  if ((data[0] === 0xff && data[1] === 0xfe) || (data[0] === 0xfe && data[1] === 0xff)) {
    return decodeWith(data, "utf_16");
  }
  if (isUtf8) {
    if (isUtf8(data)) return asBuf(data).toString("utf8");
  } else {
    try {
      return TD_UTF8_FATAL.decode(data);
    } catch (e) { /* not UTF-8 */ }
  }
  let declared = null;
  if (charset && typeof charset === "string") {
    const m = CHARSET_IN_TYPE.exec(charset);
    declared = m ? m[1] : (!charset.includes("/") && !charset.includes(";") ? strip(charset) : null);
  }
  if (!declared) {
    const m = META_CHARSET.exec(asBuf(data.subarray(0, 4096)).toString("latin1"));
    declared = m ? m[1] : null;
  }
  if (declared) {
    declared = strip(declared).toLowerCase();
    declared = ALIAS[declared] || declared;
    if (declared === "utf-8" || declared === "utf8") return TD_UTF8_LOOSE.decode(data);
    const codec = lookup(declared);
    if (codec) {
      try {
        return decodeWith(data, codec);
      } catch (e) { /* falls back to cp1252 */ }
    }
  }
  return decodeWith(data, "cp1252");
}

module.exports = { decode, decodeWith, lookup, gunzip, crc32 };
