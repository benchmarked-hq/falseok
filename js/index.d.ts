// Types for falseok: is this "200 OK" page real content, or a block page in disguise?

/** Why a page is not usable, in priority order (the first one found wins). */
export type Category =
  | "challenge" | "captcha" | "rate_limited" | "login_wall" | "consent_wall" | "soft_block" | "soft_404" | "empty_shell";

/** Every verdict checkPage can return (the values of VERDICTS). */
export type Verdict = "ok" | "not_html" | "invalid_payload" | Category | "http_error" | "missing_content"
  | "wrong_page" | "wrong_rows" | "missing_rows";

/** What to do with the page. */
export type Action = "keep" | "render_js" | "backoff" | "retry" | "stop" | "drop" | "decompress";

export type Confidence = "high" | "medium" | "low";

/** What the response held. */
export type ContentKind = "html" | "empty" | "data" | "document" | "binary" | "compressed";

/** One piece of evidence behind a verdict. */
export interface Signal {
  id: string;
  /** "missing_content" only for the signal expect-missing (the `expect` option). */
  category: Verdict;
  /** Where it matched and what, e.g. `title: "Just a moment..."`. */
  detail: string;
  /** The anti-bot vendor this signal belongs to, when known. */
  vendor: string | null;
}

/** The verdict on one page; the same keys and values as the Python package's PageResult.to_dict(). */
export interface PageResult {
  readonly ok: boolean;
  verdict: Verdict;
  reason: string;
  vendor: string | null;
  title: string;
  text_length: number;
  signals: Signal[];
  action: Action;
  confidence: Confidence;
  /** Seconds to wait, from the Retry-After response header; null when absent or unreadable. */
  retry_after: number | null;
  content_kind: ContentKind;
  canonical_url: string | null;
  meta_refresh: string | null;
  script_count: number;
  /** Present only when the `expect` option was given: whether the page holds what the caller said it must. */
  expected?: boolean;
}

/**
 * What a good page must contain (docs/expect.md): a text, any of several texts, a pattern that must match, or an
 * object whose given parts must all hold. Texts are searched case-insensitively in the page source, a run of
 * whitespace counting as one space. A string `pattern` is read as a Python regular expression.
 */
export type Expect =
  | string
  | readonly string[]
  | ReadonlySet<string>
  | RegExp
  | {
    /** Every one of these texts. */
    all?: string | readonly string[] | ReadonlySet<string>;
    /** At least one of these texts. */
    any?: string | readonly string[] | ReadonlySet<string>;
    pattern?: RegExp | string;
    /** Dotted paths ("data.items", "items.0.id") that must exist and not be null in a JSON body. */
    keys?: string | readonly string[];
  };

/** One rule of signatures.json. */
export interface SignatureRule {
  id?: string;
  category: Category;
  pattern: string;
  regex?: boolean;
  in?: "title" | "text" | "html" | "header" | "heading";
  /** The header name, for rules with `in: "header"`. */
  header?: string;
  vendor?: string;
  max_text?: number;
  [key: string]: unknown;
}

/** A rule list as loadSignatures returns it (compiled; pass it back as `signatures`). */
export type Signatures = readonly SignatureRule[];

export type HeaderValue = string | Uint8Array;

/** Response headers: raw "Name: value" lines (what `curl -D` saves), an object, a Map or name/value pairs.
 * For a fetch Headers, pass Object.fromEntries(headers). */
export type HeadersInput =
  | string
  | Uint8Array
  | Record<string, HeaderValue>
  | Map<string | Uint8Array, HeaderValue>
  | ReadonlyArray<readonly [string | Uint8Array, HeaderValue]>;

export interface CheckOptions {
  /** The HTTP status you got (100-599; anything else is ignored). */
  status?: number | string | null;
  headers?: HeadersInput | null;
  /** The address you asked for. */
  url?: string | null;
  /** The address you ended up at after redirects; may be relative to `url`. */
  finalUrl?: string | null;
  /** Below this many characters of visible text a page is an empty shell (default 150). A number; other values are coerced as before (numeric strings, null), and TypeError only for what cannot be compared with a number (a Symbol). */
  minText?: number | string | null;
  /** Your own rules instead of the bundled ones. An array (or any iterable of compiled rules); TypeError if it is not iterable. */
  signatures?: Signatures | null;
  /** Ignore these signal ids: one id as a string, or any iterable of ids: array, Set, Map keys, generator (TypeError if not iterable). */
  disableIds?: string | Iterable<string> | null;
  /** Accept these categories, e.g. "login_wall" when you scrape behind a login: one name, or any iterable of names (TypeError if not iterable). Throws on an unknown name. */
  allowCategories?: Category | Iterable<Category> | null;
  /** The current time in epoch milliseconds, for Retry-After dates (default Date.now()). */
  now?: number;
  /** What a good page must contain; an "ok" page without it becomes missing_content. Throws on a value that cannot be one. */
  expect?: Expect | null;
}

