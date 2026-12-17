# Day 3 Step 4 — Offline integration

Python 3.15.3, pytest 9.2.0. Running `python -m pytest -v` passed 131 tests
in 7.28 seconds, including seven new integration cases.

The command test used the hand-written EQUIP-001 response from Contract B.
A real loopback Uvicorn server and temporary SQLite database accepted one
pending case. Readback matched the validated payload and receipt. The test
checked the temporary JSON evidence for the request, response, stored ID,
source reference and absence of both test keys. A duplicate skipped extraction
and left one row. Invalid input, malformed JSON, missing output fields, an
invented quote and incomplete extraction left zero rows. A simulated uncertain
delivery stopped without a controller retry.

No live OpenAI request was made. Live evidence requires a separate run.
