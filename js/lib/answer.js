"use strict";
// checkAnswer: a page can be real and still not be your answer. Three questions, asked after your parser ran:
// 1. Is it your page? A results page, even an empty one, names what was asked for; one that does not is another page
//    of the site: wrong_page. Some empty results pages name nothing either: at the address of the search, a page
//    that says it found nothing only gets a note.
// 2. Are the rows what you asked for? Rows that say where they are, and are elsewhere: wrong_rows.
// 3. Did you take them all? The page announces 24,750 and the parser took 0: missing_rows.
// The Python package's answer.py: same thresholds, same words.
const { checkPage, headersOf, Page, addresses, parts, termKept, HOME_PATH, INPUT_NAME, INPUT_TAG, INPUT_VALUE, NO_RESULTS } = require("./page");
const { jsonError } = require("./adapters");
const { decode } = require("./decode");
const { cpLen, cpSlice, rstripChars, split, strip, unescape } = require("./text");
const { escape, rx } = require("./pyre");

const MIN_KNOWN = 5; // rows whose country can be read before the place is judged by country
const MIN_ROWS = 10; // rows before "none of them names it" means something
const FAR_IN = 40; // a list that stops this far in may be the site's own limit: a note, not a verdict

// A page that found nothing. Its own markup says so in English, whatever its language: class="search-no-results", "not-found".
const NONE_CLASS = rx("(?:^|[-_])(?:(?:not|no|nothing)[-_]?(?:[a-z]+[-_]?)?found|(?:no|zero|empty)[-_]?(?:search[-_]?)?results?|"
  + "no[-_]?(?:products?|records?|posts?|hits|matches|articles?)|(?:results?|search)[-_]+empty)(?:[-_]|\\Z)", "", "");
const CLASSES = rx("[ \\t\\r\\n\"'](?:class|id)[ \\t\\r\\n]*=[ \\t\\r\\n]*(?:\"([^\"<>]*)\"|'([^'<>]*)')", "i");
const LINE = rx(">([^<>]{2,160})(?=<)");
// "0 products", in any language; not "1.0 inches" nor "[0] name".
const ZERO = rx("(?:^|[ (\t\r\n\u00a0])0[ \u00a0](?:[A-Za-z]|[^\u0000-\u00bf]){3}", "", "");
// And how people read it, folded: the word "found" of each language, or its usual "no results".
const NONE_SAID = rx(" (?:found |nothing match|not match|no match|gefunden|kein[a-z]* (?:ergebnis|treffer|artikel|produkt)|gevonden|"
  + "trouvee?s? |aucun[a-z]* (?:resultat|produit)|encontrad|encontram|encontraro|encontrou|nenhum|ningun|sin result|trobat|"
  + "trovat|nessun|gasit|nici ?un|znalez|brak (?:wynik|produkt)|nalezen|nenalez|nenasl|najden|nenajd|nenaj|(?:zadn|"
  + "ziadn)[a-z]* (?:vysled|produkt)|pronaden|pronasli|nema (?:rezult|proizvod)|rasta |nerasta |nera |atrast|neatr|talalat|"
  + "loytyn|loytyi|loydet|leitud|hittad|ing(?:a|en) (?:traff|treff|result)|funnet|fundet|bulunam|bulunma|tim thay|"
  + "ditemukan|dijumpai|наиден|нашл|знаиден|намерен|открит|няма резулт|нема резулт|пронађен|βρεθηκ)|見つかりませ|ありませ|找不到|未找到|没有|"
  + "沒有|없습니다|یافت|پیدا|נמצא|אין תוצ|العثور", "", "");
// A search in quotation marks: No results for "garden". QUOTED_LINE: a line that is nothing else.
const QUOTED = rx("(?:^|"
  + "[ (:\u00a0])[\"'\u201c\u201d\u201e\u2018\u2019\u00ab\u00bb][^ \"'\u2018-\u201e\u00ab\u00bb][^\"'\u2018-\u201e\u00ab\u00bb]{1,60}[\"'\u201c\u201d\u201e\u2018\u2019\u00ab\u00bb](?:\\Z|[ ).,:!\u00a0])", "", "");
