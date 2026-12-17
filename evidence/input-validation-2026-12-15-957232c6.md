# Input validation evidence

Validation date: 2026-12-15 (Europe/Berlin).

## Full test suite

`python -m pytest -v` exited with code 0. Result: 22 passed in 0.80s.
This includes the original unknown-source rejection test and four new example tests.

## CLI results

Ran `python -m src.input_validation <example path>` for each JSON example.

```text
Valid input: examples/input_community.json
Exit code: 0
Valid input: examples/input_equipment.json
Exit code: 0
Valid input: examples/input_experiment.json
Exit code: 0
Input validation failed:
  record_id: Field required
  text: Input should be a valid string
Exit code: 1
Valid input: examples/input_scientific_guidance.json
Exit code: 0
Valid input: examples/input_valid.json
Exit code: 0
```

The SHA-256 hashes of the original valid and invalid example files matched their pre-change hashes. This report records relative paths, validation messages, and exit codes.
