# Generates js/lib/tables.json from the Python standard library (entities, charrefs, codecs).
import json, html, html.entities, encodings, encodings.aliases, codecs, pkgutil
out = {"html5": html.entities.html5,
       "invalid_charrefs": {str(k): v for k, v in html._invalid_charrefs.items()},
       "invalid_codepoints": sorted(html._invalid_codepoints)}
single, multi = {}, {}
mods = [m.name for m in pkgutil.iter_modules(encodings.__path__)]
WH = {"gbk": "gbk", "gb2312": "gbk", "gb18030": "gb18030", "cp932": "shift_jis", "shift_jis": "shift_jis",
      "shift_jis_2004": "shift_jis", "shift_jisx0213": "shift_jis", "euc_jp": "euc-jp", "euc_jis_2004": "euc-jp",
      "euc_jisx0213": "euc-jp", "cp949": "euc-kr", "euc_kr": "euc-kr", "big5": "big5", "big5hkscs": "big5",
      "cp950": "big5", "iso2022_jp": "iso-2022-jp", "utf_16": "utf-16", "utf_16_le": "utf-16le", "utf_16_be": "utf-16be",
      "utf_8": "utf-8", "utf_8_sig": "utf-8"}
for m in mods:
    try:
        ci = codecs.lookup(m)
    except LookupError:
        continue
    if not getattr(ci, "_is_text_encoding", True):
        continue
    if m in WH:
        multi[m] = WH[m]
        continue
    try:
        t = bytes(range(256)).decode(m, "replace")
        if len(t) == 256 and all(bytes([b]).decode(m, "replace") == t[b] for b in range(256)):
            single[m] = t
            continue
    except Exception:
        pass
out["single"] = single
out["multi"] = multi
out["aliases"] = {k: v for k, v in encodings.aliases.aliases.items()}
out["modules"] = mods
json.dump(out, open(__import__("os").path.join(__import__("os").path.dirname(__file__), "tables.json"), "w"), ensure_ascii=True, separators=(",", ":"))
print(len(single), len(multi), sorted(set(mods) - set(single) - set(multi))[:60])

# Double-byte codecs, from Python's own decoders: per codec, single bytes (U+FFFF = not valid alone) and, per lead
# byte, the 256 pairs (U+FFFF = not a valid pair); euc_jp's 3-byte 0x8F sequences as a second-level table.
CJK = ("gbk", "gb2312", "cp932", "shift_jis", "euc_jp", "cp949", "euc_kr", "big5", "cp950", "johab")
NONE = "￿"


def one(codec, b):
    """The text of bytes b under codec when they decode strictly to exactly one character, else NONE."""
    try:
        t = b.decode(codec)
    except UnicodeDecodeError:
        return NONE
    return t if len(t) == 1 else NONE


cjk = {}
for codec in CJK:
    single = "".join(one(codec, bytes([b])) for b in range(256))
    pairs = {}
    for lead in range(256):
        row = "".join(one(codec, bytes([lead, t])) for t in range(256))
        if row != NONE * 256:
            pairs[str(lead)] = row
    triples = {}
    if codec == "euc_jp":
        for second in range(256):
            row = "".join(one(codec, bytes([0x8F, second, t])) for t in range(256))
            if row != NONE * 256:
                triples[str(second)] = row
    cjk[codec] = {"single": single, "pairs": pairs, "triples": triples}
json.dump(cjk, open(__import__("os").path.join(__import__("os").path.dirname(__file__), "cjk.json"), "w"),
          ensure_ascii=False, separators=(",", ":"))

# Python's own \w, \d and [^\W\d_] as explicit ranges (its Unicode version, not the JS engine's), for pyre.js.
import re as _re


def ranges(rx):
    """A JS character class body (\\u{...} escapes) for every code point the Python pattern matches."""
    pat, out, start, prev = _re.compile(rx), [], None, None
    for cp in range(0x110000):
        if 0xD800 <= cp <= 0xDFFF or not pat.match(chr(cp)):
            continue
        if prev is not None and cp == prev + 1:
            prev = cp
            continue
        if start is not None:
            out.append((start, prev))
        start = prev = cp
    out.append((start, prev))
    return "".join(f"\\u{{{a:x}}}" if a == b else f"\\u{{{a:x}}}-\\u{{{b:x}}}" for a, b in out)


# lower(): every code point Python's str.lower() changes (JS toLowerCase may know newer letters).
classes = {"word": ranges(r"\w"), "digit": ranges(r"\d"), "letter": ranges(r"[^\W\d_]"),
           "unicode": __import__("unicodedata").unidata_version,
           "lower": {chr(c): chr(c).lower() for c in range(0x110000) if not 0xD800 <= c <= 0xDFFF and chr(c).lower() != chr(c)}}
# fold: the characters Python's re.I treats as one letter (simple lower() plus its extra cases), per character with a
# partner; pyre.js writes them out so no JS case-insensitive flag (and its newer Unicode) is needed.
import _sre
from re import _casefix
_up = {}
for _c in range(0x110000):
    if 0xD800 <= _c <= 0xDFFF:
        continue
    _l = _sre.unicode_tolower(_c)
    if _l != _c:
        _up.setdefault(_l, {_l}).add(_c)
for _l, _o in _casefix._EXTRA_CASES.items():
    _g = _up.setdefault(_l, {_l})
    _g.update(_o)
    for _x in _o:
        _g.update(_up.pop(_x, ()))
classes["fold"] = {chr(c): "".join(map(chr, sorted(g))) for g in _up.values() if len(g) > 1 for c in g}
# str.isdigit() and int()/float(): every digit with its decimal value, or -1 when int() refuses it (superscripts...).
classes["digits"] = {chr(c): (int(chr(c)) if chr(c).isdecimal() else -1) for c in range(0x110000)
                     if not 0xD800 <= c <= 0xDFFF and chr(c).isdigit()}
json.dump(classes, open(__import__("os").path.join(__import__("os").path.dirname(__file__), "classes.json"), "w"),
          ensure_ascii=False, separators=(",", ":"))