export type PageInput = string | Uint8Array;

/** The verdict on one page: a string, or the raw bytes (the charset is read from the headers and the page). */
export function checkPage(html: PageInput, options?: CheckOptions): PageResult;

/** A response object from fetch, undici.request, axios or got (read by duck typing, no client is loaded). */
export type HttpResponseLike = object;

/** A body checkResponse accepts besides a page: an ArrayBuffer or typed array (bytes) or, as axios gives it, parsed JSON. */
export type ResponseBody = PageInput | ArrayBuffer | ArrayBufferView;

/** checkPage for an HTTP client's response: body, status, headers, url (first asked for) and finalUrl (after
 * redirects) are read from it. Options given here win; undefined or null means "read it". A fetch Response or an
 * undici result needs the body passed (or use checkFetch). TypeError when no body can be found. */
export function checkResponse(res: HttpResponseLike, body?: ResponseBody | null, options?: CheckOptions): PageResult;

/** checkResponse for a fetch Response: reads a clone, so the body can still be read afterwards. */
export function checkFetch(res: { clone(): { arrayBuffer(): Promise<ArrayBuffer> } }, options?: CheckOptions): Promise<PageResult>;

/** checkPage over a list; an item is the page itself or `{ html, ...options }` overriding the shared options. */
export function checkPages(
  pages: Iterable<PageInput | ({ html: PageInput } & CheckOptions)>,
  options?: CheckOptions,
): PageResult[];

/** The bundled rules, or your own, with extra rules added (same id replaces) and ids left out. */
export function loadSignatures(options?: {
  signatures?: readonly SignatureRule[] | { signatures: readonly SignatureRule[] } | null;
  extraSignatures?: readonly SignatureRule[] | { signatures: readonly SignatureRule[] } | null;
  disableIds?: string | Iterable<string> | null;
}): Signatures;

export interface CheckApiOptions {
  /** The HTTP status you got; an error status is read together with the body's own words. */
  status?: number | string | null;
  headers?: HeadersInput | null;
  url?: string | null;
  finalUrl?: string | null;
  /** An empty answer ([], {}, {"data": []} ...) becomes empty_shell (action "retry") instead of a low-confidence "ok". */
  emptyIsError?: boolean;
  /** The current time in epoch milliseconds, for Retry-After dates (default Date.now()). */
  now?: number;
  /** What a good page must contain; an "ok" page without it becomes missing_content. Throws on a value that cannot be one. */
  expect?: Expect | null;
  /** The previous page said there was more: an "ok" answer with no items becomes empty_shell (low confidence, action
   * "retry", signal api-empty-after-more). */
  expectMore?: boolean;
}

export interface CheckAnswerOptions extends CheckOptions {
  /** What your parser took, before your own filters: the list of rows, or only how many. */
  rows?: object[] | number | null;
  /** What you asked for (a search, an id, a name): a real page names every one, or its rows do. */
  asked?: string | Iterable<string> | null;
  /** Where the rows must be, in any language: "Deutschland", "Berlin, Germany", "Austin, TX". Needs the rows. */
  place?: string | null;
  /** How many rows you wanted; needed to tell a short list. */
  limit?: number | null;
  /** How many rows there are, when you know; or the name of the JSON key that says it: "reviewCount". */
  total?: number | string | null;
}
/** checkPage, then: is this the answer to what you asked? Adds the verdicts wrong_page, wrong_rows and missing_rows. */
export function checkAnswer(body: PageInput, options?: CheckAnswerOptions): PageResult;

/** The verdict on one answer from a JSON endpoint: the body as text or bytes, or JSON you already parsed. */
export function checkApi(body: PageInput | object | unknown[] | null, options?: CheckApiOptions): PageResult;

