"""check_answer: a page can be real and still not be your answer. Three questions, asked after your parser ran:

1. Is it your page? A results page, even an empty one, names what was asked for. A page that does not is
   another page of the site (its start page, a listing for somewhere else): wrong_page. Some empty results pages
   name nothing either: at the address of the search, a page that says it found nothing only gets a note.
2. Are the rows what you asked for? Rows that say where they are, and are elsewhere: wrong_rows.
3. Did you take them all? The page announces 24,750 and the parser took 0: missing_rows.

Every threshold below was set on answers of 25 real sites; docs/answer.md has the figures.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from collections import Counter
from functools import lru_cache
from urllib.parse import quote

from .adapters import json_error
from .page import (_HOME_PATH, _INPUT_NAME, _INPUT_TAG, _INPUT_VALUE, _NO_RESULTS, PageResult, Signal, _addresses, _headers,
                   _names, _Page as _Reader, _parts as _address, _term_kept, check_page, decode_html, unescape)

# MIN_KNOWN: rows whose country can be read before the place is judged by country; more than half must be elsewhere.
MIN_KNOWN = 5
# MIN_ROWS: rows before "none of them names it" means something.
MIN_ROWS = 10
# FAR_IN: a listing that stops this far in may be the site's own limit (many announce more than they serve): a note, not
# a verdict. Fewer rows than this were lost.
FAR_IN = 40

_MARKS = re.compile("[\u0300-\u036f]+")
_NOT_WORD = re.compile(r"[^\w\x00-\x7f]+")  # the ASCII ones: _SPACES
_SPACES = bytes(c if c > 127 or chr(c).isalnum() else 32 for c in range(256))
_LETTERS = {"ß": "ss", "ł": "l", "ø": "o", "đ": "d", "ð": "d", "æ": "ae", "œ": "oe", "ı": "i", "þ": "th"}
# Scripts written without spaces between words, or that glue the article to the word.
_UNSPACED = re.compile("[\u0590-\u06ff\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff]")
_SCRIPTS = re.compile(f"(?<=[a-z0-9])(?={_UNSPACED.pattern})|(?<={_UNSPACED.pattern})(?=[a-z0-9])")
_BEFORE, _AFTER = r"(?<![0-9A-Za-z&#;\\\x80-\U0010ffff])", r"(?![0-9A-Za-z&\\\x80-\U0010ffff])"
_ESCAPED = re.compile(r"\\(?:u([0-9a-fA-F]{4})|[nrt])")
_THINGS = "(?:results?|items?|hits|elements|records|entries|matches|listings|jobs|products)"
# Names of a list's total. A count of reviews, ratings or offers is not here: it often belongs to one row.
_TOTAL = f"total_?{_THINGS}_?(?:counts?)?|total_?counts?|total_?found|total_?number_?of_?{_THINGS}|" \
         f"results?_?count|hits_?count|num_?found|number_?of_?results"
_TOTAL_KEY = re.compile(f"(?:{_TOTAL}|total|found)", re.A | re.I)
# A part of a JSON answer that speaks of the list next to it: "meta", "pageInfo", "search_information"; not "priceSummary".
_ABOUT = re.compile("(?:(?:pages?|paging|pagination|search|query|results?|list|listing|response)_?)*"
                    "(?:meta(?:_?data)?|info(?:rmation)?|summary|stats|page|paging|pagination|pager)", re.I)
# A bare "total" next to one of these is a sum of money; in a part about the list, next to one of the second line, of votes.
_SUMS = frozenset("sub subtotal currency tax taxes vat shipping discount discounts fee fees price prices amount cost deposit".split())
_VOTES = frozenset("average avg rating ratings score stars".split())
_ASIDE = frozenset("related similar recommended recommendations suggested sponsored other also".split())  # not what was asked for
# Lists that are not the rows: what went wrong, how to narrow the search.
_NOT_ROWS = re.compile("errors|warnings|messages|notices|facets?|filters?|aggregations?|sorts?|breadcrumbs?|suggestions?", re.I)
_VALUE = r'\\*"[ \t\r\n]*:[ \t\r\n]*\\*"?([0-9]{1,12})\b(?![.0-9])'
# A later page: page=7, page[number]=7, /page/7, offset=100, cursor=...; not a product (/p/12345), nor a date (from=2026-05-01).
_LATER = re.compile(r"/(?:(?:page|pagina|seite)[/-]0*(?:[2-9]|[1-9][0-9]+)|pg?[/-]0*(?:[2-9]|[1-9][0-9]{1,2}))(?![0-9])|"
                    r"[?&](?:(?![^=&]*(?:size|limit|count|per_?page))(?:[^=&]*(?:page|pagina|seite)[^=&]*|pg?)=0*(?:[2-9]|[1-9][0-9]+)(?![0-9])|"
                    r"[^=&]*(?:offset|skip|start|from)[^=&]*=0*[1-9][0-9]*(?![-/0-9])|"
                    r"[^=&]*(?:cursor|after|page_?token|continuation|scroll_?id)[^=&]*=[^&])", re.I)
_WORDS = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])")
_PLACE_FIELDS = frozenset("location locations city town country region state address place province county ville lieu "
                          "stadt ort locality municipality neighborhood neighbourhood".split())
_REGION_FIELDS = frozenset("country region state province county".split())  # those of them that do not say which town
_NOWHERE = frozenset(("remote", "hybrid", "anywhere", "worldwide", "home office", "homeoffice", "on site", "onsite", "various",
                      "multiple locations", "n a", "none", "null", "unknown", "office", "in office", "in person"))
# Two letters that are more often something else than a place: "not available", the ground floor or the basement of a house,
# the quarter of a city.
_NO_CODES = frozenset("NA EG OG UG DG KG GF LG BG PB RC NW SW".split())
_ECHO_FIELDS = frozenset("search query queries keyword keywords input asked requested source url link term".split())
# Where somebody else is: the company behind a job, the author of a review, the seller of a product.
_OTHERS = frozenset(("company employer seller vendor merchant supplier retailer warehouse distributor shop store "
                     "origin ship ships shipped shipping shipment delivery made manufacturer manufacturing production "
                     "reviewer reviewers review reviews author user member customer client buyer guest traveler "
                     "traveller host agent agency broker recruiter organizer organiser performer artist owner "
                     "publisher developer brand hq headquarters billing email market nationality birth passport ip "
                     "phone").split())
# A page that found nothing. Its own markup says so in English, whatever its language: class="search-no-results", "not-found".
_NONE_CLASS = re.compile("(?:^|[-_])(?:(?:not|no|nothing)[-_]?(?:[a-z]+[-_]?)?found|(?:no|zero|empty)[-_]?(?:search[-_]?)?results?|"
                         "no[-_]?(?:products?|records?|posts?|hits|matches|articles?)|(?:results?|search)[-_]+empty)(?:[-_]|\\Z)")
_CLASSES = re.compile(r"""[ \t\r\n"'](?:class|id)[ \t\r\n]*=[ \t\r\n]*(?:"([^"<>]*)"|'([^'<>]*)')""", re.I)
_LINE = re.compile(">([^<>]{2,160})(?=<)")
# "0 products", in any language; not "1.0 inches" nor "[0] name".
_ZERO = re.compile("(?:^|[ (\t\r\n\u00a0])0[ \u00a0](?:[A-Za-z]|[^\x00-\u00bf]){3}")
# And how people read it, folded: the word "found" of each language, or its usual "no results".
_NONE_SAID = re.compile(" (?:found |nothing match|not match|no match|gefunden|kein[a-z]* (?:ergebnis|treffer|artikel|produkt)|gevonden|trouvee?s? |"
                        "aucun[a-z]* (?:resultat|produit)|encontrad|encontram|encontraro|encontrou|nenhum|ningun|sin result|trobat|trovat|nessun|"
                        "gasit|nici ?un|znalez|brak (?:wynik|produkt)|nalezen|nenalez|nenasl|najden|nenajd|nenaj|(?:zadn|ziadn)[a-z]* (?:vysled|produkt)|"
                        "pronaden|pronasli|nema (?:rezult|proizvod)|rasta |nerasta |nera |atrast|neatr|talalat|loytyn|loytyi|loydet|leitud|"
                        "hittad|ing(?:a|en) (?:traff|treff|result)|funnet|fundet|bulunam|bulunma|tim thay|ditemukan|dijumpai|"
                        "наиден|нашл|знаиден|намерен|открит|няма резулт|нема резулт|пронађен|βρεθηκ)|"
                        "見つかりませ|ありませ|找不到|未找到|没有|沒有|없습니다|یافت|پیدا|נמצא|אין תוצ|العثور")
# A search in quotation marks: No results for "garden". _QUOTED_LINE: a line that is nothing else.
_QUOTE = "[\"'\u201c\u201d\u201e\u2018\u2019\u00ab\u00bb]"
_QUOTED = re.compile(f"(?:^|[ (:\u00a0]){_QUOTE}[^ \"'\u2018-\u201e\u00ab\u00bb][^\"'\u2018-\u201e\u00ab\u00bb]{{1,60}}{_QUOTE}(?:\\Z|[ ).,:!\u00a0])")
_QUOTED_LINE = re.compile(f"^[ \t\r\n]*{_QUOTE}[^ \"'\u2018-\u201e\u00ab\u00bb][^\"'\u2018-\u201e\u00ab\u00bb]{{1,60}}{_QUOTE}[ \t\r\n]*\\Z")
# What a place's own part says that is no place: {"type": "Point"}, a time zone.
_NO_PLACES = frozenset("type id unit status category rating score timezone zone tz description".split())


def fold(text: str) -> str:
    """Lower case, no accents, every run of other characters as one space: "Łódź, PL" -> "lodz pl"; a word next to a
    script without spaces stands alone: "高级Python开发" -> "高级 python 开发"."""
    text = text.lower()
    if not text.isascii():
        text = _MARKS.sub("", unicodedata.normalize("NFKD", text.replace("™", " ")))
        for letter, plain in _LETTERS.items():  # str.translate is 30 times slower on a page
            text = text.replace(letter, plain)
        text = unicodedata.normalize("NFC", text)  # Korean syllables whole again
        if _UNSPACED.search(text):
            text = _SCRIPTS.sub(" ", text)
        text = _NOT_WORD.sub(" ", text)
    # As bytes: one pass in C for the ASCII separators, five times faster than a regex.
    return " ".join(text.encode("utf-8", "surrogatepass").translate(_SPACES).decode("utf-8", "surrogatepass").split())


@lru_cache(maxsize=1)
def _places() -> tuple:
    """(country or state name -> countries, big city -> (country, all its names), two letters -> the countries they can stand
    for: a country, a US state, a region written after a city; country code -> country, big city of the world -> its
    countries, the same with the small towns that have a famous name, the letters of US states and Canadian provinces). A country's overseas part is that country: Martinique is France."""
    with open(os.path.join(os.path.dirname(__file__), "places.json"), encoding="utf-8") as f:
        data = json.load(f)
    codes = {code: data["parts"].get(code, code) for code in data["countries"]}
    names, cities, letters, world = {}, {}, {}, {}
    for code, written in data["countries"].items():
        letters.setdefault(code, set()).add(codes[code])
        for n in written:
            names.setdefault(n, set()).add(codes[code])
    for code, n in data["states"].items():
        letters.setdefault(code, set()).add("US")
        names.setdefault(n, set()).add("US")
    for country, regions in data["regions"].items():
        for code in regions:
            letters.setdefault(code, set()).add(codes[country])
    for code, *written in data["cities"]:
        for n in written:
            cities[n] = (code, written)
    for code, written in data["world"].items():
        for n in written.split("|"):
            world.setdefault(n, set()).add(codes.get(code, code))
    towns = {n: set(c) for n, c in world.items()}
    for code, written in data["towns"].items():
        for n in written.split("|"):
            towns.setdefault(n, set()).add(codes.get(code, code))
    return names, cities, letters, codes, world, towns, {*data["states"], *data["regions"]["CA"]}


def _parts(text: str) -> list:
    """A written place cut into its parts, without house numbers, postal codes (the Dutch "1012 AB" whole), floors and rooms
    ("2. OG", "RM 204")."""
    parts = []
    text = re.sub("(?<![0-9])[0-9]{4} [A-Z]{2}(?![A-Za-z])", " ", text.replace("\u00a0", " "))
    for p in re.split(r"[,()|·•;/\n]| [-–] ", text):
        words = [w for w in p.split(" ") if w]
        rest = " ".join(w for w in words if not re.search("[0-9]", w)).strip()
        room = re.fullmatch("[A-Z]{2}", rest) and any(re.fullmatch("[0-9]{1,3}(?:[.a-z]|st|nd|rd|th)?", w) for w in words)
        parts.append("" if room or rest in _NO_CODES else rest)
    return parts


def _read(part: str) -> set:
    """The countries one part of a place names or can stand for: "Germania" -> {"DE"}, "MI" -> {"US", "IT" ...}."""
    names, _, letters, *_ = _places()
    return names.get(fold(part), set()) | letters.get(part, set())


def _says(text: str) -> tuple:
    """(the countries a written place can be in, sure?), from its last part that says so: "Austin, TX 78701" -> US. Sure: a
    country's own name, or a state or province right at the end. "Salvador, Bahia" and "Berlin, HR" are not sure."""
    _, cities, _, _, _, towns, states = _places()
    parts = [p for p in _parts(text) if p]
    for n, part in enumerate(reversed(parts)):
        found = _read(part)
        if found:
            return found, n == 0 and (part in states or len(part) > 2 and fold(part) not in towns)
    city = cities.get(fold(parts[-1])) if parts else None
    return ({city[0]} if city else set()), False


def _one_place(texts: list, asked: bool = False) -> set:
    """The countries one place can be in. Its country field decides; else what its texts say for sure, with every country
    they name; else all they can mean, with every country that has a city of that name.
    asked: a place somebody asks for is not a small town with a famous name: "Nederland" is not in Texas."""
    names, _, _, codes, world, towns, _ = _places()
    world = world if asked else towns
    fields = [t.strip() for country, t in texts if country]
    stated = set().union(*({codes[t]} if t in codes and t != "NA" else names.get(fold(t), set()) for t in fields))
    if stated:
        return stated
    said = [_says(t) for _, t in texts]
    sure = [c for c, s in said if s]
    found = set().union(*(sure or (c for c, _ in said)))
    if found:
        parts = [fold(p) for _, t in texts for p in _parts(t)]
        found = found.union(*(names.get(p, ()) for p in parts), *(world.get(p, ()) for p in parts if not sure))
    return found


def _country_of(where: list, asked: bool = False):
    """The countries a row can be in, all its places together: a job in Berlin and New York is in both; None when unread.
    Each entry of a list is a place of its own, and so is each side of "Berlin; Paris"."""
    places = {}
    for n, (spot, country, text) in enumerate(where):
        sides = [t for t in re.split(r"[;|/·•\n]", text) if t.strip()]
        for i, side in enumerate(sides):
            places.setdefault((n, i) if len(sides) > 1 else spot, []).append((country, side))
    return set().union(*(_one_place(texts, asked) for texts in places.values())) or None


def _wanted(place: str) -> set:
    """The countries a place that was asked for can be in; a state may follow without a comma: "Austin TX", "Sydney NSW"."""
    found = _country_of([("", False, place)], asked=True)
    state = re.search(" ([A-Z]{2,3})$", place.strip())
    codes = _places()[2].get(state[1], set()) if state and not found else set()
    return found or (codes if codes & {"US", "CA"} or state and len(state[1]) == 3 else set())


def _texts(value, key: str = "", depth: int = 0, spot: str = ""):
    """Every text in a row: the name of the field that holds it, the text, and the list entry it stands in ("" for none)."""
    if isinstance(value, str):
        yield key, value, spot
    elif depth < 4 and isinstance(value, dict):
        for k, v in value.items():
            yield from _texts(v, f"{key}_{k}" if key else str(k), depth + 1, spot)
    elif depth < 4 and isinstance(value, list):
        for i, v in enumerate(value):
            yield from _texts(v, key, depth + 1, f"{spot}/{key}/{i}")


def _field_words(key: str) -> set:
    return {w.lower() for w in _WORDS.findall(key)}


def _place_words(key: str) -> set:
    """The words of a field's name that say it holds the row's own place; none for "companyCity" or "jobState"."""
    words = _field_words(key)
    places = words & _PLACE_FIELDS
    if words & (_ECHO_FIELDS | _OTHERS | _NO_PLACES) or places == {"state"} and words - {"state", "code", "name", "us"}:
        return set()
    return places


def _where(row: dict) -> list:
    """The texts of a row that say where it is, as (list entry, from a country field?, text)."""
    return [(spot, "country" in words, text) for key, text, spot in _texts(row) for words in (_place_words(key),) if words and text.strip()]


def _says_town(row: dict) -> bool:
    """Does the row say more than a country or a region: a town, an address?"""
    for key, text, _ in _texts(row):
        words = _place_words(key)
        if words and not words & _REGION_FIELDS:
            if any(fold(p) and fold(p) not in _NOWHERE and not _read(p) for p in _parts(text)):
                return True
    return False


def _holds(folded: str, name: str) -> bool:
    """Is the folded name in the folded text as whole words (anywhere, for scripts written without spaces)?"""
    return name in folded if _UNSPACED.search(name) else f" {name} " in f" {folded} "


def _patterns(asked: str) -> list:
    """What names a search, folded: the whole text, or the start of any of its words of 4 letters or more ("engineers" is
    named by "Engineering"), or all of its short words. Each pattern is a list of (text, a whole word?) that must all be there."""
    whole = fold(asked)
    words = whole.split()
    if _UNSPACED.search(whole):
        return [[(whole, False)], *([(w, False)] for w in words if len(w) > 1)]
    long = [w[:5] for w in words if len(w) > 3]
    return [[(whole, True)], *([(w, False)] for w in long)] + ([] if long else [[(w, True) for w in words]]) if words else []


def _named(folded: str, asked: str, inside: bool = False) -> bool:
    """Does the folded text name what was asked? True too when there is nothing in it to look for (an emoji).
    inside: a long word counts inside another one too, as "Lehrer" in "Musiklehrer"."""
    patterns = _patterns(asked)
    if _UNSPACED.search(fold(asked)):
        return any(all(w in folded for w, _ in p) for p in patterns)
    folded = f" {folded} "
    return not patterns or any(all((f" {w} " if whole else w if inside and len(w) > 4 else f" {w}") in folded for w, whole in p) for p in patterns)


def _most_said(where: list) -> str:
    """The text of a row's place that tells the most: "Austin, TX" before "United States"."""
    return max((t for _, _, t in where), key=lambda t: (t.count(","), len(t)))


def wrong_rows(rows: list, asked: list, place) -> Signal | None:
    """The signal that says the rows are not what was asked for, or None."""
    if place:
        wanted = _wanted(place)
        read = [(t, _country_of(t)) for t in map(_where, rows) if t]
        known = [(t, c) for t, c in read if c]
        away = [t for t, c in known if not c & wanted]
        if wanted and len(known) >= MIN_KNOWN and 2 * len(away) > len(known):
            common = Counter(map(_most_said, away)).most_common(1)[0][0]
            return Signal("rows-elsewhere", "wrong_rows", f"{len(away)} of {len(known)} rows are in another country than "
                                                          f"\"{place}\", e.g. \"{common[:60]}\"")
        city = _places()[1].get(fold(place.split(",")[0]))
        if city and city[0] in wanted:
            towns = [r for r in rows if _says_town(r)]
            if len(towns) >= MIN_ROWS and not any(_holds(t, n) for r in rows for t in map(fold, _own_texts(r)) for n in city[1]):
                common = Counter(_most_said(_where(r)) for r in towns).most_common(1)[0][0]
                return Signal("rows-elsewhere", "wrong_rows", f"none of {len(towns)} rows is in \"{place}\", e.g. \"{common[:60]}\"")
    if len(rows) >= MIN_ROWS:
        read = _Rows(rows)
        lost = [a for a in asked if not read.names(a)]
        if lost:
            return Signal("rows-unrelated", "wrong_rows", f"none of {len(rows)} rows holds a word of \"{lost[0]}\"")
    return None


def _own_texts(row: dict) -> list:
    """The texts of a row, without the fields that only repeat the input."""
    return [t for k, t, _ in _texts(row) if not _field_words(k) & _ECHO_FIELDS]


class _Rows:
    """The rows folded, each one once and only when needed, however many texts are looked for in them."""

    def __init__(self, rows: list) -> None:
        self.rows, self.folded = rows, []

    def names(self, asked: str) -> bool:
        for n, row in enumerate(self.rows):
            if n == len(self.folded):
                self.folded.append(fold(" ".join(_own_texts(row))))
            if _named(self.folded[n], asked, inside=True):
                return True
        return False


def _count(value):
    value = int(value) if isinstance(value, float) and value.is_integer() else value
    return int(value) if isinstance(value, (int, str)) and re.fullmatch("[0-9]{1,12}", str(value)) else None


def _has(part: dict, words: frozenset) -> bool:
    return any(_field_words(k) & words for k in part)


def _json_total(data, taken: int, key=None):
    """The total a JSON answer gives for its list: read next to the list, above it, or in a part about it (meta,
    pageInfo), never in the rows or beside another list. The list is one as long as what was taken, else any; when several
    could be it, each must have a total, and the smallest counts. A part about the list that holds a list itself may speak
    of that one: only a key the caller named is read there ("metadata": {"reviewsCount": 700, "reviewTags": [...]}). Such a
    key may also stand in a part that holds no rows ("rating"), unless that part is somebody else's ("seller", "related")."""
    lists, apart = [], set()  # (not of records?, the parts that hold it from the outside in, its length)

    def walk(node, above, others=False):
        holds_rows = any(isinstance(v, list) and v and isinstance(v[0], dict) for v in node.values())
        for name, value in node.items():
            if key and name == key and not holds_rows and not others and _count(value) is not None:
                apart.add(_count(value))
            if isinstance(value, dict) and len(above) < 12:
                walk(value, [*above, node], others or bool(_field_words(name) & (_OTHERS | _ASIDE)))
            elif isinstance(value, list) and not _NOT_ROWS.fullmatch(name):
                lists.append((bool(value) and not isinstance(value[0], dict), [*above, node], len(value)))

    def beside(holder):
        """(the smallest total next to a list: in the part that holds it and in the parts there about it, is the key there?)"""
        about = [v for k, v in holder.items() if isinstance(v, dict) and _ABOUT.fullmatch(k) and (key or not any(isinstance(x, list) for x in v.values()))]
        money = _has(holder, _SUMS)
        found = []
        for part, summed in ((holder, money), *((p, money or _has(p, _SUMS | _VOTES)) for p in about)):
            found += [_count(v) for k, v in part.items() if (k == key if key else _TOTAL_KEY.fullmatch(k)) and not (summed and k.lower() == "total")]
        return min((n for n in found if n is not None), default=None), any(key in part for part in (holder, *about))
    if not isinstance(data, dict):
        return None
    walk(data, [])
    best = min((x[0] for x in lists), default=False)
    lists = [x[1:] for x in lists if x[0] == best]
    lists = [x for x in lists if x[1] == taken] or lists
    read, smallest, named = {}, [], False  # each part is read once
    for holders, _ in lists:
        for h in holders:
            if id(h) not in read:
                read[id(h)] = beside(h)
        smallest.append(min((read[id(h)][0] for h in holders if read[id(h)][0] is not None), default=None))
        named = named or any(read[id(h)][1] for h in holders)
    if smallest and None not in smallest:
        return min(smallest)
    return apart.pop() if len(apart) == 1 and not named else None


def _not_json(name: str):
    raise ValueError(f"{name} is not JSON")  # what JavaScript says too


def _total(text: str, taken: int, key=None):
    """How many the answer itself announces: the smallest of its totals, or None when it names none. key: the name that
    holds it, when the caller knows it. In a page, a name that comes with different values is no total."""
    text = text.lstrip("\ufeff")
    if text.lstrip()[:1] in ("{", "["):
        try:
            return _json_total(json.loads(text, parse_constant=_not_json), taken, key)
        except (ValueError, RecursionError):
            return None
    found = {}
    for name, n in re.findall(rf'"({re.escape(key) if key else _TOTAL}){_VALUE}', text, re.A | (0 if key else re.I)):
        found.setdefault(name.lower(), set()).add(int(n))
    single = [n for v in found.values() if len(v) == 1 for n in v]
    return min(single) if single else None


class _Page:
    """Does the page name a folded text? Its own address does not count: a page may repeat it and answer nothing."""

    def __init__(self, text: str, url) -> None:
        self.text, self.folded = _without_address(text, url), None

    def names(self, asked: str) -> bool:
        # As written, most often: faster than folding a page of 2 MB, until it is folded. Only between plain characters: next
        # to an accent, an entity ("&copy;", "caf&eacute;") or an escape ("\\new") the folded page decides.
        for pattern in _patterns(asked) if self.folded is None else ():
            if all(w.isascii() and re.search(_BEFORE + (r"[\x00-/:-@\[-`{-\x7f]+" + _BEFORE).join(w.split()) + (_AFTER if whole else ""),
                                             self.text, re.I) for w, whole in pattern):
                return True
        if self.folded is None:
            self.folded = _page_text(self.text)
        return _named(self.folded, asked)


def _without_address(text: str, url) -> str:
    """The page without copies of the address it was asked at: whole, from the path on, or only its query."""
    if not isinstance(url, str):
        return text
    address = url.partition("#")[0].partition("://")[2]
    path, query = "/" + address.partition("/")[2], address.partition("?")[2]
    for part in (path, query):
        if len(part) > 3:
            for form in dict.fromkeys((part, part.replace("&", "&amp;"), part.replace("/", "\\/"), quote(part, safe=""))):
                text = text.replace(form, " ")
    return text


def _page_text(text: str) -> str:
    """The page folded for the search, HTML entities and JSON escapes read."""
    if "&" in text:
        text = unescape(text)
    if "\\" in text:
        text = _ESCAPED.sub(lambda m: chr(int(m[1], 16)) if m[1] else " ", text)
        text = text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")  # two halves are one character
    return fold(text)


def _lines(shown: str) -> list:
    return [unescape(n) for n in _LINE.findall(shown)]


def _found_none(shown: str, title: str) -> bool:
    """Does the page say that it found nothing (in its markup, with a count of 0, or in words), and not for another search?"""
    lines = _lines(shown)
    said = [n for n in lines if _ZERO.search(n) or _NO_RESULTS.search(n) or not re.search("[1-9]", n) and _NONE_SAID.search(f" {fold(n)} ")]
    if any(map(_QUOTED.search, (title, *said))) or any(map(_QUOTED_LINE.search, lines)):
        return False
    return bool(said) or any(_NONE_CLASS.search(w) for a, b in _CLASSES.findall(shown) for w in (a or b).lower().split())


def _at_the_search(result: PageResult, text: str, asked: list, url, final_url) -> bool:
    """Was the search in the address, and does nothing show that another page came: the start page, a redirect that lost
    the search, a page that gives another address as its own, a search box that holds another search?"""
    try:
        was, at, _ = _addresses(url, final_url)
    except ValueError:
        return False
    at = at or was
    if not was or _HOME_PATH.match(was[1]) or not all(_term_kept(a, p) for a in asked for p in (was, at)):
        return False
    own = _address(result.canonical_url) if result.canonical_url else None
    if own and own[1].rstrip("/") not in (was[1].rstrip("/"), at[1].rstrip("/")):
        return False
    words = {" ".join(a.lower().split()) for a in asked}
    keys = {k for k, v in was[2] if " ".join(v.lower().split()) in words}
    for tag in _INPUT_TAG.finditer(text):
        name, value = _INPUT_NAME.search(tag[0]), _INPUT_VALUE.search(tag[0])
        if name and value and name[1] in keys and value[2].strip():  # one that held this search would name it
            return False
    return True


def _strings(value, what: str) -> list:
    value = [value] if isinstance(value, str) else list(value or ())
    if not all(isinstance(v, str) and v.strip() for v in value):
        raise ValueError(f"{what} must be a text or a list of texts, none empty")
    return value


def _check_place(place) -> None:
    if place is not None and not (isinstance(place, str) and place.strip()):
        raise ValueError(f"place must be one text, not empty, got {place!r}")


def check_answer(body, *, rows=None, asked=None, place=None, limit=None, total=None, **options) -> PageResult:
    """check_page, then: is this the answer to what you asked?

    rows: what your parser took, before your own filters: the list of rows, or only how many.
    asked: what you asked for, as a text or a list (a search, an id, a name): a real page names every one, or its rows do.
    place: where the rows must be, in any language ("Deutschland", "Berlin, Germany", "Austin, TX"); needs the rows.
    limit: how many rows you wanted; needed to tell a short list. total: how many there are, or the name of the JSON key
    that says it on the page ("reviewCount"), when it is not one of the usual names. options: those of check_page.
    Ask it of a whole list, or of its first page: the empty page after the last one is no fault, and is not judged when
    url says it is a later page.
    Verdicts besides check_page's: wrong_page, wrong_rows, missing_rows."""
    asked = _strings(asked, "asked")
    _check_place(place)
    for name, n in (("limit", limit), *(() if isinstance(total, str) and total else (("total", total),)), *((("rows", rows),) if not isinstance(rows, (list, tuple)) else ())):
        if n is not None and (isinstance(n, bool) or not isinstance(n, int) or n < 0):
            raise ValueError(f"{name} must be a whole number of 0 or more, got {n!r}")
    taken = len(rows) if isinstance(rows, (list, tuple)) else rows
    if taken:  # an app page its parser could read is not an empty one
        options["allow_categories"] = _names(options.get("allow_categories") or (), "allow_categories") | {"empty_shell"}
    result = json_error(check_page(body, **options), body, options)
    if not result.ok:
        return result
    text = body if isinstance(body, str) else decode_html(body, _headers(options.get("headers")).get("content-type"))
    shown = lru_cache(maxsize=1)(lambda: _Reader(text).shown)  # read once, and only when needed

    def verdict(signal: Signal, confidence: str, action: str) -> PageResult:
        result.signals.append(signal)
        result.verdict, result.reason, result.confidence, result.action = signal.category, signal.detail, confidence, action
        return result

    rows = [r for r in rows if isinstance(r, dict)] if isinstance(rows, (list, tuple)) else []
    if asked and (len(rows) >= MIN_ROWS or not rows and result.content_kind == "html"):  # an empty JSON answer names nothing
        page = _Page(text, options.get("url"))
        read = _Rows(rows)
        lost = [a for a in asked if not page.names(a) and not read.names(a)]
        if lost:
            what = " or ".join(f'"{w[:60]}"' for w in lost[:3])
            if rows:
                return verdict(Signal("rows-unrelated", "wrong_rows", f"neither the page nor its {len(rows)} rows name {what}"),
                               "medium", "drop")
            signal = Signal("asked-not-named", "wrong_page", f"the page never names {what}")
            if taken or not _at_the_search(result, text, lost, options.get("url"), options.get("final_url")) or not _found_none(shown(), result.title):
                return verdict(signal, "medium" if taken else "high", "retry")
            result.signals.append(signal)  # an empty results page that does not repeat the search
    signal = wrong_rows(rows, [], place)
    if signal:
        return verdict(signal, "high" if "country" in signal.detail else "medium", "drop")
    if taken is not None and (total is None or isinstance(total, str)):
        later = _LATER.search(options.get("url") or "") if isinstance(options.get("url"), str) else None
        read = None if later else _total(text, taken, total)
        if read and not taken and total is None and result.content_kind == "html" and any(map(_NO_RESULTS.search, _lines(shown()))):
            read = None  # "No results": the number is of something else, a setting of the search box
        total = read
    if total and taken is not None and taken < min(total, limit if limit is not None else 1):
        signal = Signal("rows-short", "missing_rows", f"the page announces {total:,}, {taken:,} taken"
                                                      + (f" of the {limit:,} wanted" if limit is not None else ""))
        if taken < FAR_IN:
            return verdict(signal, "medium" if taken else "high", "drop")
        result.signals.append(signal)  # a site may stop its own list here
    return result