const QUOTED_LINE = rx("^[ \t\r\n]*[\"'\u201c\u201d\u201e\u2018\u2019\u00ab\u00bb][^ \"'\u2018-\u201e\u00ab\u00bb][^\"'\u2018-\u201e\u00ab\u00bb]{1,60}[\"'\u201c\u201d\u201e\u2018\u2019\u00ab\u00bb][ \t\r\n]*\\Z", "", "");

const LETTERS = { ß: "ss", ł: "l", ø: "o", đ: "d", ð: "d", æ: "ae", œ: "oe", ı: "i", þ: "th" };
// Scripts written without spaces between words, or that glue the article to the word.
const UNSPACED = /[\u0590-\u06ff\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff]/;
const SCRIPTS = new RegExp(`(?<=[a-z0-9])(?=${UNSPACED.source})|(?<=${UNSPACED.source})(?=[a-z0-9])`, "g");
const THINGS = "(?:results?|items?|hits|elements|records|entries|matches|listings|jobs|products)";
// Names of a list's total. A count of reviews, ratings or offers is not here: it often belongs to one row.
const TOTAL = `total_?${THINGS}_?(?:counts?)?|total_?counts?|total_?found|total_?number_?of_?${THINGS}|results?_?count|hits_?count|num_?found|number_?of_?results`;
const TOTAL_KEY = new RegExp(`^(?:${TOTAL}|total|found)$`, "i");
// A part of a JSON answer that speaks of the list next to it: "meta", "pageInfo", "search_information"; not "priceSummary".
const ABOUT = new RegExp("^(?:(?:pages?|paging|pagination|search|query|results?|list|listing|response)_?)*"
  + "(?:meta(?:_?data)?|info(?:rmation)?|summary|stats|page|paging|pagination|pager)$", "i");
// A bare "total" next to one of these is a sum of money; in a part about the list, next to one of the second line, of votes.
const SUMS = new Set("sub subtotal currency tax taxes vat shipping discount discounts fee fees price prices amount cost deposit".split(" "));
const VOTES = new Set("average avg rating ratings score stars".split(" "));
const ASIDE = new Set("related similar recommended recommendations suggested sponsored other also".split(" ")); // not what was asked for
// Lists that are not the rows: what went wrong, how to narrow the search.
const NOT_ROWS = /^(?:errors|warnings|messages|notices|facets?|filters?|aggregations?|sorts?|breadcrumbs?|suggestions?)$/i;
const VALUE = '\\\\*"[ \\t\\r\\n]*:[ \\t\\r\\n]*\\\\*"?([0-9]{1,12})\\b(?![.0-9])';
// A later page: page=7, page[number]=7, /page/7, offset=100, cursor=...; not a product (/p/12345), nor a date (from=2026-05-01).
const LATER = new RegExp("/(?:(?:page|pagina|seite)[/-]0*(?:[2-9]|[1-9][0-9]+)|pg?[/-]0*(?:[2-9]|[1-9][0-9]{1,2}))(?![0-9])|"
  + "[?&](?:(?![^=&]*(?:size|limit|count|per_?page))(?:[^=&]*(?:page|pagina|seite)[^=&]*|pg?)=0*(?:[2-9]|[1-9][0-9]+)(?![0-9])|"
  + "[^=&]*(?:offset|skip|start|from)[^=&]*=0*[1-9][0-9]*(?![-/0-9])|"
  + "[^=&]*(?:cursor|after|page_?token|continuation|scroll_?id)[^=&]*=[^&])", "i");
const WORDS = /[A-Z]?[a-z]+|[A-Z]+(?![a-z])/g;
const PLACE_FIELDS = new Set(("location locations city town country region state address place province county ville lieu "
  + "stadt ort locality municipality neighborhood neighbourhood").split(" "));
const REGION_FIELDS = new Set(["country", "region", "state", "province", "county"]); // those of them that do not say which town
const NOWHERE = new Set(["remote", "hybrid", "anywhere", "worldwide", "home office", "homeoffice", "on site", "onsite", "various",
  "multiple locations", "n a", "none", "null", "unknown", "office", "in office", "in person"]);
