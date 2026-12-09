# Cloze/highlight matcher notes

## 2026-12-09: `back out of A` not highlighted
- Cause: `back` is in `CLOZE_STOP` (particle list), so `clozeOnePattern` returned the bare token and never allowed
  `backed/backing/backs`. Strict and loose matching both failed on "She backed out of the trip ...".
- Fix: `back` gets `back(?:s|ed|ing)?` in `scripts/cloze_core.js`. Regression cases in `scripts/test_cloze_cases.js`.
- Measured (read-only dump of 8,280 `English Vocabulary` notes, `scripts/scan_cloze_misses.js`): notes with no
  highlightable example 26 -> 25. A/B vs previous core (`scripts/eval_cloze_regression.js`): 2 notes changed
  (`back out of A`, `back up`), both improvements, 0 regressions.
- Remaining 25 misses are a different cause: numbers/formulas spelled out in words in `단어` but written as digits or
  symbols in `예문` (e.g. `twenty-first` vs `21st`, `one third` vs `1/3`). Not fixed here.
- Not verified: rendering inside the Anki client. The fix only takes effect after the note-type templates are rebuilt
  with `scripts/build_vocab_templates.py` and synced.
