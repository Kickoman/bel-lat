# Belarusian spelling in bel-lat

## Engine and data

The wheel contains the rule-based core of [Pravapis 0.1.0](https://github.com/sewstie/pravapis/tree/3a45284bda9d60da8ba2e7a34f23e8b5daeb8ed6) and a subset of data version 1.3.0. The optional extra installs its runtime dependencies. No downloads or external conversion services are used at runtime. The model, corpus, command line, upstream web services and transliteration schemes are excluded.

The [refresh script](../tools/vendor_pravapis.py) adapts imports and rule references to the private package, fixes the data location, removes the upstream transliteration and model loaders and avoids repeated whole-text copies and searches for capital У/Ў. The [adapter](../src/bel_lat/orthography.py) caches separate converters for the two dictionary settings. It uses standard rules with aggressive mode disabled. The optional dictionary covers lexical substitutions and a separate table for grammatical case. It does not disable general spelling rules for capitalised words.

The adapter treats HTTP(S), FTP and www links, email addresses, inline and fenced backtick code and invisible joiners as boundaries. Plain segments are normalised to NFC. Word replacements are returned in output order. This is a plain-text converter. It does not parse a complete Markdown or HTML document.

## Corrections

Add a reviewed pair to [corrections.tsv](../src/bel_lat/corrections.tsv) using two lowercase columns separated by one tab, official first. Use one unambiguous word form per row. The local lookup protects words already in the target spelling. Tests exercise every pair in both directions in lower, title and upper case. Add separate context tests for ambiguous forms.

## Refreshing the engine

Use a clean checkout and Python 3.12 or later. To update the pin, review changes to source, the data manifest and licence files, then change `REVISION` and the selected files in the script. Check for obsolete files after regenerating the subset.

```sh
git clone https://github.com/sewstie/pravapis.git ../pravapis
git -C ../pravapis checkout --detach 3a45284bda9d60da8ba2e7a34f23e8b5daeb8ed6
python -m pip install -e '.[dev,service,orthography]'
python tools/vendor_pravapis.py ../pravapis
python -m pytest -q
python tools/evaluate_orthography.py ../pravapis
python -m pip wheel --no-deps . -w dist
```

Review the diff, repeat the examples in the README from an installed wheel outside the checkout and run the website tests against the Docker service. Update both changelogs for rule changes.

## Measured quality

On the pinned upstream Wikipedia test split, 1,225 aligned pairs contain 2,116 expected in-scope word changes per direction. The evaluator ignores case and normalises apostrophes. Recall measures the fraction of required changes made correctly. Precision measures the fraction of edits that match the reference, counting edits to unchanged words as errors. Some of the local corrections were checked against this corpus, so these numbers measure regression performance on known examples. They are not a guarantee of reversibility or accuracy on other material.

| Target | Names | Correct | Recall | Precision |
|---|---|---:|---:|---:|
| Classical | Off | 1,575 | 74.43% | 96.10% |
| Classical | On | 1,577 | 74.53% | 96.04% |
| Official | Off | 1,589 | 75.09% | 98.09% |
| Official | On | 1,591 | 75.19% | 97.97% |

## Attribution

Pravapis code, rules and reviewed lexicons are [MIT](../src/bel_lat/_pravapis/LICENSE) © 2026 Vladislav Hushcha. The [upstream data licence index](../src/bel_lat/_pravapis/data/LICENSE) covers individual sources.

[GrammarDB](https://github.com/Belarus/GrammarDB) © Aleś Bułojčyk and Uładzimir Koščanka is licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The three compiled tables derived by Pravapis from RELEASE-202601 are redistributed unchanged under that licence. The [stress](../src/bel_lat/_pravapis/data/stress/README.md) and [morphology](../src/bel_lat/_pravapis/data/morphology/README.md) directories contain their provenance and source checksums.
