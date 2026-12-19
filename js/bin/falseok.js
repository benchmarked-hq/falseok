#!/usr/bin/env node
"use strict";
// Command line: falseok page ... / api ... / report ... / badge ... (the same options, output and exit codes as the
// Python package).
const fs = require("fs");
const pathlib = require("path");
const { checkPage, checkApi, checkPagesWithMemory, SiteMemory, RunStats, loadSignatures, version } = require("../index.js");
const { PRIORITY } = require("../lib/page");
const { summary, buildReport, badgeSvg, badgeMarkdown, parseResults, suggestionLine } = require("../lib/report");
const { loads } = require("../lib/pyjson");
const { strip, splitlines } = require("../lib/text");

const USAGE = "usage: falseok [-h] [--version] {page,api,report,badge,data} ...";
const PAGE_USAGE = "usage: falseok page [-h] [--status STATUS] [--headers FILE] [--header 'NAME: VALUE'] [--url URL]\n"
  + "                    [--final-url URL] [--signatures SIGNATURES] [--extra-signatures FILE]\n"
  + "                    [--disable ID[,ID...]] [--allow CATEGORY[,CATEGORY...]] [--min-text N] [--urls FILE]\n"
  + "                    [--memory FILE] [--expect TEXT] [--expect-all TEXT] [--expect-pattern REGEX]\n"
  + "                    [--fail-rate RATE] [--fail-rate-min N] [--json]\n"
  + "                    files [files ...]";
const API_USAGE = "usage: falseok api [-h] [--status STATUS] [--headers FILE] [--url URL] [--empty-is-error] [--expect TEXT]\n"
  + "                   [--expect-keys PATH[,PATH...]] [--json]\n"
  + "                   [--header NAME:VALUE] [--final-url URL] [--expect-more] [--expect-all TEXT] [--expect-pattern REGEX] file [file ...]";
