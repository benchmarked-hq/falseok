"use strict";
// Shareable results: a self-contained HTML report, a README badge and one optional hint line; the same bytes as the
// Python package's report.py. The report loads nothing from the network (no fonts, images, scripts or tracking); its
// only links are the footer's links to the falseok repository.
const fs = require("fs");
const { loads, floatRepr } = require("./pyjson");
const { strip } = require("./text");
const { RunStats } = require("./run");
const { version } = require("../package.json");

const REPO = "https://github.com/benchmarked-hq/falseok";
const MAX_ROWS = 500; // rows of the not-ok table; the rest is counted in one "...and N more" line
const SUGGEST_MIN = 100; // runs smaller than this never print the hint line
const SHOW_ROWS = 50; // not-ok rows shown open; the rest (up to MAX_ROWS) sit in one folded <details>

// The ghost logo (64x64 grid), drawn with currentColor so it follows light and dark.
const GHOST = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="40" height="40" aria-hidden="true">'
  + '<path fill-rule="evenodd" fill="currentColor" d="M14 15 Q14 8 21 8 H40 L50 18 V50 A4.5 4.5 0 0 1 41 50 '
  + "A4.5 4.5 0 0 1 32 50 A4.5 4.5 0 0 1 23 50 A4.5 4.5 0 0 1 14 50 Z M22.5 30 a3 4.5 0 1 0 6 0 a3 4.5 0 1 0 -6 0 "
  + 'Z M35.5 30 a3 4.5 0 1 0 6 0 a3 4.5 0 1 0 -6 0 Z"/><path fill="#E8590C" d="M40 8 V18 H50 Z"/></svg>';

// Text/background pairs used by the page; each must reach WCAG 4.5:1 (asserted in the Python tests).
// "okb" is the bar of usable pages (a shape, not text).
const PALETTE = {
  light: { fg: "#15181C", bg: "#FAFAF7", mu: "#565B63", hd: "#F0F0EA", card: "#FFFFFF", rule: "#DADAD2",
    acc: "#C2410C", trk: "#E4E4DE", okb: "#15181C" },
  dark: { fg: "#FAFAF7", bg: "#15181C", mu: "#A3A8B0", hd: "#22262D", card: "#1C2026", rule: "#2A2F36",
    acc: "#FF8A4C", trk: "#2A2F36", okb: "#D9D7CF" },
};

