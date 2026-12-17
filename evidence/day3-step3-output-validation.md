# Day 3 Step 3 — Offline output validation

Run `python -m pytest -v` from the repository root. Python 3.15.3 and pytest
9.2.0 reported 124 passed, 0 failed in 9.36 seconds, including 35 new cases
in tests/test_output_validation.py.

The hand-written Contract B responses for EQUIP-001 and EXP-001 passed with
their original metadata and pending status. Synthetic guidance passed for both
guidance types. The validator rejected malformed JSON, duplicate keys, each
of the 17 required keys omitted in turn, invalid types and categories, extra
fields, metadata injection, mismatched quotes and unsupported technical mentions.

The tests used synthetic fixtures and mocked OpenAI calls. The user's live
response was not supplied for validation. The validator performs no delivery.
Human review is still needed to assess the meaning of matching excerpts.