export function checkApiResponse(res: HttpResponseLike, body?: ResponseBody | object | null, options?: CheckApiOptions): PageResult;
export function checkFetchApi(res: { clone(): { arrayBuffer(): Promise<ArrayBuffer> } }, options?: CheckApiOptions): Promise<PageResult>;

/** One remembered page: path key, home page or not, text length, 64-bit simhash, title hash. */
export interface MemoryRecord {
  k: string;
  r: boolean;
  n: number;
  h: bigint;
  t: number;
}

/** The memory as plain data (Python's to_dict()); `h` is a BigInt. */
export interface MemoryData {
  version: number;
  per_host: number;
  hosts: Record<string, MemoryRecord[]>;
  /** Only when a probe was registered. */
  probes?: Record<string, { honest: boolean; p: string[]; f: MemoryRecord[]; to: [string, string][] }>;
}

/** What registerProbe learned: "honest" (404/410), "soft" (a 2xx "not found" page), "redirect" or "unknown". */
export interface ProbeSummary {
  host: string;
  kind: "honest" | "soft" | "redirect" | "same-as-page" | "unknown";
}

/** Pages already judged "ok", per site: a deep address that shows the site's home page, or a page already seen at
 * two other paths, becomes "soft_404". The saved file is the same as the Python package's. */
export class SiteMemory {
  /** perHost: how many page records to keep for each site, the oldest dropped first (default 200). */
  constructor(perHost?: number);
  readonly perHost: number;
  /** How many records are kept, all sites together. */
  readonly size: number;
  /** checkPage with the site's memory; `learn: false` checks without remembering. */
  checkPage(html: PageInput, options?: CheckOptions & { learn?: boolean }): PageResult;
  /** checkResponse with the site's memory; `learn: false` checks without remembering. */
  checkResponse(res: HttpResponseLike, body?: ResponseBody | null, options?: CheckOptions & { learn?: boolean }): PageResult;
  /** checkApi with the endpoint's memory (url needed): after the endpoint answered with items, 4 different requests in
   * a row answered with no items make each further empty answer empty_shell (low confidence, signal api-empty-run).
   * request: what tells requests at the same address apart (a POST or GraphQL body); default the url's path and query. */
  checkApi(body: PageInput | object | unknown[] | null, options?: CheckApiOptions & { request?: string | object | null }): PageResult;
  /** A made-up sibling of url (same scheme, host and directory) that cannot exist; `seed` makes it repeatable. */
  probeUrl(url: string, options?: { seed?: number | string | null }): string;
  /** Remember the site's answer to a probeUrl address (the caller fetched it); later pages that are the same
   * "not found" page become soft_404 (signal probe-not-found, high confidence). */
  registerProbe(url: string, options?: { status?: number | null; body?: PageInput | null;
    headers?: CheckOptions["headers"]; finalUrl?: string | null; anchor?: string | null }): ProbeSummary;
  toDict(): MemoryData;
  /** The JSON text the Python package's save() writes. */
  dumps(): string;
  save(path: string): void;
  static fromDict(data: MemoryData | Map<string, unknown>): SiteMemory;
  static loads(text: string): SiteMemory;
  static load(path: string): SiteMemory;
}

/** Check many pages so their order does not matter: every "ok" page is remembered first, then each deep page is
 * judged against all the others. */
export function checkPagesWithMemory(
  items: Iterable<PageInput | ({ html: PageInput } & CheckOptions)>,
  options?: CheckOptions & { memory?: SiteMemory },
): PageResult[];

export type RunResult = PageResult | { verdict?: string; ok?: boolean; url?: string; finalUrl?: string; kind?: string };
/** Run brake: ok / not-ok counts per site over the last `window` pages, plus totals. Detection only. */
export class RunStats {
  constructor(window?: number, minPages?: number);
  readonly window: number;
  readonly minPages: number;
  readonly pages: number;
  readonly notOk: number;
  readonly recovered: number;
  readonly verdicts: Map<string, number>;
  readonly kinds: Map<string, number>;
  summary(): ReturnType<RunStats["toDict"]> & { recovered: number; pending: number;
    verdicts: Record<string, number>; kinds: Record<string, number> };
  eligible(): boolean;
  finalize(requestId: string | number, result?: RunResult): RunResult;
  /** Count one result; the site comes from url, or from the result's url / finalUrl. */
  add(result: RunResult, url?: string | null, options?: {kind?: string; requestId?: string | number}): void;
  /** Share of not-ok pages: the whole run, or one site's recent window. */
  rate(host?: string | null): number;
  hosts(): string[];
  /** [host, rate, pages] for sites with at least minPages recent pages over the limit, worst first. */
  tripped(maxFailRate: number): [string, number, number][];
  toDict(): { window: number; min_pages: number; pages: number; not_ok: number;
    hosts: Record<string, { pages: number; not_ok: number }> };
}