// Two letters that are more often something else than a place: "not available", the ground floor or the basement of a house,
// the quarter of a city.
const NO_CODES = new Set("NA EG OG UG DG KG GF LG BG PB RC NW SW".split(" "));
const ECHO_FIELDS = new Set("search query queries keyword keywords input asked requested source url link term".split(" "));
// Where somebody else is: the company behind a job, the author of a review, the seller of a product.
const OTHERS = new Set(("company employer seller vendor merchant supplier retailer warehouse distributor shop store origin ship ships "
  + "shipped shipping shipment delivery made manufacturer manufacturing production reviewer reviewers review "
  + "reviews author user member customer client buyer guest traveler traveller host agent agency broker recruiter "
  + "organizer organiser performer artist owner publisher developer brand hq headquarters billing email market "
  + "nationality birth passport ip phone").split(" "));
// What a place's own part says that is no place: {"type": "Point"}, a time zone.
const NO_PLACES = new Set("type id unit status category rating score timezone zone tz description".split(" "));

/** Lower case, no accents, every run of other characters as one space: "Łódź, PL" -> "lodz pl"; a word next to a script
 *  without spaces stands alone: "高级Python开发" -> "高级 python 开发". */
function fold(text) {
  text = text.toLowerCase().replaceAll("™", " ").normalize("NFKD").replace(/[\u0300-\u036f]+/g, "").replace(/[ßłøđðæœıþ]/g, (c) => LETTERS[c]).normalize("NFC"); // Korean syllables whole again
  if (UNSPACED.test(text)) text = text.replace(SCRIPTS, " ");
  return spaced(text);
}

const UTF16 = new TextDecoder("utf-16le");
const KINDS = new Uint8Array(0x110000); // of each character met so far: 1 a letter or a digit, 2 anything else
/** The letters and digits, with every run of other characters as one space: one pass, six times faster on a page than a regex. */
function spaced(text) {
  const out = new Uint16Array(text.length);
  let n = 0;
  let gap = false;
  for (let i = 0; i < text.length; i++) {
    const c = text.codePointAt(i);
    const kind = KINDS[c] || (KINDS[c] = /[\p{L}\p{N}]/u.test(String.fromCodePoint(c)) ? 1 : 2);
    if (kind === 1) {
      if (gap && n) out[n++] = 32;
      out[n++] = text.charCodeAt(i);
      if (c > 0xffff) out[n++] = text.charCodeAt(i + 1);
    }
    gap = kind === 2;
    if (c > 0xffff) i++;
  }
  return UTF16.decode(out.subarray(0, n));
}

let PLACES = null;
/** Country or state name -> countries, big city -> [country, all its names], two letters -> the countries they can stand
 *  for: a country, a US state, a region written after a city; country code -> country, big city of the world -> its
 *  countries, the same with the small towns that have a famous name, the letters of US states and Canadian provinces. A country's overseas part is that country: Martinique is France. */
function places() {
  if (PLACES) return PLACES;
  const data = require("./places.json");
  const [names, cities, letters, codes, world] = [new Map(), new Map(), new Map(), new Map(), new Map()];
  const put = (map, n, code) => map.set(n, (map.get(n) || new Set()).add(code));
  for (const code of Object.keys(data.countries)) codes.set(code, data.parts[code] || code);
  for (const [code, written] of Object.entries(data.countries)) {
    put(letters, code, codes.get(code));
    for (const n of written) put(names, n, codes.get(code));
  }
  for (const [code, n] of Object.entries(data.states)) {
    put(letters, code, "US");
    put(names, n, "US");
  }
  for (const [country, regions] of Object.entries(data.regions)) for (const code of regions) put(letters, code, codes.get(country));
  for (const [code, ...written] of data.cities) for (const n of written) cities.set(n, [code, written]);
  for (const [code, written] of Object.entries(data.world)) for (const n of written.split("|")) put(world, n, codes.get(code) || code);
  const towns = new Map([...world].map(([n, c]) => [n, new Set(c)]));
  for (const [code, written] of Object.entries(data.towns)) for (const n of written.split("|")) put(towns, n, codes.get(code) || code);
  PLACES = { names, cities, letters, codes, world, towns, states: new Set([...Object.keys(data.states), ...data.regions.CA]) };
  return PLACES;
}

/** A written place cut into its parts, without house numbers, postal codes (the Dutch "1012 AB" whole), floors and rooms
 *  ("2. OG", "RM 204"). */