// Static rules after the colour variables; system fonts only. The tile is a dark split-flap card in both themes.
const STATIC_CSS = `:root{--sans:system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;
--mono:ui-monospace,"SF Mono",Menlo,Consolas,"DejaVu Sans Mono",monospace}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 var(--sans);overflow-wrap:anywhere}
main{max-width:64rem;margin:0 auto;padding:2rem 1.25rem 3rem}
code{font-family:var(--mono);font-size:.92em}
a{color:var(--acc);text-underline-offset:2px}
.wm{display:flex;align-items:center;gap:.6rem;color:var(--fg)}
.wm svg{flex:none;display:block}
.wmt{font:700 1.7rem/1 var(--sans);letter-spacing:-.04em}.wmt span{color:var(--acc)}
.kick{margin:1.6rem 0 0;font:600 .78rem/1.3 var(--mono);letter-spacing:.08em;text-transform:uppercase;color:var(--mu)}
h1{font-size:clamp(1.6rem,3.2vw,2.4rem);line-height:1.1;letter-spacing:-.03em;margin:1.4rem 0 .5rem;text-wrap:balance}
.kick+h1{margin-top:.4rem}
.sub{margin:0;color:var(--mu);font-size:.9rem}
h2{font:600 .78rem/1 var(--mono);letter-spacing:.08em;text-transform:uppercase;color:var(--mu);margin:2.6rem 0 .9rem;
padding-top:1rem;border-top:1px solid var(--rule)}
.card{background:var(--card);border:1px solid var(--rule);border-radius:12px;padding:1.1rem;min-width:0}
.top{display:flex;flex-wrap:wrap;gap:1rem;margin-top:2rem}
.hero{flex:2 1 24rem;display:flex;gap:1.1rem;align-items:center}
.hero b{display:block;font:700 1.15rem/1.3 var(--sans)}.hero .sub{margin-top:.2rem}
.tile{flex:none;min-width:5.6rem;height:5.6rem;padding:0 .7rem;border-radius:10px;
background:linear-gradient(#22262D 0 49%,#0E1013 49% 51%,#1C2026 51%);box-shadow:inset 0 0 0 1px #2A2F36;
display:flex;align-items:center;justify-content:center;font:700 2.6rem/1 var(--mono);color:#FAFAF7}
.tile small{font-size:.45em;color:#A3A8B0;margin-left:.08em}
.stats{flex:1 1 18rem;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1rem}
.stat b{display:block;font:700 1.6rem/1.1 var(--mono);letter-spacing:-.02em}
.stat span{font-size:.82rem;color:var(--mu)}.stat.bad b{color:var(--acc)}
.m{margin:.7rem 0}.m:first-child{margin-top:0}.m:last-child{margin-bottom:0}
.ml{display:flex;justify-content:space-between;align-items:baseline;gap:1rem;font-size:.85rem}
.ml code{min-width:0}.ml b{font:600 .82rem var(--mono);white-space:nowrap;color:var(--mu)}
.tr{height:.5rem;border-radius:99px;background:var(--trk);overflow:hidden;margin-top:.3rem}
.tr i{display:block;height:100%;border-radius:99px;background:var(--okb)}.tr i.bad{background:var(--acc)}
.tbl{background:var(--card);border:1px solid var(--rule);border-radius:12px;overflow-x:auto;-webkit-overflow-scrolling:touch}
table{width:100%;min-width:44rem;border-collapse:collapse;table-layout:fixed;font-size:.85rem}
th,td{text-align:left;padding:.55rem .75rem;border-bottom:1px solid var(--rule);vertical-align:top}
tbody tr:last-child td{border-bottom:0}
th{font:600 .7rem/1.2 var(--mono);letter-spacing:.06em;text-transform:uppercase;color:var(--mu);background:var(--hd)}
.c-page{width:33%}.c-v{width:14%}.c-c{width:11%}.c-a{width:11%}
td.name{font:.8rem/1.45 var(--mono);word-break:break-all}
.mu{color:var(--mu)}
.chip{display:inline-block;max-width:100%;background:var(--hd);border:1px solid var(--rule);border-radius:7px;
padding:.05rem .45rem;font:600 .76rem/1.5 var(--mono);word-break:break-all}
.chip.bad{color:var(--acc)}
.r{margin:0 0 .4rem}.r:last-child{margin:0}
.sigs{display:flex;flex-wrap:wrap;gap:.3rem}.sigs .chip{font-weight:400;color:var(--mu)}
details.more{margin-top:1rem}
details.more>summary{cursor:pointer;list-style:none;display:inline-flex;align-items:center;gap:.5rem;
background:var(--card);border:1px solid var(--rule);border-radius:99px;padding:.35rem .95rem;
font:600 .78rem/1.4 var(--mono);color:var(--fg)}
details.more>summary::-webkit-details-marker{display:none}
details.more>summary::before{content:"+";color:var(--acc);font-weight:700}
details.more[open]>summary::before{content:"−"}
details.more>summary:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
details.more .tbl{margin-top:.8rem}
.note{font-size:.82rem;color:var(--mu);margin:1rem 0 0}
footer{margin-top:2.6rem}
.id{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:.2rem 1rem;font:.75rem/1.5 var(--mono);color:var(--mu);
margin:0}
.id dd{margin:0}
@media (max-width:40rem){main{padding:1.25rem .9rem 2rem}.tile{min-width:4.6rem;height:4.6rem;font-size:2rem}}`;

/** Light variables first, the dark set in one media query, then the static rules (the contrast test reads this order). */
function css() {
  const block = (style) => Object.entries(PALETTE[style]).map(([k, v]) => `--${k}:${v}`).join(";");
  return `:root{color-scheme:light dark;${block("light")}}\n`
    + `@media (prefers-color-scheme:dark){:root{${block("dark")}}}\n${STATIC_CSS}`;
}