const API_HELP = `${API_USAGE}

positional arguments:
  file              the response body, or - for stdin

options:
  -h, --help        show this help message and exit
  --status STATUS   the HTTP status you got
  --headers FILE    the response headers you got: a file of 'Name: value' lines (what \`curl -D FILE\` saves) or a JSON
                    object
  --url URL         the address you asked for
  --empty-is-error  treat an empty answer ([], {}, {"data": []} ...) as empty_shell instead of ok
  --expect TEXT     a good answer contains this text (repeatable: any of them)
  --expect-keys PATH[,PATH...]
                    dotted paths that must exist and not be null in the JSON (data.items, items.0.id)
  --json
`;
const API_OPTIONS = {
  "--status": ["status", true], "--headers": ["headers", true], "--url": ["url", true],
  "--header": ["header", true, true], "--final-url": ["finalUrl", true], "--expect-more": ["expectMore", false],
  "--expect-all": ["expectAll", true, true], "--expect-pattern": ["expectPattern", true],
  "--empty-is-error": ["emptyIsError", false], "--json": ["json", false], "--help": ["help", false],
  "--expect": ["expect", true, true], "--expect-keys": ["expectKeys", true],
};
const REPORT_USAGE = "usage: falseok report [-h] [-o FILE] [--title TITLE] results";
const REPORT_HELP = `${REPORT_USAGE}

positional arguments:
  results               the saved output of \`falseok page ... --json\`, or - for stdin

options:
  -h, --help            show this help message and exit
  -o FILE, --output FILE
                        where to write it (default report.html)
  --show-query          include URL query values in the report
  --title TITLE         the page's title (default: the headline numbers)
`;
const BADGE_USAGE = "usage: falseok badge [-h] [-o FILE] [results]";
const BADGE_HELP = `${BADGE_USAGE}

positional arguments:
  results               the saved output of \`falseok page ... --json\`, or - for stdin; without it the badge just says
                        'checked'

options:
  -h, --help            show this help message and exit
  -o FILE, --output FILE
                        where to write the SVG (default falseok-badge.svg)
`;
// name -> [key, takes a value, repeatable, name in argparse's messages]
const REPORT_OPTIONS = {
  "-o": ["output", true, false, "-o/--output"], "--output": ["output", true, false, "-o/--output"],
  "--show-query": ["showQuery", false], "--title": ["title", true], "--help": ["help", false],
};
const BADGE_OPTIONS = {
  "-o": ["output", true, false, "-o/--output"], "--output": ["output", true, false, "-o/--output"], "--help": ["help", false],
};
// Commands that live only in the Python package for now.
const PYTHON_ONLY = { data: "the dataset check (falseok data)" };
const PAGE_HELP = `${PAGE_USAGE}

Is this HTML page real content or a block page?

positional arguments:
  files                 HTML files, or - for stdin

options:
  -h, --help            show this help message and exit
  --status STATUS       the HTTP status you got
  --headers FILE        the response headers you got: a file of 'Name: value' lines (what \`curl -D FILE\` saves) or a
                        JSON object
  --header 'NAME: VALUE'
                        one response header (repeatable; added to --headers)
  --url URL             the address you asked for (applies to every file given)
  --final-url URL       the address you ended up at after redirects; may be relative to --url (applies to every file
                        given)
  --signatures SIGNATURES
                        use your own signatures JSON file
  --extra-signatures FILE
                        more rules on top of the signatures, same JSON format; a rule with the id of an existing one
                        replaces it
  --disable ID[,ID...]  ignore these signal ids (repeatable)
  --allow CATEGORY[,CATEGORY...]
                        accept these categories, e.g. login_wall when you scrape behind a login (repeatable)
  --min-text N          minimum visible text length (default 150)
  --expect-keys PATH    require JSON paths
  --urls FILE           the address of each file: a JSON object {"a.html": "https://..."} (or [address, final
                        address]), or lines 'a.html<TAB>address[<TAB>final address]'; a file is found by the name you
                        typed or by its file name
  --memory FILE         remember the site's pages in FILE (made if missing, saved after): a deep address that shows
                        the home page or a page seen at other paths becomes soft_404; needs --url or --urls, checks in
                        one process
  --expect TEXT         a good page contains this text (repeatable: any of them); without it an ok page is
                        missing_content
  --expect-all TEXT     a good page contains this text too (repeatable: all of them)
  --expect-pattern REGEX
                        a good page matches this regular expression
  --brake-rate RATE     alias for --fail-rate
  --fail-rate RATE      after the run, exit with code 3 and one line per site on stderr when more than this share of
                        the pages (0 to 1) were not ok: per site over its last 50 pages when --url or --urls give
                        addresses, else over the whole run
  --fail-rate-min N     pages a site (or the run) needs before --fail-rate judges it (default 20)
  --json
`;
const HELP = `${USAGE}

Catch the 200 OK that isn't.

positional arguments:
  {page,api,report,badge,data}
    page                is this HTML page real content or a block page?
    api                 is this JSON answer the data, or an error dressed as 200 OK?
    report              turn \`falseok page --json\` results into one HTML page you can share
    badge               write a README badge (SVG) and print the markdown line for it
    data                the dataset check: only in the Python package (pip install falseok)

options:
  -h, --help            show this help message and exit
  --version             show program's version number and exit
`;
// name -> [key, takes a value, repeatable]
const PAGE_OPTIONS = {
  "--status": ["status", true], "--headers": ["headers", true], "--header": ["header", true, true],
  "--url": ["url", true], "--final-url": ["finalUrl", true], "--signatures": ["signatures", true],
  "--extra-signatures": ["extraSignatures", true], "--disable": ["disable", true, true], "--allow": ["allow", true, true],
  "--min-text": ["minText", true], "--expect-keys": ["expectKeys", true], "--urls": ["urls", true], "--memory": ["memory", true], "--json": ["json", false],
  "--expect": ["expect", true, true], "--expect-all": ["expectAll", true, true], "--expect-pattern": ["expectPattern", true],
  "--brake-rate": ["failRate", true], "--fail-rate": ["failRate", true], "--fail-rate-min": ["failRateMin", true], "--help": ["help", false],
};
const ERRNO = { ENOENT: [2, "No such file or directory"], EACCES: [13, "Permission denied"], EISDIR: [21, "Is a directory"],
  ENOTDIR: [20, "Not a directory"], EPERM: [1, "Operation not permitted"] };

