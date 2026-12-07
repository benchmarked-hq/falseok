"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { checkPage } = require("../index.js");
const { Page, headersOf } = require("../lib/page");
const { decode, decodeWith } = require("../lib/decode");
const { cpLen, cpSlice, unescape, strip } = require("../lib/text");
const { rx, lowPrefilter } = require("../lib/pyre");

test("Page.head handles <body split across comment and uppercase <BODY fallback", () => {
  const p1 = new Page("<head><title>T</title></head><bo<!-- x -->dy><p>hi</p></body>");
  assert.equal(p1.head(), "<head><title> </title></head>");
  assert.equal(p1.title, "T");

  const p2 = new Page("<head><noscript><div>x</div></noscript><link rel=canonical href=/a></head><bo<!-- c -->dy>ok</body>");
  assert.equal(p2.head(), "<head><noscript><div>x</div></noscript><link rel=canonical href=/a></head>");
  assert.equal(p2.markup, "<head><noscript><div>x</div></noscript><link rel=canonical href=/a></head><body>ok</body>");

  const p3 = new Page("<head><noscript>x</noscript></head><BODY>hello</BODY>");
  assert.equal(p3.head(), "<head><noscript>x</noscript></head>");
});

test("decode CJK and single-byte tables match UTF-8 and Uint8Array views", () => {
  // GBK "你好" = C4 E3 BA C3, plus ASCII and invalid byte 0x80
  const gbk = Buffer.from([0x61, 0xc4, 0xe3, 0xba, 0xc3, 0x80, 0x62]);
  assert.equal(decodeWith(gbk, "gbk"), "a你好\ufffdb");

  // cp1252 smart quotes and euro sign
  const cp1252 = Buffer.from([0x80, 0x93, 0x68, 0x69, 0x94]);
  assert.equal(decodeWith(cp1252, "cp1252"), "€\u201chi\u201d");

  // Uint8Array subarray view (non-zero byteOffset)
  const raw = Buffer.from("xx<html><title>Hi</title><body><p>café</p></body></html>yy", "utf8");
  const sub = new Uint8Array(raw.buffer, raw.byteOffset + 2, raw.length - 4);
  assert.equal(decode(sub, null), "<html><title>Hi</title><body><p>café</p></body></html>");
});

test("unescape handles numeric, hex, leading zeros, legacy prefixes, and truncated refs", () => {
  assert.equal(unescape("&amp;&lt;&gt;&quot;&#65;&#000065;&#x41;&#X0041;"), '&<>"AAAA');
  assert.equal(unescape("&#0;&#x0;&#x110000;&#xd800;&#99999999999999;"), "\ufffd\ufffd\ufffd\ufffd\ufffd");
  assert.equal(unescape("&notit;&not;&amp&lt&"), "¬it;¬&<&");
  assert.equal(unescape("a & b &# &#x &unknown; &CounterClockwiseContourIntegral;"), "a & b &# &#x &unknown; \u2233");
  assert.equal(unescape("a&😀;b&not😀;c"), "a&😀;b¬😀;c");
});

test("cpSlice handles ASCII fast path and surrogate pairs identically", () => {
  assert.equal(cpSlice("abcdef", 3, 1), "bcd");
  assert.equal(cpSlice("a😀b😀c", 3, 0), "a😀b");
  assert.equal(cpSlice("a😀b😀c", 2, 1), "😀b");
  assert.equal(cpSlice("abc", 10, 0), "abc");
  assert.equal(cpSlice("abc", 0, 0), "");
  assert.equal(cpLen("a😀b"), 3);
});

test("pyre context-aware \\b and lowPrefilter preserve Unicode case-folding soundness", () => {
  // Turkish dotted/dotless I, Kelvin K, long s, Greek final sigma
  const p1 = rx("\\bcaptcha\\b", "i", "");
  const l1 = lowPrefilter("\\bcaptcha\\b", "i");
  assert.ok(l1);
  for (const sample of ["CAPTCHA", "captcha", "CaptchA", "my captcha!", "nocaptcha"]) {
    const exact = !!p1.exec(sample);
    if (exact) assert.ok(l1.test(sample.toLowerCase()), `prefilter missed: ${sample}`);
  }

  const p2 = rx("\\b(?:sign in|page not found|σελίδα δεν βρέθηκε)\\b", "i", "");
  const l2 = lowPrefilter("\\b(?:sign in|page not found|σελίδα δεν βρέθηκε)\\b", "i");
  assert.ok(l2);
  for (const sample of ["SİGN İN", "ſign in", "Sıgn In", "ΣΕΛΊΔΑ ΔΕΝ ΒΡΈΘΗΚΕ", "PAGE NOT FOUND"]) {
    const exact = !!p2.exec(sample);
    assert.ok(exact, `expected exact match for ${sample}`);
    assert.ok(l2.test(sample.toLowerCase()), `prefilter missed: ${sample}`);
  }

  // Context-aware \b on <a\b and \bhref
  const jl = rx("<a\\b[^>]*\\bhref\\s*=\\s*[\"']#[^\"']*[\"']", "is", "g");
  assert.ok(jl.exec('<A class="x" HREF="#top">'));
  jl.lastIndex = 0;
  assert.equal(jl.exec('<article href="#top">'), null);
});

test("headersOf handles plain objects, map-like plain objects, and byte values", () => {
  const h1 = headersOf({ "Content-Type": " text/html ", "X-Test": 123, "Empty": null });
  assert.equal(h1.get("content-type"), "text/html");
  assert.equal(h1.get("x-test"), "123");
  assert.equal(h1.has("empty"), false);

  const mapLike = {
    entries() { return [["Server", "DataDome"]][Symbol.iterator](); },
    get(k) { return k === "Server" ? "DataDome" : null; },
  };
  assert.equal(headersOf(mapLike).get("server"), "DataDome");
});

test("visible text handles SVG, quoted >, unclosed quotes, and hostile attrs linearly", () => {
  const r1 = checkPage('<html><title>Test</title><body><div title="a>b">Hello</div><svg><path d="x"/></svg><svg><title>T</title></svg><p>World</p></body></html>');
  assert.equal(r1.title, "Test");
  assert.equal(r1.text_length, "Hello World".length);

  const t0 = Date.now();
  const hostile = "<html><body><div " + 'a="'.repeat(20000) + ">text</div></body></html>";
  const r2 = checkPage(hostile);
  assert.ok(Date.now() - t0 < 500, "hostile unclosed quotes must stay fast");
  assert.equal(typeof r2.verdict, "string");
});