// The badge uses only fonts already on the reader's computer: a README image is shown through <img>, which loads none.
const SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif";
const MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace";
const MONO_ADVANCE = 72; // tenths of a pixel per character of 12px monospace (0.6 em); textLength holds every run to it
const BADGE_TEXT_X = 104; // where the right-hand text starts, after the logo, "falseok" and the divider

const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#x27;" };

/** Python's html.escape(s): &, <, >, " and ' as entities. */
function escape(s) {
  return String(s).replace(/[&<>"']/g, (c) => ESCAPES[c]);
}

/** Python's format(n, ","): a whole number with thousands commas. */
function commas(n) {
  return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/** Python's truth test: None, False, 0, "", [] and {} are false (NaN is true). */
function truthy(v) {
  if (v === null || v === undefined || v === false) return false;
  if (typeof v === "number") return v !== 0;
  if (typeof v === "bigint") return v !== 0n;
  if (typeof v === "string" || Array.isArray(v)) return v.length > 0;
  if (v instanceof Map) return v.size > 0;
  return true;
}

/** Python's str() of a JSON value read by pyjson (a Number there is a float, a whole number a BigInt). */
function pyStr(v) {
  if (typeof v === "string") return v;
  if (v === true) return "True";
  if (v === false) return "False";
  if (typeof v === "number") return Number.isFinite(v) ? floatRepr(v) : Number.isNaN(v) ? "nan" : v > 0 ? "inf" : "-inf";
  return String(v);
}

/** One `a || b` the Python way: the first truthy value, else the last. */
function or(...values) {
  for (const v of values) if (truthy(v)) return v;
  return values[values.length - 1];
}

/** Read one field from a result object, a plain object or a Map (from loadResults). */
function get(r, key) {
  if (r instanceof Map) return r.get(key);
  if (r !== null && typeof r === "object" && !Array.isArray(r)) return r[key];
  return undefined;
}

/** Flatten one result into the few fields the report shows; a missing verdict (an unreadable file) is "error". */
function row(r, i) {
  const signals = get(r, "signals");
  const ids = Array.isArray(signals) ? signals.map((s) => get(s, "id")) : [];
  return {
    name: pyStr(or(get(r, "file"), get(r, "url"), `page ${i + 1}`)),
    verdict: pyStr(or(get(r, "verdict"), "error")),
    confidence: pyStr(or(get(r, "confidence"), "")),
    reason: pyStr(or(get(r, "reason"), get(r, "error"), "")),
    signals: ids.filter(truthy).map(pyStr),
    action: pyStr(or(get(r, "action"), "")),
  };
}

/** Whole percent rounded down, so 1,239 of 1,240 never shows as 100%. */
function pct(part, whole) {
  return whole ? Math.floor((part * 100) / whole) : 0;
}

/** Tenths as the shortest decimal, e.g. 504 -> "50.4", 510 -> "51" (Python's format(t / 10, "g") for these). */
function tenths(t) {
  return t % 10 ? `${Math.floor(t / 10)}.${t % 10}` : String(Math.floor(t / 10));
}

/** The summary plus the verdict counts in display order (ok first, then most frequent, then by name). */
function tally(results) {
  const stats = results instanceof RunStats;
  const list = stats ? [] : Array.from(results);
  const rows = list.map(row);
  const counts = stats ? results.verdicts : new Map();
  const kinds = stats ? results.kinds : new Map();
  let high = stats ? results.highConfidence : 0;
  let recovered = stats ? results.recovered : 0;
  for (const [i, x] of rows.entries()) {
    counts.set(x.verdict, (counts.get(x.verdict) || 0) + 1);
    const label = get(list[i], "kind") || "default";
    kinds.set(label, (kinds.get(label) || 0) + 1);
    if (get(list[i], "recovered")) recovered++;
    if (x.confidence === "high") high += 1;
  }
  const total = stats ? results.pages : rows.length;
  const usable = counts.get("ok") || 0;
  const ordered = Array.from(counts).sort((a, b) => (a[0] !== "ok") - (b[0] !== "ok") || b[1] - a[1]
    || (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
  return {
    ordered,
    s: {
      falseok_version: version,
      checked: total,
      usable,
      not_usable: total - usable,
      usable_percent: pct(usable, total),
      high_confidence: high,
      high_confidence_percent: pct(high, total),
      verdicts: Object.fromEntries(ordered),
      kinds: Object.fromEntries(kinds), recovered,
      not_ok: rows.filter((x) => x.verdict !== "ok"),
    },
  };
}

/** The numbers behind the report, as plain JSON-ready data (rows of the not-ok pages included, uncapped). */
function summary(results) {
  return tally(results).s;
}

/** The plain-words first sentence, e.g. "1,240 pages checked: 1,198 usable, 42 not". */
function headline(s) {
  const n = s.checked;
  if (n === 0) return "No pages checked";
  const word = n === 1 ? "page" : "pages";
  if (s.not_usable === 0) return `${commas(n)} ${word} checked: all usable`;
  if (s.usable === 0) return `${commas(n)} ${word} checked: none usable`;
  return `${commas(n)} ${word} checked: ${commas(s.usable)} usable, ${commas(s.not_usable)} not`;
}

/** One self-contained HTML page for these results; same input, same bytes (the caller passes the time). */
function buildReport(results, { title = null, generated = null, showQuery = false } = {}) {
  const { s, ordered } = tally(results);
  const head = headline(s);
  const total = s.checked;
  const out = [
    "<!DOCTYPE html>",
    '<html lang="en">',
    "<head>",
    '<meta charset="utf-8">',
    '<meta name="viewport" content="width=device-width, initial-scale=1">',
    // Nothing may load from anywhere: styles are inline, the logo is inline SVG.
    "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">",
    '<meta name="referrer" content="no-referrer">',
    `<title>${escape(truthy(title) ? title : head)} - falseok report</title>`,
    `<style>${css()}</style>`,
    "</head>",
    "<body>",
    "<main>",
    `<header><div class="wm">${GHOST}<span class="wmt">false<span>ok</span></span></div>`,
  ];
  if (truthy(title)) out.push(`<p class="kick">${escape(title)}</p>`);
  out.push(`<h1>${escape(head)}</h1>`);
  out.push(`<p class="sub">falseok ${escape(version)}${truthy(generated) ? ` · ${escape(generated)}` : ""}</p></header>`);
  if (total) {
    const up = s.usable_percent;
    out.push(`<section class="top"><div class="card hero"><div class="tile" role="img" `
      + `aria-label="${up}% usable">${up}<small>%</small></div>`
      + `<div><b>usable</b><p class="sub">${up}% usable. falseok was sure (high confidence) `
      + `on ${commas(s.high_confidence)} of ${commas(total)} (${s.high_confidence_percent}%).</p></div></div>`);
    out.push('<div class="stats">'
      + stat(commas(total), "checked") + stat(commas(s.usable), "usable")
      + stat(commas(s.not_usable), "not usable", s.not_usable > 0)
      + stat(commas(s.high_confidence), "sure (high confidence)") + "</div></section>");
    out.push("<h2>Verdicts</h2>");
    out.push(`<div class="card">${ordered.map(([v, n]) => bar(v, n, total)).join("")}</div>`);
    if (Object.keys(s.kinds).some(k => k !== "default")) {
      out.push("<h2>Kinds</h2>");
      out.push(`<div class="card">${Object.entries(s.kinds).map(([k,n]) => bar(k,n,total)).join("")}</div>`);
    }
    if (s.recovered) out.push(`<p>Recovered: ${commas(s.recovered)}</p>`);
  }
  const bad = s.not_ok;
  if (!showQuery) {
    for (const row of bad) for (const field of ["name", "reason"]) {
      row[field] = row[field].replace(/([?&][^\s?&=#]*=)[^\s&#]*/gu, "$1[redacted]");
    }
  }
  if (bad.length) {
    out.push(`<h2>Pages not usable (${commas(bad.length)})</h2>`);
    const shown = bad.slice(0, MAX_ROWS);
    out.push(table(shown.slice(0, SHOW_ROWS)));
    if (shown.length > SHOW_ROWS) {
      out.push(`<details class="more"><summary>${commas(shown.length - SHOW_ROWS)} more pages</summary>`
        + `${table(shown.slice(SHOW_ROWS))}</details>`);
    }
    if (bad.length > MAX_ROWS) out.push(`<p class="note">...and ${commas(bad.length - MAX_ROWS)} more.</p>`);
  }
  const when = truthy(generated) ? ` on ${escape(generated)}` : "";
  const ident = [["falseok", escape(version)], ["generated", truthy(generated) ? escape(generated) : "–"],
    ["pages", `${commas(total)} checked, ${commas(s.not_usable)} not usable`]];
  if (bad.length) ident.push(["rows listed", `${commas(Math.min(bad.length, MAX_ROWS))} of ${commas(bad.length)}`]);
  out.push(`<footer><h2>Identity</h2><dl class="id">${ident.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}`
    + `</dl><p class="note">Checked with <a href="${REPO}">falseok</a> ${escape(version)}${when}. `
    + "This page was made on the computer that ran the check and loads nothing from the internet.</p></footer>");
  out.push("</main>", "</body>", "</html>", "");
  return out.join("\n");
}

/** One small number card: the value large, its label below (the value in the accent when it counts bad pages). */
function stat(value, label, bad = false) {
  return `<div class="card stat${bad ? " bad" : ""}"><b>${value}</b><span>${label}</span></div>`;
}

/** One labelled horizontal bar: the verdict and its count above, its share of all pages below. */
function bar(verdict, n, total) {
  const cls = verdict === "ok" ? "ok" : "bad";
  return `<div class="m"><div class="ml"><code>${escape(verdict)}</code><b>${commas(n)} · ${pct(n, total)}%</b></div>`
    + `<div class="tr"><i class="${cls}" style="width:${tenths(Math.floor((n * 1000) / total))}%"></i></div></div>`;
}

/** The not-usable pages as a table: name, verdict chip, confidence, the reason with its signal chips, what to do. */
function table(rows) {
  const out = ['<div class="tbl"><table><thead><tr><th class="c-page">Page</th><th class="c-v">Verdict</th>'
    + '<th class="c-c">Confidence</th><th>Why</th><th class="c-a">Do</th></tr></thead><tbody>'];
  for (const x of rows) {
    const why = (x.reason ? `<p class="r">${escape(x.reason)}</p>` : "")
      + (x.signals.length ? `<div class="sigs">${x.signals.map((g) => `<span class="chip">${escape(g)}</span>`).join("")}</div>` : "");
    const act = x.action ? `<span class="chip">${escape(x.action)}</span>` : "";
    out.push(`<tr><td class="name">${escape(x.name)}</td><td><span class="chip bad">${escape(x.verdict)}</span></td>`
      + `<td class="mu">${escape(x.confidence)}</td><td>${why}</td><td>${act}</td></tr>`);
  }
  out.push("</tbody></table></div>");
  return out.join("");
}

/** Write the HTML report to its own file at path and return the summary numbers (without the row list). */
function writeReport(results, path, { title = null, generated = null, showQuery = false } = {}) {
  const list = results instanceof RunStats ? results : Array.from(results);
  fs.writeFileSync(path, buildReport(list, { title, generated, showQuery }), "utf8");
  const s = summary(list);
  delete s.not_ok;
  return s;
}

/** The output of `falseok page --json` (one object or a list) as a list of results; `where` names it in errors. */
function parseResults(text, where) {
  let data;
  try {
    data = loads(text);
  } catch (e) {
    if (e instanceof RangeError) throw new Error(`${where}: not valid JSON (nested too deep)`);
    throw e;
  }
  if (data instanceof Map) return data.get("results") ?? [data];
  if (!Array.isArray(data)) throw new Error(`${where}: expected a JSON list of page results or one result object`);
  return data;
}

/** Read a saved `falseok page --json` file back into a list of results (objects come back as Map, as from pyjson). */
function loadResults(path) {
  return parseResults(fs.readFileSync(path, "utf8"), path);
}

/** Right half of the badge: "checked", "1,240 pages" or "1,240 pages · 97% usable". */
function badgeText(checked, usable) {
  if (checked === null || checked === undefined) return "checked";
  const word = checked === 1 ? "page" : "pages";
  if (usable === null || usable === undefined) return `${commas(checked)} ${word}`;
  return `${commas(checked)} ${word} · ${pct(usable, checked)}% usable`;
}

/** The brand badge (ghost, "falseok", "| checked" or "| 1,240 pages · 97% usable") as one SVG that loads nothing. */
function badgeSvg(checked = null, usable = null) {
  const none = (v) => v === null || v === undefined;
  if (!none(checked) && checked < 0 || !none(usable) && (none(checked) || !(usable >= 0 && usable <= checked))) {
    throw new RangeError("usable needs checked, and must be between 0 and checked");
  }
  const right = badgeText(checked, usable);
  const tl = [...right].length * MONO_ADVANCE;
  const w = BADGE_TEXT_X + Math.floor((tl + 9) / 10) + 15;
  const label = escape(`falseok: ${right}`);
  const fit = 'lengthAdjust="spacingAndGlyphs"';
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="32" viewBox="0 0 ${w} 32" role="img" `
    + `aria-label="${label}"><title>${label}</title>`
    + `<rect x="0.5" y="0.5" width="${w - 1}" height="31" rx="6" fill="#15181C" stroke="#FAFAF7" `
    + 'stroke-opacity="0.22"/>'
    + '<g transform="translate(4 2.3) scale(0.44)"><path fill-rule="evenodd" fill="#FAFAF7" d="M14 15 Q14 8 21 8 '
    + "H40 L50 18 V50 A4.5 4.5 0 0 1 41 50 A4.5 4.5 0 0 1 32 50 A4.5 4.5 0 0 1 23 50 A4.5 4.5 0 0 1 14 50 Z "
    + 'M22.5 30 a3 4.5 0 1 0 6 0 a3 4.5 0 1 0 -6 0 Z M35.5 30 a3 4.5 0 1 0 6 0 a3 4.5 0 1 0 -6 0 Z"/>'
    + '<path fill="#E8590C" d="M40 8 V18 H50 Z"/></g>'
    + `<g font-family="${SANS}" font-weight="700" font-size="14">`
    + `<text x="32" y="21" fill="#FAFAF7" textLength="32" ${fit}>false</text>`
    + `<text x="64" y="21" fill="#E8590C" textLength="16" ${fit}>ok</text></g>`
    + `<g font-family="${MONO}" font-size="12">`
    + '<text x="88" y="21" fill="#6F757C">|</text>'
    + `<text x="${BADGE_TEXT_X}" y="21" fill="#C9CCD0" textLength="${tenths(tl)}" ${fit}>${escape(right)}</text>`
    + "</g></svg>";
}

/** The README line for a badge file saved from badgeSvg(): the image, linked to the repo (or a report). */
function badgeMarkdown(checked = null, usable = null, { image = "falseok-badge.svg", link = REPO } = {}) {
  return `[![checked with falseok: ${badgeText(checked, usable)}](${image})](${link})`;
}

/** The one optional hint after a large run, for stderr on a terminal only; null for small runs or FALSEOK_QUIET=1. */
function suggestionLine(nPages) {
  const quiet = strip(process.env.FALSEOK_QUIET || "");
  if (quiet !== "" && quiet !== "0") return null;
  if (nPages < SUGGEST_MIN) return null;
  return `falseok: ${commas(nPages)} pages checked. A shareable report: falseok page ... --json > results.json, then `
    + "falseok report results.json -o report.html (FALSEOK_QUIET=1 hides this line)";
}

module.exports = {
  REPO, MAX_ROWS, SUGGEST_MIN, summary, buildReport, writeReport, parseResults, loadResults, badgeSvg, badgeMarkdown,
  suggestionLine,
};