const partsOf = (text) => text.replaceAll("\u00a0", " ").replace(/(?<![0-9])[0-9]{4} [A-Z]{2}(?![A-Za-z])/g, " ").split(/[,()|·•;/\n]| [-–] /).map((p) => {
  const words = p.split(" ").filter(Boolean);
  const rest = words.filter((w) => !/[0-9]/.test(w)).join(" ").trim();
  const room = /^[A-Z]{2}$/.test(rest) && words.some((w) => /^[0-9]{1,3}(?:[.a-z]|st|nd|rd|th)?$/.test(w));
  return room || NO_CODES.has(rest) ? "" : rest;
});

/** The countries one part of a place names or can stand for: "Germania" -> DE, "MI" -> US, IT ... */
const read = (part) => new Set([...(places().names.get(fold(part)) || []), ...(places().letters.get(part) || [])]);

/** [the countries a written place can be in, sure?], from its last part that says so: "Austin, TX 78701" -> US. Sure: a
 *  country's own name, or a state or province right at the end. "Salvador, Bahia" and "Berlin, HR" are not sure. */
function says(text) {
  const { cities, towns, states } = places();
  const parts = partsOf(text).filter(Boolean).reverse();
  for (let n = 0; n < parts.length; n++) {
    const found = read(parts[n]);
    if (found.size) return [[...found], n === 0 && (states.has(parts[n]) || (cpLen(parts[n]) > 2 && !towns.has(fold(parts[n]))))];
  }
  const city = parts.length ? cities.get(fold(parts[0])) : null;
  return [city ? [city[0]] : [], false];
}

/** The countries one place can be in. Its country field decides; else what its texts say for sure, with every country they
 *  name; else all they can mean, with every country that has a city of that name. asked: a place somebody asks for is not a small town
 *  with a famous name: "Nederland" is not in Texas. */
function onePlace(written, asked) {
  const { names, codes, world, towns } = places();
  const list = asked ? world : towns;
  const stated = written.filter(([country]) => country).map(([, t]) => t.trim())
    .flatMap((t) => (codes.has(t) && t !== "NA" ? [codes.get(t)] : [...(names.get(fold(t)) || [])]));
  if (stated.length) return stated;
  const said = written.map(([, t]) => says(t));
  const sure = said.filter(([, s]) => s);
  const found = (sure.length ? sure : said).flatMap(([c]) => c);
  if (!found.length) return found;
  const parts = written.flatMap(([, t]) => partsOf(t)).map(fold);
  return [...found, ...parts.flatMap((p) => [...(names.get(p) || []), ...((!sure.length && list.get(p)) || [])])];
}

/** The countries a row can be in, all its places together: a job in Berlin and New York is in both; null when unread.
 *  Each entry of a list is a place of its own, and so is each side of "Berlin; Paris". */
function countryOf(list, asked = false) {
  const spots = new Map();
  list.forEach(([spot, country, text], n) => {
    const sides = text.split(/[;|/·•\n]/).filter((t) => t.trim());
    sides.forEach((side, i) => {
      const at = sides.length > 1 ? `${n} ${i}` : spot;
      spots.set(at, [...(spots.get(at) || []), [country, side]]);
    });
  });
  const found = new Set([...spots.values()].flatMap((written) => onePlace(written, asked)));
  return found.size ? found : null;
}

/** The countries a place that was asked for can be in; a state may follow without a comma: "Austin TX", "Sydney NSW". */
function wantedIn(place) {
  const found = countryOf([["", false, place]], true);
  if (found) return found;
  const state = / ([A-Z]{2,3})$/.exec(place.trim());
  const codes = (state && places().letters.get(state[1])) || new Set();
  return codes.has("US") || codes.has("CA") || (state && state[1].length === 3) ? codes : new Set();
}

/** Every text in a row: the name of the field that holds it, the text, and the list entry it stands in ("" for none). */
function* texts(value, key = "", depth = 0, spot = "") {
  if (typeof value === "string") yield [key, value, spot];
  else if (depth < 4 && Array.isArray(value)) for (let i = 0; i < value.length; i++) yield* texts(value[i], key, depth + 1, `${spot}/${key}/${i}`);
  else if (depth < 4 && value !== null && typeof value === "object") {
    for (const [k, v] of value instanceof Map ? value : Object.entries(value)) yield* texts(v, key ? `${key}_${k}` : String(k), depth + 1, spot);
  }
}

