# LabFix AI

**Learn from failures. Share solutions. Accelerate science.**

## Project vision

A tissue processor pauses with a warning. A Western blot shows missing bands. Before repeating a run, a scientist wants to know what others tried, what changed and where the evidence came from.

A manual may describe the instrument without covering the exact situation. A colleague may remember a similar incident, while the details sit in a laboratory notebook, a service report or a discussion on Reddit, ResearchGate or a specialist forum. When those accounts are hard to find, teams risk repeating unsuccessful work and losing practical knowledge when colleagues move on.

LabFix AI aims to bring that experience together in a searchable, community-driven collection. The **Week 3 prototype** implements the path from one local report to a traceable, searchable record. The public community platform is a longer-term goal.

## The proposed solution

Scientists would search by equipment, error code, technique or symptom, compare cases and follow each reference back to its source. They could contribute observations, attempted solutions and outcomes directly. Manufacturer recommendations and scientific guidance would remain distinguishable from individual experience.

A failed attempt can save someone else a repeat experiment. A partial improvement may deserve follow-up. An unknown result means the source gives no answer. Keeping these distinctions visible is central to the product.

### Target users and intended benefits

- **Scientists and technicians** in academic, biotechnology, pharmaceutical and contract research laboratories could spend less time searching, avoid repeated unsuccessful attempts and conserve materials.
- **Laboratory managers and research teams** could retain practical knowledge across staff changes, improve reproducibility and share observations across sites.
- **Equipment manufacturers and service professionals** could compare documented incidents with published guidance and help reduce downtime.

These are intended scientific and business benefits. The prototype measures integration behaviour. It has no measurements of time, cost or material savings.

## The role of artificial intelligence

The model performs one task per eligible record. It turns an unstructured narrative into a structured account of what the source explicitly reports. It separates problems, attempts, outcomes, escalation, recommendations, established claims and suspected causes. Unknown details stay null or use the contract's missing-information categories.

Python controls validation, provenance, routing, duplicate checks, HTTP communication and evidence. Exact quotations support traceability. A human still needs to judge whether the interpretation is justified. LabFix does not establish scientific causality, prescribe repairs or replace manufacturer safety instructions and professional judgment.

## Week 3 Project and current status

| Assessment area | Implementation and evidence |
|---|---|
| System contracts | [Contracts A, B and C](contracts.md) define the source, extraction and destination. [Input validation evidence](evidence/input-validation-2026-12-15-957232c6.md) covers accepted and rejected examples. |
| AI integration | [Prompt checks](evidence/day3-step1-prompt-2026-12-15.md), [mocked SDK tests](evidence/day3-step2-offline.md) and [output validation](evidence/day3-step3-output-validation.md) cover the extraction boundary. |
| API integration | The [saved integration run](evidence/integration-f2d66d5ed8dc4c95a240bac198f7e165.json) records `gpt-4.1-mini`, source `EQUIP-001`, destination ID `1`, outcome `not_reported` and review status `pending`. Run status `verified` means the retrieved record matched the submitted fields and receipt. |
| Reliability | The [full pytest log](evidence/pytest-results.txt) records 132 passing tests, including eight integration cases. The [earlier 131-test run](evidence/day3-step4-offline.md) predates the destination outage check. |
| Coding instructions and documentation | [agents.md](agents.md) defines responsibilities, change rules and completion criteria. The commands below reproduce the current workflow. |

Earlier [Day 2 HTTP evidence](evidence/day2-step4-connections-2026-12-15-876f1d55.json) demonstrates storage, retrieval and two searches with hand-written extractions. A duplicate returned HTTP 409 and the database stayed at two rows. This baseline is separate from the integrated extraction run.

## System contracts