/** A usage error, reported the way argparse does (usage line, message, exit code 2). */
class UsageError extends Error {
  constructor(message, usage) {
    super(message);
    this.usage = usage;
  }
}

/** Python's int() of an option value, or a usage error naming the option. */
function toInt(value, name, usage) {
  if (!/^\s*[+-]?[0-9]+(?:_[0-9]+)*\s*$/.test(value)) throw new UsageError(`argument ${name}: invalid int value: '${value}'`, usage);
  return parseInt(value.trim().replace(/_/g, ""), 10);
}

/** The page subcommand's arguments as an object, with argparse's rules (unique prefixes, --opt=value, "--"). */
function parsePage(argv) {
  const args = parseOptions(argv, PAGE_OPTIONS, PAGE_USAGE);
  if (args.help) return args;
  if (!args.files.length) throw new UsageError("the following arguments are required: files", PAGE_USAGE);
  if (args.status !== undefined) args.status = toInt(args.status, "--status", PAGE_USAGE);
  if (args.minText !== undefined) args.minText = toInt(args.minText, "--min-text", PAGE_USAGE);
  if (args.failRate !== undefined) {
    if (!/^\s*[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?\s*$/.test(args.failRate)) {
      throw new UsageError(`argument --fail-rate: invalid float value: '${args.failRate}'`, PAGE_USAGE);
    }
    args.failRate = Number(args.failRate);
  }
  if (args.failRateMin !== undefined) args.failRateMin = toInt(args.failRateMin, "--fail-rate-min", PAGE_USAGE);
  return args;
}

/** The api subcommand's files and options. */
function parseApi(argv) {
  const args = parseOptions(argv, API_OPTIONS, API_USAGE);
  if (args.help) return args;
  if (!args.files.length) throw new UsageError("the following arguments are required: file", API_USAGE);
  args.api = true;
  if (args.status !== undefined) args.status = toInt(args.status, "--status", API_USAGE);
  return args;
}

/** The report subcommand's arguments: one results file, -o/--output and --title. */
function parseReport(argv) {
  const args = parseOptions(argv, REPORT_OPTIONS, REPORT_USAGE);
  if (args.help) return args;
  if (!args.files.length) throw new UsageError("the following arguments are required: results", REPORT_USAGE);
  if (args.files.length > 1) throw new UsageError(`unrecognized arguments: ${args.files.slice(1).join(" ")}`, USAGE);
  if (args.output === undefined) args.output = "report.html";
  return args;
}

/** The badge subcommand's arguments: an optional results file and -o/--output. */
function parseBadge(argv) {
  const args = parseOptions(argv, BADGE_OPTIONS, BADGE_USAGE);
  if (args.help) return args;
  if (args.files.length > 1) throw new UsageError(`unrecognized arguments: ${args.files.slice(1).join(" ")}`, USAGE);
  if (args.output === undefined) args.output = "falseok-badge.svg";
  return args;
}

/** Options and positional arguments of one subcommand, with argparse's rules (unique prefixes, --opt=value, "--"). */
function parseOptions(argv, OPTIONS, usage) {
  const args = { files: [], header: [], disable: [], allow: [], expect: [], expectAll: [], json: false, emptyIsError: false, help: false };
  let rest = false;
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (rest || a === "-" || !a.startsWith("-")) {
      args.files.push(a);
      continue;
    }
    if (a === "--") {
      rest = true;
      continue;
    }
    if (a === "-h") {
      args.help = true;
      continue;
    }
    const eq = a.indexOf("=");
    const given = eq > 0 ? a.slice(0, eq) : a;
    let name = OPTIONS[given] ? given : null;
    if (!name && given.startsWith("--")) {
      const hits = Object.keys(OPTIONS).filter((k) => k.startsWith(given));
      if (hits.length > 1) throw new UsageError(`ambiguous option: ${given} could match ${hits.join(", ")}`, usage);
      name = hits[0] || null;
    }
    if (!name) throw new UsageError(`unrecognized arguments: ${a}`, USAGE);
    const [key, takes, many, label = name] = OPTIONS[name];
    let value = true;
    if (takes) {
      if (eq > 0) value = a.slice(eq + 1);
      else if (i + 1 < argv.length && (argv[i + 1] === "-" || !argv[i + 1].startsWith("-"))) value = argv[++i];
      else throw new UsageError(`argument ${label}: expected one argument`, usage);
    } else if (eq > 0) throw new UsageError(`argument ${label}: ignored explicit argument '${a.slice(eq + 1)}'`, usage);
    if (many) args[key].push(value);
    else args[key] = value;
  }
  return args;
}