const fieldWords = (key) => (key.match(WORDS) || []).map((w) => w.toLowerCase());
const echo = (key) => fieldWords(key).some((w) => ECHO_FIELDS.has(w));

/** The words of a field's name that say it holds the row's own place; none for "companyCity" or "jobState". */
function placeWords(key) {
  const words = fieldWords(key);
  const found = words.filter((w) => PLACE_FIELDS.has(w));
  if (words.some((w) => ECHO_FIELDS.has(w) || OTHERS.has(w) || NO_PLACES.has(w))) return [];
  if (found.every((w) => w === "state") && words.some((w) => !["state", "code", "name", "us"].includes(w))) return [];
  return found;
}

/** The texts of a row that say where it is, as [list entry, from a country field?, text]. */
function where(row) {
  const found = [];
  for (const [key, text, spot] of texts(row)) {
    const words = placeWords(key);
    if (words.length && text.trim()) found.push([spot, words.includes("country"), text]);
  }
  return found;
}

/** Does the row say more than a country or a region: a town, an address? */
function saysTown(row) {
  for (const [key, text] of texts(row)) {
    const words = placeWords(key);
    if (words.length && !words.some((w) => REGION_FIELDS.has(w))
      && partsOf(text).some((p) => fold(p) && !NOWHERE.has(fold(p)) && !read(p).size)) return true;
  }
  return false;
}

/** Is the folded name in the folded text as whole words (anywhere, for scripts written without spaces)? */
const holds = (folded, name) => (UNSPACED.test(name) ? folded.includes(name) : ` ${folded} `.includes(` ${name} `));

/** What names a search, folded: the whole text, or the start of any of its words of 4 letters or more ("engineers" is
 *  named by "Engineering"), or all of its short words. Each pattern is a list of [text, a whole word?], all needed. */
function patternsOf(asked) {
  const whole = fold(asked);
  const words = whole.split(" ").filter(Boolean);
  if (UNSPACED.test(whole)) return [[[whole, false]], ...words.filter((w) => cpLen(w) > 1).map((w) => [[w, false]])];
  if (!words.length) return [];
  const long = words.filter((w) => cpLen(w) > 3).map((w) => [[cpSlice(w, 5), false]]);
  return [[[whole, true]], ...long, ...(long.length ? [] : [words.map((w) => [w, true])])];
}

/** Does the folded text name what was asked? True too when there is nothing in it to look for (an emoji).
 *  inside: a long word counts inside another one too, as "Lehrer" in "Musiklehrer". */
function named(folded, asked, inside = false) {
  const patterns = patternsOf(asked);
  if (UNSPACED.test(fold(asked))) return patterns.some((p) => p.every(([w]) => folded.includes(w)));
  folded = ` ${folded} `;
  return !patterns.length || patterns.some((p) => p.every(([w, whole]) => folded.includes(whole ? ` ${w} ` : inside && cpLen(w) > 4 ? w : ` ${w}`)));
}

/** The texts of a row, without the fields that only repeat the input. */
const ownTexts = (row) => [...texts(row)].filter(([k]) => !echo(k)).map(([, t]) => t);
/** Do the rows name a text? Each row is folded once and only when needed, however many texts are looked for. */
function rowsNamer(rows) {
  const folded = [];
  return (asked) => rows.some((r, n) => named(folded[n] ??= fold(ownTexts(r).join(" ")), asked, true));
}

/** The text of each row's place that tells the most ("Austin, TX" before "United States"), the one seen most often. */
function common(list) {
  const commas = (t) => t.split(",").length;
  const seen = new Map();
  for (const where of list) {
    const most = where.map(([, , t]) => t).reduce((a, b) => (commas(b) - commas(a) || cpLen(b) - cpLen(a)) > 0 ? b : a);
    seen.set(most, (seen.get(most) || 0) + 1);
  }
  let best = null;
  for (const [text, n] of seen) if (best === null || n > seen.get(best)) best = text;
  return cpSlice(best, 60);
}