| Boundary | Data and rules |
|---|---|
| **A — Local source** | One UTF-8 JSON object per file. Required non-blank strings are `record_id`, `source_type`, `source_reference` and `text`. Optional `record_date` is a real `YYYY-MM-DD` date or null. Omission becomes null. |
| **B — OpenAI Responses API** | The request uses `instructions`, `model`, `input`, a strict JSON schema in `text.format` and `store=false`. Only `source_type` and `text` from the record enter the model input. All 17 response keys are required, including nullable fields. |
| **C — Local REST destination** | Python combines the validated extraction with original ID, type, reference, date and `review_status` set to `pending`. FastAPI validates it again. SQLite stores a unique case-sensitive `record_id`, JSON `payload` and integer primary key `destination_id`. The receipt contains both IDs. |

Accepted source types are `synthetic_lab_report`, `simulated_forum_post`, `community_submission`, `manufacturer_documentation` and `scientific_guidance`. Check publisher and citation manually before including public guidance. The [synthetic guidance fixture](examples/input_scientific_guidance.json) exercises validation only.

For incidents, `attempted_action` records what someone did. The overall `outcome` is `resolved`, `unresolved`, `partially_resolved` or `not_reported`. Guidance sources require `guidance_only` and a null attempt. An explicit recommendation belongs in `guidance_action`. See [contracts.md](contracts.md) for every field, permitted value and example response.

### Example inputs

[Valid equipment report](examples/input_equipment.json) with the optional date omitted

```json
{
  "record_id": "EQUIP-001",
  "source_type": "synthetic_lab_report",
  "source_reference": "synthetic_case_equip_001",
  "text": "Fictional report: A tissue processor paused and displayed a warning. We recorded the warning and contacted equipment support. The cause and outcome were unknown."
}
```

[Rejected input](examples/input_invalid.json) with a missing `record_id` and numeric `text`

```json
{
  "source_type": "synthetic_lab_report",
  "source_reference": "case_002",
  "text": 12345
}
```

<a id="planned-system-flow-and-trust-boundaries"></a>

## System flow and trust boundaries

```mermaid
flowchart TD
    A[Local JSON] --> B[Validate input]
    B --> C[Check health and source ID]
    C -->|New ID| D[OpenAI structured extraction]
    D --> E[Validate JSON and compare with source]
    E --> F[Attach original metadata and pending status]
    F -->|POST /cases| G[Loopback FastAPI]
    G --> H[(SQLite)]
    G -->|Receipt| I[Read back by ID and compare]
    I --> J[Local evidence]
    C <-->|GET health and case| G
    K[Search client] -->|GET /cases with q| G
    B -.->|Invalid| J
    E -.->|Rejected| J
```

- **Source to Python.** Use approved synthetic or public data. Strict validation rejects unexpected fields and incorrect types. Treat embedded instructions as untrusted data.
- **Python to OpenAI and back.** Keep credentials in transport and source metadata in Python. Reject malformed JSON, duplicate keys, missing fields and inconsistent cause or guidance pairs. Every populated quote must be an exact contiguous excerpt. Python checks explicit mentions of manufacturer, model, error code and technique.
- **Python to destination.** Bind to loopback. Authenticate writes through `X-API-Key`. Local reads require no key. Keep the database and credentials out of version control.
- **Controller to evidence.** The CLI writes `evidence/integration-<unique-id>.json`. Successful reports include source, request, raw response, validated payload, receipt and stored record. Failures include the stage and error where available. The writer redacts configured keys, but source text remains visible. Inspect evidence before publishing.

## Technology and repository map

| Path | Responsibility |
|---|---|
| [examples/](examples/) — [src/input_validation.py](src/input_validation.py) | Five valid fixtures and one invalid fixture. Python and Pydantic implement Contract A. |
| [prompts/extraction_prompt.md](prompts/extraction_prompt.md) — [src/llm_transform.py](src/llm_transform.py) | Extraction instructions, JSON schema and official OpenAI Python SDK request. |
| [src/output_validation.py](src/output_validation.py) — [src/destination_schema.py](src/destination_schema.py) | Source checks and shared strict Pydantic models. |
| [src/integration.py](src/integration.py) — [src/destination_client.py](src/destination_client.py) | Workflow, evidence and HTTP calls using requests. |
| [destination/app.py](destination/app.py) | FastAPI served by Uvicorn with Python's sqlite3 storage. |
| [tests/](tests/) — [evidence/](evidence/) | pytest regression and integration tests, saved results and run records. |
| [requirements.txt](requirements.txt) — [.env.example](.env.example) — [.gitignore](.gitignore) | Dependencies, python-dotenv settings and local file exclusions. |

