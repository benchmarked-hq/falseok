"use strict";
// Shareable results: a self-contained HTML report, a README badge and one optional hint line; the same bytes as the
// Python package's report.py. The report loads nothing from the network (no fonts, images, scripts or tracking); its
// only links are the footer's links to the falseok repository.
const fs = require("fs");
const { loads, floatRepr } = require("./pyjson");
const { strip } = require("./text");
const { version } = require("../package.json");

const REPO = "https://github.com/benchmarked-hq/falseok";
const MAX_ROWS = 500; // rows of the not-ok table; the rest is counted in one "...and N more" line
const SUGGEST_MIN = 100; // runs smaller than this never print the hint line

// The ghost logo (64x64 grid), drawn with currentColor so it follows light and dark.
const GHOST = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="28" height="28" aria-hidden="true">'
  + '<path fill-rule="evenodd" fill="currentColor" d="M14 15 Q14 8 21 8 H40 L50 18 V50 A4.5 4.5 0 0 1 41 50 '
  + "A4.5 4.5 0 0 1 32 50 A4.5 4.5 0 0 1 23 50 A4.5 4.5 0 0 1 14 50 Z M22.5 30 a3 4.5 0 1 0 6 0 a3 4.5 0 1 0 -6 0 "
  + 'Z M35.5 30 a3 4.5 0 1 0 6 0 a3 4.5 0 1 0 -6 0 Z"/><path fill="#E8590C" d="M40 8 V18 H50 Z"/></svg>';

const CSS = `:root{--bg:#FAFAF7;--card:#fff;--line:#E3E1D9;--ink:#15181C;--sub:#4A4F57;--track:#E4E2DA;--bar:#15181C;
--bad:#E8590C;--badt:#B8440A;--link:#0969da;color-scheme:light dark}
@media (prefers-color-scheme:dark){:root{--bg:#0d1117;--card:#15181C;--line:#30353D;--ink:#FAFAF7;--sub:#B4B8BF;
--track:#2B3038;--bar:#D9D7CF;--badt:#FF9259;--link:#4493f8}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",
"Noto Sans",Helvetica,Arial,sans-serif}
main{max-width:960px;margin:0 auto;padding:24px 16px 40px}
header{display:flex;align-items:center;gap:10px;color:var(--ink)}
header b{font-size:18px}header b span{color:var(--bad)}
h1{font-size:24px;line-height:1.25;margin:16px 0 4px}
h2{font-size:17px;margin:28px 0 10px}
.sub{color:var(--sub);margin:0}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px 16px}
.bars{list-style:none;margin:0;padding:0}
.bars li{display:grid;grid-template-columns:minmax(90px,150px) 1fr auto;gap:10px;align-items:center;margin:6px 0}
.track{background:var(--track);height:10px;border-radius:5px;overflow:hidden}
.fill{background:var(--bar);height:100%}
.fill.bad{background:var(--bad)}
.n{font-variant-numeric:tabular-nums;color:var(--sub);text-align:right}
.wrap{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:14px}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--sub);font-weight:600}
td.name{word-break:break-all;max-width:320px}
code{font:13px ui-monospace,SFMono-Regular,Menlo,monospace;color:var(--badt)}
footer{margin-top:32px;color:var(--sub);font-size:13px}
a{color:var(--link)}`;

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
  const rows = Array.from(results, (r, i) => row(r, i));
  const counts = new Map();
  let high = 0;
  for (const x of rows) {
    counts.set(x.verdict, (counts.get(x.verdict) || 0) + 1);
    if (x.confidence === "high") high += 1;
  }
  const total = rows.length;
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
function buildReport(results, { title = null, generated = null } = {}) {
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
    `<style>${CSS}</style>`,
    "</head>",
    "<body>",
    "<main>",
    `<header>${GHOST}<b>false<span>ok</span></b></header>`,
  ];
  if (truthy(title)) out.push(`<p class="sub">${escape(title)}</p>`);
  out.push(`<h1>${escape(head)}</h1>`);
  if (total) {
    out.push(`<p class="sub">${s.usable_percent}% usable. falseok was sure (high confidence) on `
      + `${commas(s.high_confidence)} of ${commas(total)} (${s.high_confidence_percent}%).</p>`);
    out.push("<h2>Verdicts</h2>");
    out.push('<div class="card"><ul class="bars">');
    for (const [verdict, n] of ordered) {
      const cls = verdict === "ok" ? "fill" : "fill bad";
      out.push(`<li><code>${escape(verdict)}</code><div class="track"><div class="${cls}" `
        + `style="width:${tenths(Math.floor((n * 1000) / total))}%"></div></div><span class="n">${commas(n)}</span></li>`);
    }
    out.push("</ul></div>");
  }
  const bad = s.not_ok;
  if (bad.length) {
    out.push(`<h2>Pages not usable (${commas(bad.length)})</h2>`);
    out.push('<div class="wrap"><table>');
    out.push("<thead><tr><th>Page</th><th>Verdict</th><th>Confidence</th><th>Why</th><th>Do</th></tr></thead>");
    out.push("<tbody>");
    for (const x of bad.slice(0, MAX_ROWS)) {
      let why = x.reason;
      if (x.signals.length) why = why ? `${why} [${x.signals.join(", ")}]` : x.signals.join(", ");
      out.push(`<tr><td class="name">${escape(x.name)}</td><td><code>${escape(x.verdict)}</code></td>`
        + `<td>${escape(x.confidence)}</td><td>${escape(why)}</td><td>${escape(x.action)}</td></tr>`);
    }
    out.push("</tbody></table></div>");
    if (bad.length > MAX_ROWS) out.push(`<p class="sub">...and ${commas(bad.length - MAX_ROWS)} more.</p>`);
  }
  const when = truthy(generated) ? ` on ${escape(generated)}` : "";
  out.push(`<footer>Checked with <a href="${REPO}">falseok</a> ${escape(version)}${when}. `
    + "This page was made on the computer that ran the check and loads nothing from the internet.</footer>");
  out.push("</main>", "</body>", "</html>", "");
  return out.join("\n");
}

/** Write the HTML report to its own file at path and return the summary numbers (without the row list). */
function writeReport(results, path, { title = null, generated = null } = {}) {
  const list = Array.from(results);
  fs.writeFileSync(path, buildReport(list, { title, generated }), "utf8");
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
  if (data instanceof Map) return [data];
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
