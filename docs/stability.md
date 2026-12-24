# What 1.0 promises

From 1.0.0 on, a script written against falseok keeps working through every 1.x release. A test in each language
compares the code with [one list](https://github.com/benchmarked-hq/falseok/blob/main/js/test/fixtures/contract.json)
and fails when something on it changes.

## Will not change in 1.x

- **Verdicts:** `ok`, `challenge`, `captcha`, `rate_limited`, `login_wall`, `consent_wall`, `soft_block`, `soft_404`,
  `empty_shell`, `http_error`, `not_html`, `invalid_payload`, `missing_content`, `wrong_page`, `wrong_rows`,
  `missing_rows`. None is renamed, removed or added.
- **Actions:** `keep`, `render_js`, `retry`, `backoff`, `drop`, `decompress`, `stop`. The same rule.
- **Confidence:** `high`, `medium`, `low`.
- **Result fields** of a page, API or data check, in Python and in JavaScript, with their types. A new field can appear.
- **The JSON of the command line:** `schema_version` 1 with `falseok_version`, `results`, `errors` and `summary`;
  from `falseok run -o` also `run` and, with `--data`, `rows`.
- **Exit codes:** 0 all passed, 1 a check failed, 2 a bad option or input, 3 the run brake tripped. `falseok run` gives
  the exit code of the command it started; when that is 0, 2 or 3 as above.
- **Commands, options, functions and their arguments.** New ones can appear; the ones here keep their meaning.
- **Memory files** (version 1): every 1.x release reads the files of the earlier ones, in both languages.
- **Dataset issue names:** `rows_dropped`, `rows_below_min`, `field_missing`, `field_emptied`, `field_below_min`,
  `field_constant`, `type_changed`, `duplicates`, `block_text`, `rows_not_asked`. A new one can appear.

## Can change in any release

- **The verdict on a given page.** Sites and block pages change, so rules are added and corrected. Every such change is
  in the [changelog](https://github.com/benchmarked-hq/falseok/blob/main/CHANGELOG.md).
- **Which signals fire**, and the wording of `reason`, `detail` and `message`. Decide on `verdict` and `action`, not on
  a sentence. An `ok` can carry a signal (`asked-not-named`, `rows-short`): a hint, not a verdict. An id you pass to
  `disable_ids` stays valid even when its rule is gone.
- **The look of the HTML report and of the badge**, and the text `falseok run` prints: read its `-o` file instead.
- **Which HTTP clients `falseok run` follows**, and how: clients change on the inside.
- **Python and Node versions:** support for one that no longer gets security fixes can end in a minor release.

## Outside the promise

`compare_rendered` (an experiment, see [limits](limits.md)), names that start with `_`, files under `js/lib`, and
the modules `falseok.watch` and `falseok.hooks`.