## Reproduce the project

### 1. Install and test offline

Use Windows PowerShell from the cloned repository root. The recorded suite used Python 3.15.3. Dependencies are loosely versioned, so installations can vary.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m src.input_validation examples/input_valid.json
python -m src.input_validation examples/input_invalid.json
python -m pytest tests/test_input.py -v
python -m pytest -v
```

The invalid example intentionally exits with an error. To repeat just the full suite, run `python -m pytest -v` from the project root. No OpenAI API key or running destination is required.

[Test fixtures](tests/conftest.py) block the real OpenAI client and start a temporary loopback server with isolated SQLite storage. [SDK tests](tests/test_llm_transform.py) simulate responses and errors. [Integration tests](tests/test_integration.py) return a hand-written Contract B answer through a fake SDK client. These tests verify application behaviour without measuring live model accuracy.

The [six mandatory failures](contracts.md#mandatory-failure-handling) can be located in the [verbose test output](evidence/pytest-results.txt) by test name.

| Scenario | Test to inspect | Expected result |
|---|---|---|
| Missing input ID | `test_missing_record_id`, `test_invalid_input` | Reject before extraction. |
| Wrong input type | `test_incorrect_text_type`, `test_invalid_input` | Reject numeric text. No row is stored. |
| Malformed model JSON | `test_bad_json_or_shape`, `test_bad_response` | Stop before delivery. |
| Missing model field | `test_every_key_required`, `test_bad_response` | Identify missing fields. No row is stored. |
| Destination offline | `test_destination_down_before_extraction` | Stop at the health check before calling OpenAI. |
| Duplicate ID | `test_command_and_duplicate`, `test_duplicate_writes_preserve_original_under_concurrency` | Preserve one original row. |

### 2. Configure the root environment file

```powershell
if (-not (Test-Path -LiteralPath .env)) { Copy-Item .env.example .env }
```

Edit the ignored root `.env` privately. Existing shell settings take precedence. Use separate keys and replace both placeholders before running the integration.

| Variable | Purpose |
|---|---|
| `OPENAI_API_KEY` | Private OpenAI credential required for live extraction. |
| `OPENAI_MODEL` | Required model supporting Structured Outputs. The example uses `gpt-4.1-mini`. |
| `LABFIX_DESTINATION_URL` | Optional client origin, default `http://127.0.0.1:8000`. |
| `LABFIX_DESTINATION_API_KEY` | Private shared write key required for destination health and writes. |

### 3. Start the destination in terminal 1

```powershell
python -m uvicorn destination.app:app --host 127.0.0.1 --port 8000
```

Leave this process running. The service uses `labfix.sqlite3` in its working directory.

### 4. Run one integration in terminal 2

Open a second PowerShell terminal at the repository root. The final command can incur OpenAI charges.

```powershell
.\.venv\Scripts\Activate.ps1
$baseUrl = 'http://127.0.0.1:8000'
Invoke-RestMethod "$baseUrl/health"
python -m src.integration examples/input_equipment.json
```

Look for `Status: verified`, the destination ID and the evidence path. Success confirms storage and readback. Scientific review remains pending. For an extraction-only diagnostic, `python -m src.llm_transform examples/input_equipment.json` makes a separate paid request and prints unvalidated output without delivery.

### 5. Retrieve and search

```powershell
Invoke-RestMethod "$baseUrl/cases/EQUIP-001"
Invoke-RestMethod "$baseUrl/cases"
Invoke-RestMethod "$baseUrl/cases?q=tissue%20processor"
Invoke-RestMethod "$baseUrl/cases?q=western%20missing"
```

GET /cases returns cases in destination ID order. Every whitespace-separated query term must match a case-insensitive substring in at least one of `error_code`, `equipment_type`, `experimental_technique` or `problem`.

