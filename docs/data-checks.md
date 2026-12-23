# Data checks

`falseok data today.json --vs yesterday.json` (or `falseok.compare(rows_today, rows_yesterday)`) reports these
issues. Without `--vs` only the checks marked "alone" run.

| issue | alone | what it means | threshold |
|---|---|---|---|
| `rows_dropped` | yes (empty file) | fewer rows than last time | more than `max_drop` lost (default 0.2 = 20%); an empty dataset always |
| `rows_below_min` | yes | fewer rows than you said a run must bring | `min_rows` / `--min-rows N`; off by default |
| `rows_not_asked` | yes | the rows are not what the search asked for: elsewhere, or about something else | `asked` / `--asked TEXT`, `place` / `--place PLACE`, for a file that answers one search: [how](answer.md); off by default |
| `field_missing` | | a field that was filled last time is gone from every row | the field was at least 5% filled before |
| `field_emptied` | yes (100% empty) | a field went from filled to mostly empty | the empty share grew by more than `max_empty_jump` (default 0.15 = 15 points) |
| `field_below_min` | yes | a field you require is not filled often enough | `require` / `--require FIELD[:SHARE]`: every row, or at least that share; off by default |
| `field_constant` | | a field that varied now has the same value in every row | at least 5 rows today, more than 1 distinct value before; with `--group <field>` (or an input field such as `search`, `query`, `startUrl` found by itself) a value that is the same inside one input is not flagged |
| `type_changed` | | the main kind of value changed (number to text, list to object...) | majority kind differs; booleans and numbers count as the same column |
| `duplicates` | yes | whole rows that repeat exactly | more than `max_duplicates` (default 0.05 = 5%) of rows |
| `block_text` | yes | a value contains a block page's wording, e.g. a title "Robot Check" | any row; only the rules marked "in data" in [signatures](signatures.md) |

## Examples

A job board scrape that lost a third of its rows, half its salaries, and saved a challenge page as a row:

```
PROBLEM: 131 rows (before: 200)
  - duplicates: 10 of 131 rows are exact repeats (8%)
  - block_text: 1 row contains block-page text, e.g. title = "Just a moment..."
  - rows_dropped: 131 rows, was 200 (-34%)
  - field_emptied: salary: 0% empty before, 62% now
```

A healthy day, read from CSV and compared to yesterday's JSON (text `"True"` against real booleans, numbers as
strings against numbers):

```
ok: 195 rows (before: 200)
```

A field that is empty in every row, with no `--vs` run to compare, is reported as a note (`notes` in the JSON, `note:` in the text): it does not change `ok` or the exit code.

## Say what a good run holds

The comparison with yesterday is blind when yesterday was already broken, and a run that found three rows out of three
hundred passes when there is nothing to compare to. State the minimum instead:

```bash
falseok data today.json --min-rows 100 --require title --require price:0.9
```

```
PROBLEM: 3 rows
  - rows_below_min: 3 rows, at least 100 required
  - field_below_min: price: filled in 1 of 3 rows, at least 90% required
```

`--require` repeats and takes comma lists. In code: `compare(rows, min_rows=100, require={"title": 1, "price": 0.9})`,
or plain names for "in every row". A required field that is empty everywhere is a problem, not a note.

## In JavaScript

`npx falseok data` takes the same options and prints the same output. In code, options are camelCase and numbers are
those of `JSON.parse`:

```js
const { compare, checkRows, loadRows } = require("falseok");
const report = compare(rowsToday, rowsYesterday, { maxDrop: 0.05, minRows: 100, require: { price: 0.9 } });
if (!report.ok) console.log(report.issues);   // [{ kind, field, message }]
```

## Tuning

```bash
falseok data today.jsonl --vs last_good.jsonl --max-drop 0.05   # alert from 5% lost rows
```

```python
falseok.compare(today, yesterday, max_drop=0.05, max_empty_jump=0.10, max_duplicates=0.01)
```

Every threshold is a share between 0 and 1. Anything else (negative, above 1, NaN) is refused with a clear error
(exit code 2), because a wrong threshold silently turns a check off.

## What counts as empty

`None`, NaN, an empty or whitespace-only string, the words `null`, `none`, `n/a`, `na`, `nan`, `undefined`, `-`
(any case), an empty list, object, tuple or set, and a key that is missing from the row.

## Odd rows

Rows straight from Python can hold anything. `compare()` accepts keys that are numbers, `None` or tuples, values that
are tuples or custom objects, very deep nesting (stopped at 40 levels) and very long strings. Items that are not
dicts are ignored.

## Speed

Measured on the test machine (Intel i7-10700, Python 3.12): `compare()` of 1,000,000 rows x 10 fields against itself
takes about 37 seconds and peaks at about 1.3 GB of memory. For bigger files, compare a sample.

The CLI also accepts `--max-empty-jump` and `--max-duplicates`. Equality with the limit passes.
An empty collection such as `{"items":[]}` counts as zero rows. An object whose list has another name and is empty
(`{"hotels": [], "count": 0}`), or one that holds only `errors`, is refused with exit code 2: it holds no rows, and falseok will not guess. When several collections exist, the largest
list of objects still wins. Use a top-level row array to avoid ambiguity.