/** The signal that says the rows are not what was asked for, or null. */
function wrongRows(rows, asked, place) {
  const signal = (id, detail) => ({ id, category: "wrong_rows", detail, vendor: null });
  if (place) {
    const wanted = wantedIn(place);
    const known = rows.map(where).filter((t) => t.length).map((t) => [t, countryOf(t)]).filter(([, c]) => c);
    const away = known.filter(([, c]) => ![...c].some((x) => wanted.has(x))).map(([t]) => t);
    if (wanted.size && known.length >= MIN_KNOWN && 2 * away.length > known.length) {
      return signal("rows-elsewhere", `${away.length} of ${known.length} rows are in another country than "${place}", e.g. "${common(away)}"`);
    }
    const city = places().cities.get(fold(place.split(",")[0]));
    if (city && wanted.has(city[0])) {
      const towns = rows.filter(saysTown);
      if (towns.length >= MIN_ROWS && !rows.some((r) => ownTexts(r).map(fold).some((t) => city[1].some((n) => holds(t, n))))) {
        return signal("rows-elsewhere", `none of ${towns.length} rows is in "${place}", e.g. "${common(towns.map(where))}"`);
      }
    }
  }
  if (rows.length >= MIN_ROWS) {
    const rowsName = rowsNamer(rows);
    const lost = asked.find((a) => !rowsName(a));
    if (lost !== undefined) return signal("rows-unrelated", `none of ${rows.length} rows holds a word of "${lost}"`);
  }
  return null;
}

const countOf = (v) => (/^(number|string)$/.test(typeof v) && /^[0-9]{1,12}$/.test(String(v)) ? Number(v) : null);

/** The total a JSON answer gives for its list: read next to the list, above it, or in a part about it (meta, pageInfo),
 *  never in the rows or beside another list. The list is one as long as what was taken, else any; when several could be
 *  it, each must have a total, and the smallest counts. A part about the list that holds a list itself may speak of that
 *  one: only a key the caller named is read there ("metadata": {"reviewsCount": 700, "reviewTags": [...]}). Such a key may
 *  also stand in a part that holds no rows ("rating"), unless that part is somebody else's ("seller", "related"). */
function jsonTotal(data, taken, key) {
  if (Array.isArray(data)) return null;
  let lists = []; // [not of records?, the parts that hold it from the outside in, its length]
  const apart = new Set();
  const isDict = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
  const walk = (node, above, others = false) => {
    const holdsRows = Object.values(node).some((v) => Array.isArray(v) && isDict(v[0]));
    for (const [name, value] of Object.entries(node)) {
      if (key && name === key && !holdsRows && !others && countOf(value) !== null) apart.add(countOf(value));
      if (isDict(value) && above.length < 12) walk(value, [...above, node], others || fieldWords(name).some((w) => OTHERS.has(w) || ASIDE.has(w)));
      else if (Array.isArray(value) && !NOT_ROWS.test(name)) lists.push([value.length > 0 && !isDict(value[0]), [...above, node], value.length]);
    }
  };
  const has = (part, ...sets) => Object.keys(part).some((k) => fieldWords(k).some((w) => sets.some((s) => s.has(w))));
  const least = (list) => list.reduce((a, b) => (b !== null && (a === null || b < a) ? b : a), null);
  /** [the smallest total next to a list: in the part that holds it and in the parts there about it, is the key there?] */
  const beside = (holder) => {
    const about = Object.entries(holder).filter(([k, v]) => isDict(v) && ABOUT.test(k) && (key || !Object.values(v).some(Array.isArray))).map(([, v]) => v);
    const money = has(holder, SUMS);
    const found = [[holder, money], ...about.map((p) => [p, money || has(p, SUMS, VOTES)])].flatMap(([part, summed]) => Object.entries(part)
      .filter(([k]) => (key ? k === key : TOTAL_KEY.test(k)) && !(summed && k.toLowerCase() === "total")).map(([, v]) => countOf(v)));
    return [least(found), Boolean(key) && [holder, ...about].some((part) => Object.hasOwn(part, key))];
  };
  walk(data, []);
  if (lists.some(([scalars]) => !scalars)) lists = lists.filter(([scalars]) => !scalars);
  const same = lists.filter(([, , n]) => n === taken);
  if (same.length) lists = same;
  const seen = new Map(); // each part is read once
  const smallest = [];
  let named = false;
  for (const [, holders] of lists) {
    for (const h of holders) if (!seen.has(h)) seen.set(h, beside(h));
    smallest.push(least(holders.map((h) => seen.get(h)[0])));
    named = named || holders.some((h) => seen.get(h)[1]);
  }
  if (smallest.length && !smallest.includes(null)) return least(smallest);
  return apart.size === 1 && !named ? [...apart][0] : null;
}