/** Python's json.dumps(value, indent=2, ensure_ascii=False), with the keys in `floats` written as Python floats. */
function pyJson(value, floats, pad = "", key = null) {
  if (value === null || value === undefined) return "null";
  if (typeof value === "number") return floats.has(key) ? pyFloat(value) : String(value);
  if (typeof value === "string" || typeof value === "boolean") return JSON.stringify(value);
  const inner = `${pad}  `;
  if (Array.isArray(value)) {
    if (!value.length) return "[]";
    return `[\n${value.map((v) => inner + pyJson(v, floats, inner)).join(",\n")}\n${pad}]`;
  }
  const keys = Object.keys(value);
  if (!keys.length) return "{}";
  return `{\n${keys.map((k) => `${inner}${JSON.stringify(k)}: ${pyJson(value[k], floats, inner, k)}`).join(",\n")}\n${pad}}`;
}

/** Python's repr() of a float: 120 -> "120.0", 1e16 -> "1e+16", 0.00001 -> "1e-05". */
function pyFloat(x) {
  if (Number.isNaN(x)) return "NaN";
  if (!Number.isFinite(x)) return x > 0 ? "Infinity" : "-Infinity";
  if (x === 0) return Object.is(x, -0) ? "-0.0" : "0.0";
  const [mant, e] = x.toExponential().split("e");
  const exp = Number(e);
  const sign = mant[0] === "-" ? "-" : "";
  const digits = mant.replace(/[-.]/g, "");
  if (exp < -4 || exp >= 16) {
    const m = digits.length > 1 ? `${digits[0]}.${digits.slice(1)}` : digits;
    return `${sign}${m}e${exp < 0 ? "-" : "+"}${String(Math.abs(exp)).padStart(2, "0")}`;
  }
  if (exp < 0) return `${sign}0.${"0".repeat(-exp - 1)}${digits}`;
  const whole = digits.slice(0, exp + 1).padEnd(exp + 1, "0");
  const frac = digits.slice(exp + 1);
  return `${sign}${whole}.${frac || "0"}`;
}

/** Python's format(x, "g"): six significant digits, trailing zeros dropped. */
function pyG(x) {
  if (Number.isNaN(x)) return "nan";
  if (!Number.isFinite(x)) return x > 0 ? "inf" : "-inf";
  if (x === 0) return Object.is(x, -0) ? "-0" : "0";
  const sign = x < 0 ? "-" : "";
  // The exact decimal digits of |x|, rounded to 6 significant digits half to even (JS rounds ties up).
  const a = Math.abs(x);
  const full = a >= 1e21 ? BigInt(a).toString() : a.toFixed(100);
  const [int, frac = ""] = full.split(".");
  let all = (int + frac).replace(/^0+/, "");
  let exp = int.replace(/^0+/, "").length - 1;
  if (int.replace(/^0+/, "") === "") exp = -(frac.length - frac.replace(/^0+/, "").length) - 1;
  all = all.replace(/0+$/, "");
  let head = all.slice(0, 6).padEnd(6, "0");
  const tail = all.slice(6);
  if (tail && (tail[0] > "5" || (tail[0] === "5" && (/[1-9]/.test(tail.slice(1)) || Number(head[5]) % 2 === 1)))) {
    head = String(Number(head) + 1);
    if (head.length > 6) {
      head = head.slice(0, 6);
      exp += 1;
    }
  }
  const digits = head.replace(/0+$/, "") || "0";
  if (exp < -4 || exp >= 6) {
    const m = digits.length > 1 ? `${digits[0]}.${digits.slice(1)}` : digits;
    return `${sign}${m}e${exp < 0 ? "-" : "+"}${String(Math.abs(exp)).padStart(2, "0")}`;
  }
  if (exp < 0) return `${sign}0.${"0".repeat(-exp - 1)}${digits}`;
  const whole = digits.slice(0, exp + 1).padEnd(exp + 1, "0");
  const rest = digits.slice(exp + 1);
  return `${sign}${whole}${rest ? `.${rest}` : ""}`;
}