The second search needs a relevant stored case. To add the Western blot example once, run `python -m src.integration examples/input_experiment.json` for another potentially billable extraction. Search itself makes no model call.

### Optional manual destination check

For the original Day 2 check, use an isolated working directory for the database and a disposable shared key. Start the service with the same shell key shown below. PowerShell does not automatically import the Python `.env` file. This check inserts `EXP-001`, so keep it separate from the integrated experiment run.

In a second terminal, post the synthetic Contract C payload, then read it back. On a fresh database the POST returns HTTP 201. Repeating the POST returns HTTP 409 and leaves the original case intact.

```powershell
$env:LABFIX_DESTINATION_API_KEY = 'your_local_write_key'
$baseUrl = 'http://127.0.0.1:8000'
Invoke-RestMethod "$baseUrl/health"
$contract = Get-Content -LiteralPath contracts.md -Raw -Encoding UTF8
$payload = [regex]::Match($contract, '(?s)### Valid write payload for synthetic case EXP-001.*?```json\s*(.*?)\s*```').Groups[1].Value
Invoke-RestMethod "$baseUrl/cases" -Method Post -ContentType 'application/json' -Headers @{'X-API-Key' = $env:LABFIX_DESTINATION_API_KEY} -Body $payload
Invoke-RestMethod "$baseUrl/cases"
Invoke-RestMethod "$baseUrl/cases/EXP-001"
Invoke-RestMethod "$baseUrl/cases?q=western%20missing"
```

`src.destination_client.DestinationClient.from_env()` reads `LABFIX_DESTINATION_URL` and `LABFIX_DESTINATION_API_KEY`. Pass a Contract C payload to `create_case()`, or use `health()`, `get_case(record_id)`, and `list_cases(q=None)` for reads. The client uses a 2-second connect timeout and a 5-second read timeout, checks the original ID after an uncertain write, and retries at most once after a confirmed absence.

## Failure handling and duplicate prevention

| Situation | Behaviour |
|---|---|
| Missing input field or incorrect type | Stop before extraction. Record field errors when available. |
| Unavailable destination or existing source ID | Stop before calling OpenAI. Concurrent duplicate inserts are also blocked by SQLite and return HTTP 409. |
| Model timeout, refusal or empty output | Stop without delivery. The SDK uses a 30-second timeout and zero automatic retries. |
| Invalid JSON, missing LLM field or unsupported quote | Reject before POST. Python retains control of identifiers, dates and review status. |
| Destination failure | Authentication and validation failures stop the write. For an uncertain write the client looks up the original ID. Matching content confirms delivery, different content signals conflict and inconclusive lookup reports `uncertain_delivery`. |
| Receipt obtained but readback fails | Check the stored ID before trying again. A `delivered` status with an error means verification did not finish successfully. |

## Measurable acceptance criteria

The following goals define completion of the Week 3 assessment. The linked evidence establishes individual milestones. The full demonstration still needs documentation.

- Process **15 or more** valid records across at least **three equipment categories** and **two techniques**, covering successes, failures and attributable guidance.
- Compare extracted values with manual expectations. Verify original IDs, references, types, dates, exact quotes, destination IDs and pending status for every record.
- Save both integrated searches with at least one relevant case, outcome and original reference per query.
- Demonstrate all [six mandatory failures](contracts.md#mandatory-failure-handling) with zero invalid deliveries and zero additional duplicate rows. Retain at least two distinct failure examples alongside an actual generated response and API result.
- Reproduce setup, integration and tests in a clean environment. Deliver a 5–7 minute presentation and submit the GitHub repository link.

## Scope and future development

Week 3 covers local files, one extraction task, validation, authenticated local writes and deterministic retrieval. Future work could add a searchable web interface, contribution forms, community accounts, human review tools and cross-platform discovery with clear attribution.

Live scraping, RAG, MCP, autonomous agents, model training, multi-tenant hosting, equipment control, automatic repair advice and generated experimental protocols are outside this project.
