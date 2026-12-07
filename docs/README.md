# falseok documentation

- [How it works](how-it-works.md): the steps a page and a dataset go through, and why the rules look the way they do.
- [Verdicts](verdicts.md): what each page verdict means, with real examples.
- [Data checks](data-checks.md): every dataset issue, its threshold, how to tune it.
- [Expected content](expect.md): say what a good page must contain (a price, a JSON key); a page without it is `missing_content`.
- [Response objects](adapters.md): pass your HTTP client's response, and the status, headers and redirects are read for you.
- [Site memory](memory.md): catching a dead address that answers with the home page, on sites falseok has seen.
- [The probe](probe.md): learn a site's own "not found" page from an address that cannot exist (you do the request).
- [Run brake](run-brake.md): count ok / not-ok pages per site and stop a run that has gone bad (exit code 3).
- [API responses](api.md): the check for JSON answers that say `200 OK` and carry an error.
- [Report and badge](sharing.md): an offline HTML report of your results, and a README badge.
- [Benchmark](benchmark.md): every table, the method, and the misses.
- [Signatures](signatures.md): every rule, generated from `signatures.json`.
- [Testing](testing.md): how falseok was tested, what broke, and the numbers.
- [Known limits](limits.md): where it is wrong, and why.
- [Contributing](contributing.md): add a block page falseok missed.