/** An OSError's strerror, as Python names it. */
function strerror(e) {
  return (ERRNO[e.code] || [0, e.message])[1];
}

/** Read a JSON file the way the Python package does; errors name the file. */
function readJson(path, what) {
  const text = readFile(path).toString("utf8");
  try {
    return JSON.parse(text);
  } catch (e) {
    throw new Error(`${path}: ${what} (${e.message})`);
  }
}

/** fs.readFileSync whose errors read like Python's "[Errno 2] No such file or directory: 'x'". */
function readFile(path) {
  try {
    return fs.readFileSync(path);
  } catch (e) {
    const [no, msg] = ERRNO[e.code] || [Math.abs(e.errno || 0), e.message];
    throw new Error(`[Errno ${no}] ${msg}: '${path}'`);
  }
}

/** Python's str.lstrip() on Latin-1 text: also drops \x1c-\x1f, \x85 and \xa0. */
function lstrip(s) {
  return s.replace(/^[\s\x1c-\x1f\x85\xa0]+/, "");
}

/** The response headers from --headers (raw lines or a JSON object) and --header, or null when none were given. */
function readHeaders(args) {
  let headers = null;
  if (args.headers) {
    const raw = readFile(args.headers);
    headers = raw.toString("latin1");
    if (lstrip(headers)[0] === "{") {
      try {
        headers = JSON.parse(raw.toString("utf8"));
      } catch (e) {
        throw new Error(`${args.headers}: starts like JSON but is not valid JSON (${e.message})`);
      }
      if (!headers || typeof headers !== "object" || Array.isArray(headers)) {
        throw new Error(`${args.headers}: expected a JSON object of header names and values`);
      }
    }
  }
  if (!args.header.length) return headers;
  const pairs = headers === null ? [] : typeof headers === "string" ? [] : Object.entries(headers);
  let text = typeof headers === "string" ? headers : null;
  for (const h of args.header) {
    const i = h.indexOf(":");
    if (i <= 0) throw new Error(`--header must look like 'Name: value', got '${h}'`);
    if (text !== null) text += `\r\n${h}`;
    else pairs.push([h.slice(0, i), h.slice(i + 1)]);
  }
  return text !== null ? text : pairs;
}

/** The --urls file as Map {file name: [url, final url or null]}: a JSON object or "name<TAB>url[<TAB>final]" lines. */
function readUrls(path) {
  const text = readFile(path).toString("utf8").replace(/^﻿/, "");
  const found = new Map();
  if (lstrip(text)[0] === "{") {
    let data;
    try {
      data = loads(text);
    } catch (e) {
      if (e instanceof RangeError) throw e;
      throw new Error(`${path}: starts like JSON but is not valid JSON (${e.message})`);
    }
    for (const [name, v] of data) {
      const pair = typeof v === "string" ? [v] : v;
      if (!Array.isArray(pair) || pair.length < 1 || pair.length > 2 || !pair.every((x) => typeof x === "string")) {
        throw new Error(`${path}: ${name}: expected an address or [address, final address]`);
      }
      found.set(name, [pair[0], pair.length > 1 ? pair[1] : null]);
    }
    return found;
  }
  splitlines(text).forEach((line, i) => {
    const s = strip(line);
    if (!s || s[0] === "#") return;
    const parts = line.replace(/[\r\n]+$/, "").split("\t");
    if (![2, 3].includes(parts.length) || !parts[0] || !parts[1]) {
      throw new Error(`${path}, line ${i + 1}: expected file name<TAB>address[<TAB>final address]`);
    }
    found.set(parts[0], [parts[1], parts.length > 2 && parts[2] ? parts[2] : null]);
  });
  return found;
}

const BRAKE = 3; // exit code: --fail-rate tripped (0 ok, 1 a page not ok, 2 an unreadable input or a usage error)