/** One row of the report's not-usable table. */
export interface ReportRow {
  name: string;
  verdict: string;
  confidence: string;
  reason: string;
  signals: string[];
  action: string;
}

/** The numbers behind the report (the Python package's summary()). */
export interface ReportSummary {
  falseok_version: string;
  checked: number;
  usable: number;
  not_usable: number;
  usable_percent: number;
  high_confidence: number;
  high_confidence_percent: number;
  verdicts: Record<string, number>;
  kinds: Record<string, number>;
  recovered: number;
  not_ok: ReportRow[];
}

/** A result to report on: a checkPage result, its saved `falseok page --json` entry, or a Map of the same keys. */
export type ReportInput = PageResult | Record<string, unknown> | Map<string, unknown>;

/** The numbers behind the report: pages checked, usable, high confidence, verdict counts, the not-usable rows. */
export function summary(results: Iterable<ReportInput> | RunStats): ReportSummary;
/** One self-contained HTML page for these results that loads nothing; the same bytes as the Python package. */
export function buildReport(results: Iterable<ReportInput> | RunStats, options?: { title?: string | null; generated?: string | null; showQuery?: boolean }): string;
/** Write buildReport() to path and return the summary without the row list. */
export function writeReport(
  results: Iterable<ReportInput> | RunStats,
  path: string,
  options?: { title?: string | null; generated?: string | null; showQuery?: boolean },
): Omit<ReportSummary, "not_ok">;
/** The README badge as one SVG that loads nothing: "falseok | checked" or "falseok | 1,240 pages · 97% usable". */
export function badgeSvg(checked?: number | null, usable?: number | null): string;
/** The README line for a saved badge file: the image, linked to the repository (or a report). */
export function badgeMarkdown(checked?: number | null, usable?: number | null, options?: { image?: string; link?: string }): string;

/** One finding of the dataset check. */
export interface DataIssue {
  kind: "rows_dropped" | "rows_below_min" | "field_missing" | "field_emptied" | "field_below_min" | "field_constant"
    | "type_changed" | "duplicates" | "block_text" | "rows_not_asked";
  field: string | null;
  message: string;
}

/** The same keys and values as the Python package's DataReport.to_dict(). */
export interface DataReport {
  ok: boolean;
  rows: number;
  rows_before: number | null;
  issues: DataIssue[];
  /** Worth a look, not a break: never part of ok. */
  notes: DataIssue[];
}

export interface CompareOptions {
  /** Allowed row loss, 0 to 1 (default 0.2). */
  maxDrop?: number;
  /** Allowed growth of a field's empty share, 0 to 1 (default 0.15). */
  maxEmptyJump?: number;
  /** Allowed share of rows that repeat exactly, 0 to 1 (default 0.05). */
  maxDuplicates?: number;
  /** The field that says which input a row came from (hotel, search). */
  group?: string | null;
  /** Fewer rows than this is an issue (rows_below_min). */
  minRows?: number | null;
  /** Fields that must be filled: names (in every row), or { price: 0.9 } (in at least 90% of rows). */
  require?: string | Iterable<string> | Record<string, number> | null;
  /** The search these rows answer: not one of them holding a word of it is an issue (rows_not_asked). */
  asked?: string | Iterable<string> | null;
  /** Where the rows must be, in any language: rows from elsewhere are an issue (rows_not_asked). */
  place?: string | null;
}

/** Did this dataset silently break? On its own, or against the last good run. Throws on a threshold outside 0 to 1. */
export function compare(rows: Iterable<object>, before?: Iterable<object> | null, options?: CompareOptions): DataReport;
/** compare() with no earlier run. */
export function checkRows(rows: Iterable<object>, options?: CompareOptions): DataReport;
/** The rows of a JSON, JSON Lines, CSV or TSV file (gzip too), guessed from the content. Throws when it holds none. */
export function loadRows(path: string): Record<string, unknown>[];

export const VERDICTS: readonly Verdict[];
export const version: string;
// No `export default` here: the package is CommonJS, so `import falseok from "falseok"` already gives this module.