/** How many the answer itself announces: the smallest of its totals, or null when it names none. key: the name that
 *  holds it, when the caller knows it. In a page, a name that comes with different values is no total. */
function announced(text, taken, key) {
  text = text.replace(/^\ufeff+/, "");
  if (/^\s*[{[]/.test(text)) {
    try {
      return jsonTotal(JSON.parse(text), taken, key);
    } catch {
      return null;
    }
  }
  const found = new Map();
  for (const [, name, n] of text.matchAll(new RegExp(`"(${key ? escape(key) : TOTAL})${VALUE}`, key ? "g" : "gi"))) {
    found.set(name.toLowerCase(), (found.get(name.toLowerCase()) || new Set()).add(Number(n)));
  }
  const single = [...found.values()].filter((v) => v.size === 1).flatMap((v) => [...v]);
  return single.length ? Math.min(...single) : null;
}

/** The page without copies of the address it was asked at: whole, from the path on, or only its query. */
function withoutAddress(text, url) {
  if (typeof url !== "string") return text;
  const address = url.split("#")[0].split("://").slice(1).join("://");
  const path = `/${address.split("/").slice(1).join("/")}`;
  const query = address.split("?").slice(1).join("?");
  for (const part of [path, query]) {
    if (cpLen(part) <= 3) continue;
    for (const form of new Set([part, part.replaceAll("&", "&amp;"), part.replaceAll("/", "\\/"), quote(part)])) text = text.replaceAll(form, " ");
  }
  return text;
}

/** The page folded for the search, without its own address, HTML entities and JSON escapes read. */
function pageText(text, url) {
  text = withoutAddress(text, url);
  if (text.includes("&")) text = unescape(text);
  if (text.includes("\\")) text = text.replace(/\\(?:u([0-9a-fA-F]{4})|[nrt])/g, (_, h) => (h ? String.fromCharCode(parseInt(h, 16)) : " "));
  return fold(text);
}

const linesOf = (shown) => [...shown.matchAll(LINE)].map((m) => unescape(m[1]));

/** Does the page say that it found nothing (in its markup, with a count of 0, or in words), and not for another search? */
function foundNone(shown, title) {
  const lines = linesOf(shown);
  const said = lines.filter((n) => ZERO.test(n) || NO_RESULTS.test(n) || (!/[1-9]/.test(n) && NONE_SAID.test(` ${fold(n)} `)));
  if ([title, ...said].some((n) => QUOTED.test(n)) || lines.some((n) => QUOTED_LINE.test(n))) return false;
  return said.length > 0 || [...shown.matchAll(CLASSES)].some((m) => split((m[1] || m[2] || "").toLowerCase()).some((w) => NONE_CLASS.test(w)));
}

/** Was the search in the address, and does nothing show that another page came: the start page, a redirect that lost the
 * search, a page that gives another address as its own, a search box that holds another search? */
function atTheSearch(result, text, asked, url, finalUrl) {
  const [was, final] = addresses(url, finalUrl);
  const at = final || was;
  if (!was || HOME_PATH.test(was[1]) || !asked.every((a) => termKept(a, was) && termKept(a, at))) return false;
  const bare = (p) => rstripChars(p[1], "/");
  const own = result.canonical_url ? parts(result.canonical_url) : null;
  if (own && ![bare(was), bare(at)].includes(bare(own))) return false;
  const plain = (s) => split(s.toLowerCase()).join(" ");
  const words = new Set(asked.map(plain));
  const keys = new Set(was[2].filter(([, v]) => words.has(plain(v))).map(([k]) => k));
  for (const [tag] of text.matchAll(INPUT_TAG)) {
    const name = INPUT_NAME.exec(tag);
    const value = INPUT_VALUE.exec(tag);
    if (name && value && keys.has(name[1]) && strip(value[2])) return false; // one that held this search would name it
  }
  return true;
}

/** Python's quote(text, safe=""). */
const quote = (text) => encodeURIComponent(text.toWellFormed ? text.toWellFormed() : text).replace(/[!'()*]/g, (c) => `%${c.charCodeAt(0).toString(16).toUpperCase()}`);

function strings(value, what) {
  const list = typeof value === "string" ? [value] : [...(value || [])];
  if (!list.every((v) => typeof v === "string" && v.trim())) throw new Error(`${what} must be a text or a list of texts, none empty`);
  return list;
}

function checkPlace(place) {
  if (place !== null && !(typeof place === "string" && place.trim())) throw new Error(`place must be one text, not empty, got ${JSON.stringify(place)}`);
}

const thousands = (n) => n.toLocaleString("en-US");

/** checkPage, then: is this the answer to what you asked? See index.d.ts for the options. */
function checkAnswer(body, options = {}) {
  const { rows = null, place = null, limit = null, total: given = null, asked: want, ...own } = options || {};
  const asked = strings(want, "asked");
  checkPlace(place);
  const listed = Array.isArray(rows);
  for (const [name, n] of [["limit", limit], ...(typeof given === "string" && given ? [] : [["total", given]]), ...(listed ? [] : [["rows", rows]])]) {
    if (n !== null && !(Number.isInteger(n) && n >= 0)) throw new Error(`${name} must be a whole number of 0 or more, got ${n}`);
  }
  const taken = listed ? rows.length : rows;
  if (taken) { // an app page its parser could read is not an empty one
    const more = own.allowCategories;
    own.allowCategories = new Set([...(typeof more === "string" ? [more] : more || []), "empty_shell"]);
  }
  const result = jsonError(checkPage(body, own), body, own);
  if (result.verdict !== "ok") return result;
  const text = typeof body === "string" ? body : decode(body, headersOf(own.headers).get("content-type"));
  let read = null;
  const shown = () => (read ??= new Page(text).shown); // read once, and only when needed

  const verdict = (id, category, detail, confidence, action) => {
    result.signals.push({ id, category, detail, vendor: null });
    return Object.assign(result, { verdict: category, reason: detail, confidence, action });
  };
  const list = listed ? rows.filter((r) => r !== null && typeof r === "object" && !Array.isArray(r)) : [];
  if (asked.length && (list.length >= MIN_ROWS || (!list.length && result.content_kind === "html"))) { // an empty JSON answer names nothing
    const page = pageText(text, own.url);
    const rowsName = rowsNamer(list);
    const lost = asked.filter((a) => !named(page, a) && !rowsName(a));
    if (lost.length) {
      const what = lost.slice(0, 3).map((w) => `"${cpSlice(w, 60)}"`).join(" or ");
      if (list.length) return verdict("rows-unrelated", "wrong_rows", `neither the page nor its ${list.length} rows name ${what}`, "medium", "drop");
      const detail = `the page never names ${what}`;
      if (taken || !atTheSearch(result, text, lost, own.url, own.finalUrl) || !foundNone(shown(), result.title)) {
        return verdict("asked-not-named", "wrong_page", detail, taken ? "medium" : "high", "retry");
      }
      result.signals.push({ id: "asked-not-named", category: "wrong_page", detail, vendor: null }); // an empty results page that does not repeat the search
    }
  }
  const off = wrongRows(list, [], place);
  if (off) return verdict(off.id, off.category, off.detail, off.detail.includes("country") ? "high" : "medium", "drop");
  let total = given;
  if (taken !== null && (given === null || typeof given === "string")) {
    total = typeof own.url === "string" && LATER.test(own.url) ? null : announced(text, taken, given);
    if (total && !taken && given === null && result.content_kind === "html" && linesOf(shown()).some((n) => NO_RESULTS.test(n))) {
      total = null; // "No results": the number is of something else, a setting of the search box
    }
  }
  if (total && taken !== null && taken < Math.min(total, limit === null ? 1 : limit)) {
    const detail = `the page announces ${thousands(total)}, ${thousands(taken)} taken${limit === null ? "" : ` of the ${thousands(limit)} wanted`}`;
    if (taken < FAR_IN) return verdict("rows-short", "missing_rows", detail, taken ? "medium" : "high", "drop");
    result.signals.push({ id: "rows-short", category: "missing_rows", detail, vendor: null }); // a site may stop its own list here
  }
  return result;
}

module.exports = { checkAnswer, wrongRows, strings, checkPlace, fold };
