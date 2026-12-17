# Day 3 Step 1 — Offline prompt checks

On 2026-12-15 with Python 3.15.3 and pytest 9.2.0, the initial sandbox run
could not access the Windows pytest temporary directory. With access restored,
`python -m pytest -v tests/test_input.py` passed all 22 baseline tests.
`python -m pytest -v` passed 65 tests in 4.91 seconds with zero failures or errors.
The total includes 61 existing tests and four new checks in tests/test_extraction_prompt.py.

- The prompt schema matched the 17 extraction fields, required keys, types,
  enum values and nullability in the shared payload model. Extra keys are forbidden.
- The instructions included all five source labels and the untrusted text and invention rules.
- EQUIP-001 passed with not_reported and an exact supporting quote.
- EXP-001 passed with unresolved and exact report and suspected cause quotes.

Both examples came from the hand-written valid responses in contracts.md.
No OpenAI call was made. Model accuracy and resistance to embedded instructions
remain untested.