/** [limit, min pages] from --fail-rate / --fail-rate-min, or null without --fail-rate. A bad value stops here. */
function brakeLimits(args) {
  if (args.failRate === undefined) {
    if (args.failRateMin !== undefined) throw new Error("--fail-rate-min needs --fail-rate");
    return null;
  }
  if (!(args.failRate >= 0 && args.failRate <= 1)) throw new Error(`--fail-rate must be between 0 and 1, got ${pyG(args.failRate)}`);
  const least = args.failRateMin === undefined ? 20 : args.failRateMin;
  if (least < 1) throw new Error(`--fail-rate-min must be 1 or more, got ${least}`);
  return [args.failRate, least];
}

/** The lines to print when the run is over the limit: one per site over it, else one for the whole run. */
function brakeLines(stats, limit) {
  const lines = stats.tripped(limit).map(([h, r, n]) => `falseok: fail rate over ${pyG(limit)} for ${h}: ${Math.round(r * n)} of the last ${n} pages not ok`);
  if (!stats.eligible() && stats.pages >= stats.minPages && stats.rate() > limit) {
    lines.push(`falseok: fail rate over ${pyG(limit)} for all pages: ${stats.notOk} of ${stats.pages} not ok`);
  }
  return lines;
}

/** The site memory saved at path, or a new empty one when the file does not exist yet. */
function readMemory(path) {
  if (!fs.existsSync(path)) return new SiteMemory();
  readFile(path); // a file that cannot be read is reported like any other unreadable file
  try {
    return SiteMemory.load(path);
  } catch (e) {
    throw new Error(`${path}: ${e.message}`); // the same line as the Python command: the path, then the reason
  }
}

/** The page subcommand: check each file, print one line (or JSON; the hint line after 100+ files on a terminal), return
 * the worst exit code. */
function page(args, out, err, tty) {
  const split = (values) => {
    const s = new Set();
    for (const v of values) for (const x of v.split(",")) if (x.trim()) s.add(x.trim());
    return s.size ? s : null;
  };
  const off = split(args.disable);
  const brake = brakeLimits(args);
  const stats = brake ? new RunStats(50, brake[1]) : null;
  const allow = split(args.allow);
  if (allow) {
    const bad = Array.from(allow).filter((c) => !PRIORITY.includes(c)).map((c) => `'${c}'`).sort();
    if (bad.length) throw new Error(`unknown category ${bad.join(", ")}: valid ones are ${PRIORITY.join(", ")}`);
  }
  const sigs = args.api ? null : loadSignatures({
    signatures: args.signatures ? readJson(args.signatures, "not valid JSON") : null,
    extraSignatures: args.extraSignatures ? readJson(args.extraSignatures, "not valid JSON") : null,
    disableIds: off,
  });
  const status = args.status === undefined ? null : args.status;
  if (status !== null && !(status >= 100 && status <= 599)) throw new Error(`--status must be between 100 and 599, got ${status}`);
  const headers = readHeaders(args);
  const urls = args.urls ? readUrls(args.urls) : null;
  if (args.memory && !(args.url || (urls && urls.size))) throw new Error("--memory needs the pages' addresses: give --url or --urls");
  const memory = args.memory ? readMemory(args.memory) : null;
  const many = args.files.length > 1;
  const opts = { status, minText: args.minText, signatures: sigs, headers, url: args.url === undefined ? null : args.url,
    finalUrl: args.finalUrl === undefined ? null : args.finalUrl, disableIds: off, allowCategories: allow };
  if (args.api) Object.assign(opts, { emptyIsError: args.emptyIsError, expectMore: args.expectMore });
  const expect = expectOf(args);
  if (expect !== null) opts.expect = expect;
  const where = (path) => {
    const pair = urls && (urls.get(path) || urls.get(pathlib.basename(path)));
    return pair ? { url: pair[0], finalUrl: pair[1] } : {};
  };
  const results = [];
  const pending = [];
  let worst = 0;
  let stdin = null;
  const report = (path, r) => {
    if (r.verdict !== "ok") worst = Math.max(worst, 1);
    if (stats) stats.add(r, where(path).url || args.url || null);
    if (args.json) results.push({ file: path, ...r });
    else out(`${many ? `${path}: ` : ""}${say(r)}\n`);
  };
  for (const path of args.files) {
    let data;
    try {
      if (path === "-") {
        if (stdin === null) stdin = fs.readFileSync(0);
        data = stdin;
      } else data = fs.readFileSync(path);
    } catch (e) {
      err(`falseok: ${path}: ${strerror(e)}\n`);
      worst = 2;
      if (args.json) {
        const entry = { file: path, verdict: null, error: strerror(e) };
        if (memory) pending.push([path, null, entry]);
        else results.push(entry);
      }
      continue;
    }
    if (memory) pending.push([path, data, null]);
    else report(path, (args.api ? checkApi : checkPage)(data, { ...opts, ...where(path) }));
  }
  if (pending.length) {
    // One process, two passes: every page is judged against all the others.
    const items = pending.filter((p) => p[2] === null).map(([path, data]) => ({ html: data, ...where(path) }));
    const checked = checkPagesWithMemory(items, { ...opts, memory });
    let k = 0;
    for (const [path, , entry] of pending) {
      if (entry === null) report(path, checked[k++]);
      else results.push(entry);
    }
  }
  if (memory) memory.save(args.memory);
  if (args.json) out(`${envelope(results)}\n`);
  else if (args.files.length >= 100 && tty) {
    const hint = suggestionLine(args.files.length);
    if (hint) err(`${hint}\n`);
  }
  if (stats) {
    const lines = brakeLines(stats, brake[0]);
    for (const line of lines) err(`${line}\n`);
    if (lines.length && worst !== 2) return BRAKE;
  }
  return worst;
}

/** fs.writeFileSync of UTF-8 text whose errors read like Python's "[Errno 2] No such file or directory: 'x'". */
function writeText(path, text) {
  try {
    fs.writeFileSync(path, text, "utf8");
  } catch (e) {
    const [no, msg] = ERRNO[e.code] || [Math.abs(e.errno || 0), e.message];
    throw new Error(`[Errno ${no}] ${msg}: '${path}'`);
  }
}

/** The output of `falseok page --json` read from a file, or from stdin for "-". */
function readResults(path) {
  if (path !== "-") return parseResults(readFile(path).toString("utf8"), path);
  let data;
  try {
    data = loads(fs.readFileSync(0, "utf8"));
  } catch (e) {
    if (e instanceof RangeError) throw new Error("the file's JSON is nested too deep");
    throw e;
  }
  if (data instanceof Map) return data.get("results") ?? [data];
  if (!Array.isArray(data)) throw new Error("-: expected a JSON list of page results or one result object");
  return data;
}

/** Local time as Python's time.strftime("%Y-%m-%d %H:%M"). */
function now() {
  const d = new Date();
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

/** The report subcommand: write the HTML report and print one line of numbers. */
function reportCmd(args, out) {
  const results = readResults(args.files[0]);
  writeText(args.output, buildReport(results, { title: args.title === undefined ? null : args.title, generated: now(), showQuery: args.showQuery }));
  const s = summary(results);
  out(`${args.output}: ${s.checked} page${s.checked === 1 ? "" : "s"}, ${s.usable} usable (${s.usable_percent}%)\n`);
  return 0;
}

/** The badge subcommand: write the SVG badge and print the README line for it. */
function badgeCmd(args, out) {
  let checked = null;
  let usable = null;
  if (args.files.length) ({ checked, usable } = summary(readResults(args.files[0])));
  writeText(args.output, badgeSvg(checked, usable));
  out(`${badgeMarkdown(checked, usable, { image: args.output })}\n`);
  return 0;
}

/** One result as the plain line the CLI prints (without the file name). */
function say(r) {
  const who = r.vendor ? ` [${r.vendor}]` : "";
  const wait = r.retry_after !== null ? `, retry after ${pyG(r.retry_after)} s` : "";
  return `${r.verdict}${who}: ${r.reason} -> ${r.action} (${r.confidence} confidence${wait})`;
}

/** expect from --expect (any of them), --expect-all, --expect-pattern and --expect-keys; null when none given. A bad
 * value stops here, before any file is read. */
function expectOf(args) {
  const parts = {};
  if (args.expect && args.expect.length) parts.any = args.expect;
  if (args.expectAll && args.expectAll.length) parts.all = args.expectAll;
  if (args.expectPattern !== undefined) parts.pattern = args.expectPattern;
  if (args.expectKeys !== undefined) {
    const keys = args.expectKeys.split(",").map((k) => k.trim()).filter((k) => k);
    parts.keys = keys.length ? keys : args.expectKeys;
  }
  if (!Object.keys(parts).length) return null;
  try {
    require("../lib/expect").prepare(parts);
  } catch (e) {
    throw new Error(e.message);
  }
  return parts;
}

/** Version 1 JSON for a batch of any size. */
function envelope(entries) {
  const results = entries.filter(r => !("error" in r));
  const errors = entries.filter(r => "error" in r);
  const verdicts = {};
  for (const r of results) verdicts[r.verdict] = (verdicts[r.verdict] || 0) + 1;
  const summary = { checked: results.length, not_ok: results.filter(r => !r.ok).length, errors: errors.length, verdicts };
  return pyJson({schema_version: 1, falseok_version: version, results, errors, summary}, new Set(["retry_after"]));
}

/** Run the command line on argv; returns the exit code. out/err write text (stdout/stderr by default); tty says whether
 * err is a terminal (the hint line is only printed there). */
function main(argv = process.argv.slice(2), out = (s) => process.stdout.write(s), err = (s) => process.stderr.write(s),
  tty = Boolean(process.stderr.isTTY)) {
  try {
    const cmd = argv.find((a) => !a.startsWith("-"));
    const at = cmd === undefined ? argv.length : argv.indexOf(cmd);
    for (const a of argv.slice(0, at)) {
      if (a === "-h" || "--help".startsWith(a) && a.length > 2) {
        out(HELP);
        return 0;
      }
      if (a.length > 2 && "--version".startsWith(a)) {
        out(`falseok ${version}\n`);
        return 0;
      }
      throw new UsageError(`unrecognized arguments: ${a}`, USAGE);
    }
    if (cmd === undefined) throw new UsageError("the following arguments are required: cmd", USAGE);
    if (PYTHON_ONLY[cmd]) {
      err(`falseok: ${PYTHON_ONLY[cmd]} is only in the Python package: pip install falseok\n`);
      return 2;
    }
    // name -> [parse, help, run]
    const COMMANDS = {
      page: [parsePage, PAGE_HELP, (a) => page(a, out, err, tty)],
      api: [parseApi, API_HELP, (a) => page(a, out, err, tty)],
      report: [parseReport, REPORT_HELP, (a) => reportCmd(a, out)],
      badge: [parseBadge, BADGE_HELP, (a) => badgeCmd(a, out)],
    };
    if (!Object.prototype.hasOwnProperty.call(COMMANDS, cmd)) {
      throw new UsageError(`argument cmd: invalid choice: '${cmd}' (choose from 'page', 'api', 'report', 'badge', 'data')`, USAGE);
    }
    const [parse, help, run] = COMMANDS[cmd];
    const args = parse(argv.slice(at + 1));
    if (args.help) {
      out(help);
      return 0;
    }
    return run(args);
  } catch (e) {
    if (!(e instanceof UsageError) && argv.includes("--json")) {
      out(envelope([{ file: null, verdict: null, error: e.message }]) + "\n");
    }
    if (e instanceof UsageError) {
      const SUBS = { [PAGE_USAGE]: " page", [API_USAGE]: " api", [REPORT_USAGE]: " report", [BADGE_USAGE]: " badge" };
      const sub = SUBS[e.usage] || "";
      err(`${e.usage}\nfalseok${sub}: error: ${e.message}\n`);
      return 2;
    }
    if (e && e.code === "EPIPE") return 0;
    err(`falseok: ${e && e.message ? e.message : e}\n`);
    return 2;
  }
}

if (require.main === module) {
  // The reader went away (`falseok ... | head -1`): stop quietly, as other command-line tools do.
  process.stdout.on("error", (e) => {
    if (e.code === "EPIPE") process.exit(0);
    throw e;
  });
  process.exitCode = main();
}

module.exports = { main, pyJson, pyFloat, pyG };
