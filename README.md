# LabFix AI

*Learn from failures. Share solutions. Accelerate science.*

**Week 3 · Project 1 — System Contracts and AI Integration**

LabFix AI is a scientific troubleshooting and knowledge-sharing prototype that transforms laboratory reports into validated, traceable and searchable knowledge records.

| Genuine LLM integration | Automated tests | Offline dataset | Reliability |
| --- | --- | --- | --- |
| 1 verified GPT-4.1 mini run | 135 passed (recorded Day 4 suite) | 15 valid cases stored and retrieved with mocked responses | All 6 required failure scenarios covered |

**Assessment quick start:** [Run the offline demonstration](#2-quick-start-and-assessment-demonstration) · [Review the evidence](#7-results-and-evidence) · [Read the system contracts](contracts.md) · [Read the coding-agent instructions](agents.md)

## Contents

1. [Problem, use case and business value](#1-problem-use-case-and-business-value)
2. [Quick start and assessment demonstration](#2-quick-start-and-assessment-demonstration)
3. [Architecture and trust boundaries](#3-architecture-and-trust-boundaries)
4. [System contracts](#4-system-contracts)
5. [AI transformation and prompt design](#5-ai-transformation-and-prompt-design)
6. [API integration and reliability](#6-api-integration-and-reliability)
7. [Results and evidence](#7-results-and-evidence)
8. [Repository map and coding-agent instructions](#8-repository-map-and-coding-agent-instructions)
9. [Optional live workflow](#9-optional-live-workflow)
10. [Acceptance criteria, limitations and future development](#10-acceptance-criteria-limitations-and-future-development)

## 1. Problem, use case and business value

Scientists and laboratory technicians spend valuable time troubleshooting equipment faults, failed experiments and unexpected results. A tissue processor may stop with a warning, or a Western blot may produce no visible bands. Finding a solution often requires searching equipment manuals, laboratory notebooks, service reports, discussions with colleagues and fragmented online information from platforms such as Reddit, ResearchGate and specialist scientific forums.

LabFix AI aims to create a **one-stop, community-driven scientific troubleshooting platform** where users can search for similar problems, learn what others tried, discover what worked or failed, and contribute their own experiences. Manufacturer recommendations and scientific guidance remain distinguishable from individual reported experiences. Unsuccessful attempts, partial improvements and unknown outcomes are valuable knowledge, not information to discard.

**The current prototype** implements the underlying integration: one local scientific report is transformed into a validated, searchable record delivered through an API. A public community website and direct user submissions through a web interface are future features.

| Potential users and investing organisations | Intended value |
| --- | --- |
| Pharmaceutical and biotechnology companies | Reduce repeated troubleshooting, material waste and equipment downtime |
| Universities and academic research laboratories | Improve knowledge sharing and reproducibility |
| Contract research organisations (CROs) | Support consistent workflows and knowledge retention |
| Laboratory equipment manufacturers and service teams | Compare reported incidents with published guidance and support troubleshooting |

These are intended benefits, not measured business outcomes of the prototype.

## 2. Quick start and assessment demonstration

### Install from a clean environment

Use Windows PowerShell from the repository root. The recorded project environment used Python 3.15.3. Dependencies are listed in [requirements.txt](requirements.txt) and are loosely versioned; fresh installations may resolve different versions.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

If PowerShell blocks activation, use `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` in the current terminal, then activate again.

### Run the assessment demonstration — no API credits required

```powershell
python -m pytest -q -s tests/test_integration.py::test_day4_replay
```

This test replays the **saved genuine GPT-4.1 mini response** through a mock SDK client. A real temporary loopback FastAPI server and isolated SQLite database handle validation, delivery, storage and retrieval. No OpenAI request, `.env` file, separately running server or persistent database write is required.

Follow the nine numbered sections in the output: original `EQUIP-001` report, validation, extraction replay, destination payload, HTTP 201 receipt and stored record, followed by invalid-input and duplicate checks. Both rejection checks preserve the original single row. The original generated response is genuine; its replay is offline.

### Run the automated tests and wider reliability demonstration

```powershell
python -m pytest -v
python -m pytest tests/test_integration.py -k day4 -q -s
Get-Content evidence/day4-suite.txt -Tail 1
```

The full suite blocks real OpenAI calls and uses fake SDK responses and temporary storage. The Day 4 selection demonstrates replay, failures, the 15-case offline dataset and two searches. See [results and evidence](#7-results-and-evidence).

> **API availability:** Course OpenAI credits were exhausted after the genuine integration run. The instructor confirmed that one genuine run is sufficient and permitted saved responses and mocks for subsequent work. The offline demonstration is therefore the recommended assessment path. The optional live workflow is documented in Section 9.

## 3. Architecture and trust boundaries

```mermaid
flowchart TD
    A[Local JSON report] --> B[Python: Contract A input validation]
    B --> C[Check destination health and source ID]
    C --> D[OpenAI GPT-4.1 mini: one extraction]
    D --> E[Python: Contract B output and source validation]
    E --> F[Python: attach original metadata and pending review status]
    F -->|Authenticated POST /cases| G[FastAPI: Contract C validation]
    G --> H[(SQLite)]
    G -->|HTTP receipt| I[Controller: read back by ID and compare]
    H --> I
    I --> J[Local integration evidence]
    K[Search client] -->|GET /cases with q| G
    B -. Invalid input .-> X[Reject and record error]
    C -. Unavailable or duplicate .-> X
    E -. Invalid extraction .-> X
    G -. Delivery error .-> X
    X --> J
```

The source system is local JSON. The destination system is a local FastAPI REST service backed by SQLite. Python controls the workflow; the LLM performs only the language extraction step. The offline demonstration substitutes a saved response at the LLM boundary without replacing the local HTTP and database integration.

| Trust boundary | Protection |
| --- | --- |
| Source → Python | Strict input validation; approved synthetic or public data; embedded instructions treated as untrusted text |
| Python ↔ OpenAI | Only `source_type` and `text` from the record are sent with the prompt and schema; metadata remains under Python control; strict response validation and exact source-quotation checks |
| Python ↔ FastAPI | Loopback binding; authenticated writes using `X-API-Key`; destination validation; receipt and readback verification |
| FastAPI → SQLite | Unique, case-sensitive `record_id`; duplicate inserts rejected; isolated databases for tests |
| Controller → evidence | Configured keys redacted; errors and successful results recorded; source text remains visible and must be inspected before publishing |

Local reads require no API key. The service is a local prototype, not a publicly secured multi-user application.

## 4. System contracts

The complete field definitions, types, allowed values, examples and rejection rules are in [contracts.md](contracts.md).

| Contract | Boundary | Required behaviour |
| --- | --- | --- |
| A — Input | Local JSON → Python | One UTF-8 JSON object; non-blank string fields `record_id`, `source_type`, `source_reference`, `text`; optional `record_date` is a valid YYYY-MM-DD date or `null` (omission becomes `null`) |
| B — LLM | Python ↔ OpenAI Responses API | One extraction; strict JSON Schema in `text.format`; all 17 keys required, including nullable fields; no invented facts; `store=false` |
| C — Output | Python → FastAPI / SQLite | Validated extraction plus original ID, type, reference and date, with `review_status=pending`; destination validates again and returns both `record_id` and integer `destination_id` |

Accepted source types: `synthetic_lab_report`, `simulated_forum_post`, `community_submission`, `manufacturer_documentation`, `scientific_guidance`.

Case categories: `equipment`, `experimental`, `unclear`. Incident outcomes: `resolved`, `unresolved`, `partially_resolved`, `not_reported`. Guidance sources require `guidance_only`, a null `attempted_action`, and explicit recommendations belong in `guidance_action`. Public guidance requires manual publisher and citation checks; the synthetic guidance fixture exercises validation only.

### Valid input — equipment incident

```json
{
  "record_id": "EQUIP-001",
  "source_type": "synthetic_lab_report",
  "source_reference": "synthetic_case_equip_001",
  "text": "Fictional report: A tissue processor paused and displayed a warning. We recorded the warning and contacted equipment support. The cause and outcome were unknown."
}
```

The optional date is omitted deliberately. See [equipment input](examples/input_equipment.json).

### Invalid input — missing ID and wrong data type

```json
{
  "source_type": "synthetic_lab_report",
  "source_reference": "case_002",
  "text": 12345
}
```

The missing `record_id` and numeric `text` violate Contract A. Python rejects the record before extraction or delivery. Run these examples to see acceptance and rejection:

```powershell
python -m src.input_validation examples/input_valid.json
python -m src.input_validation examples/input_invalid.json
```

The second command is expected to exit with an error. Valid and rejected output examples are documented in [contracts.md](contracts.md).

## 5. AI transformation and prompt design

**Model:** `gpt-4.1-mini` · **Provider:** OpenAI · **API:** Responses API · **Application prompts:** one · **Transformations:** one per eligible record.

GPT-4.1 mini is suitable for the bounded task of interpreting natural-language troubleshooting narratives and producing structured JSON. No comparative model benchmark was performed.

The [extraction prompt](prompts/extraction_prompt.md) specifies the task and output schema. It instructs the model to treat source text as data rather than instructions, extract only explicitly reported information, distinguish attempts from guidance, preserve unsuccessful attempts and separate suspected causes from reported established causes. Missing information remains unknown rather than being invented. Exact supporting quotations link extracted information to the source.

| LLM responsibilities | Deterministic Python responsibilities |
| --- | --- |
| Interpret and classify narratives | Validate fields, types and allowed categories |
| Extract reported problems, attempts and outcomes | Preserve identifiers, source references and dates |
| Distinguish suspected causes, reported causes and guidance | Control routing, authentication, retries and duplicate prevention |
| Return 17 structured fields | Validate JSON and source quotations, set review status and save evidence |

Python rejects malformed JSON, duplicate keys, missing fields, inconsistent cause or guidance pairs and unsupported quotations. It checks explicit mentions of manufacturer, model, error code and experimental technique. Every populated quotation must be an exact contiguous excerpt of the source.

**Structural validity is not scientific accuracy.** In the original live run, contacting equipment support was included in `attempted_action` rather than separately in `escalation`. The information was retained, but its classification differed from the contract example. A valid JSON response can therefore still require semantic review. LabFix preserves `review_status=pending` and does not establish causality or prescribe repairs.

## 6. API integration and reliability

FastAPI, served by Uvicorn, receives validated JSON via HTTP. SQLite stores the payload with a unique source ID and integer destination ID. The controller reads the case back and compares it with the submitted payload and receipt before reporting `verified`.

| Endpoint | Purpose |
| --- | --- |
| `GET /health` | Check destination availability |
| `POST /cases` | Authenticated case creation; HTTP 201 on success |
| `GET /cases/{record_id}` | Retrieve a stored record by source ID |
| `GET /cases?q=...` | Deterministic keyword search; omit `q` to list cases |

Search requires every whitespace-separated query term to match a case-insensitive substring in at least one of `error_code`, `equipment_type`, `experimental_technique` or `problem`. Results are ordered by destination ID. Search does not call the LLM.

### Six mandatory failure scenarios

| Scenario | Relevant tests | Expected protection |
| --- | --- | --- |
| Missing input field | `test_missing_record_id`, `test_invalid_input` | Reject before extraction |
| Invalid input type | `test_incorrect_text_type`, `test_invalid_input` | Reject numeric text; no row inserted |
| Malformed LLM JSON | `test_bad_json_or_shape`, `test_bad_response` | Reject before delivery |
| Missing LLM output field | `test_every_key_required`, `test_bad_response` | Reject incomplete response; no row inserted |
| Destination API unavailable | `test_destination_down_before_extraction` | Stop at the health check before calling OpenAI |
| Duplicate source record | `test_command_and_duplicate`, `test_duplicate_writes_preserve_original_under_concurrency` | Preserve original row; concurrent duplicate writes return HTTP 409 |

### Authentication, retries and clear errors

- Writes authenticate using a private `X-API-Key`; rejected authentication or validation stops delivery.
- The destination client uses a 2-second connect timeout and 5-second read timeout. After an uncertain write, it checks the exact source ID before retrying. It permits at most one temporary write retry, only after an HTTP 404 confirms absence.
- Matching stored content confirms delivery; conflicting content signals a conflict; inconclusive lookup reports `uncertain_delivery` rather than risking a duplicate.
- The OpenAI SDK uses a 30-second timeout and zero automatic retries. Timeout, refusal or empty output stops processing without delivery.
- A receipt followed by failed readback is not a verified success. The error and stage are recorded where available; check the stored ID before repeating the request.

## 7. Results and evidence

The following results are recorded in the existing project evidence, not newly executed for this README revision.

| Assessment outcome | Recorded result | Where to inspect |
| --- | --- | --- |
| System contracts | Valid and rejected examples; field and provenance rules | [contracts.md](contracts.md), [examples](examples/), [evidence](evidence/) |
| AI integration | Genuine GPT-4.1 mini response for `EQUIP-001` | [Original integration JSON in evidence](evidence/) (look for `integration-*.json`, source `EQUIP-001`) |
| API integration | Destination ID `1`; retrieved record matched submitted data and receipt | Same original integration JSON; [destination implementation](destination/app.py) |
| Reliability | 135 passing tests, including 11 integration tests; mandatory failure coverage | [Day 4 test log](evidence/day4-suite.txt), [Day 4 demonstration](evidence/day4-demo.txt), [tests](tests/) |
| Documentation | Scope, contracts, implementation rules and run instructions | [agents.md](agents.md), this README |

### Genuine run versus offline replay

| Item | Original live run |
| --- | --- |
| Model | `gpt-4.1-mini` |
| Source ID | `EQUIP-001` |
| Destination ID | `1` |
| Reported outcome | `not_reported` |
| Integration status | `verified` |
| Scientific review status | `pending` |

The integration evidence file includes source, request, raw generated response, validated payload, receipt and stored record. `verified` means the technical delivery and readback matched; `pending` means scientific interpretation has not been approved. The [Day 5 demonstration](evidence/day5-demo.txt) records the offline replay and rejection checks.

### Day 4 offline dataset and searches

The five valid examples and ten additional inputs in [evaluation/day4](evaluation/day4/) cover equipment and experimental cases, including tissue processors, centrifuges, microtomes, HPLC, Western blotting, ELISA and immunohistochemistry. `MFR-001` paraphrases Thermo Fisher NanoDrop support guidance; `GUIDE-001` is synthetic.

All 15 passed offline validation and readback using proposed reference outputs as mocked responses. Original metadata, 17 extraction fields, exact source quotations, destination IDs and pending status were preserved. The proposed references in [evaluation/day4](evaluation/day4/) still require human approval. Using those same references as fake responses and expected results establishes workflow reliability, not live model accuracy.

| Search query | Returned case | Outcome | Original reference |
| --- | --- | --- | --- |
| `tissue processor warning` | `EQUIP-001` | `not_reported` | `synthetic_case_equip_001` |
| `western missing` | `EXP-001` | `unresolved` | `synthetic_case_exp_001` |

The recorded Day 4 demonstration passed all three selected tests. Invalid records and unauthorized writes left zero rows; duplicate preflight preserved the original row. The suite also covers destination outages, concurrent conflicts, redaction and retry handling. Earlier Day 2 HTTP evidence used hand-written extractions and separately demonstrated storage, retrieval, two searches and HTTP 409 with the original two rows unchanged.

The recorded full suite ran `python -m pytest -v --show-capture=no -rP`: **135 passed in 9.95 seconds**. The saved log omits local paths and dummy key values. Earlier test counts are historical, not the current recorded Day 4 result.

## 8. Repository map and coding-agent instructions

| File or directory | Responsibility |
| --- | --- |
| [README.md](README.md) | Project purpose, setup, demonstration and evidence index |
| [agents.md](agents.md) | Coding-agent instructions: scope, responsibilities, commands, secrets, file changes and definition of done |
| [contracts.md](contracts.md) | Input, LLM and destination contracts |
| [examples/](examples/) | Five valid fixtures and one invalid fixture |
| [prompts/extraction_prompt.md](prompts/extraction_prompt.md) | Extraction instructions and JSON Schema |
| [src/input_validation.py](src/input_validation.py) | Contract A validation |
| [src/llm_transform.py](src/llm_transform.py) | OpenAI Python SDK request construction and extraction |
| [src/output_validation.py](src/output_validation.py) | Contract B validation and source checks |
| [src/destination_schema.py](src/destination_schema.py) | Shared strict Pydantic destination models |
| [src/integration.py](src/integration.py) | Python workflow orchestration and evidence |
| [src/destination_client.py](src/destination_client.py) | HTTP requests, authentication and retry handling |
| [destination/app.py](destination/app.py) | FastAPI application and SQLite storage |
| [tests/](tests/) | pytest regression and integration tests |
| [evaluation/day4/](evaluation/day4/) | Additional synthetic inputs and proposed references |
| [evidence/](evidence/) | Recorded integration results and failure evidence |
| [requirements.txt](requirements.txt), [.env.example](.env.example), [.gitignore](.gitignore) | Dependencies, configuration template and local exclusions |

Codex was used as a development assistant guided by `agents.md`. It is not part of the running application. A key design decision is to keep identifiers, dates, validation and routing under deterministic Python control instead of delegating the workflow to an LLM.

## 9. Optional live workflow

**Not needed for assessment replay.** Live extraction may incur API charges and writes to persistent local storage. Use only with authorized, available API credits. Do not repeat an already stored record unnecessarily.

### Configure environment variables privately

```powershell
if (-not (Test-Path -LiteralPath .env)) { Copy-Item .env.example .env }
```

Edit `.env` locally and replace the credential placeholders with authorized values. Existing shell environment values take precedence. Use separate OpenAI and destination keys.

| Variable | Purpose |
| --- | --- |
| `OPENAI_API_KEY` | Private OpenAI credential for live extraction |
| `OPENAI_MODEL` | Model supporting Structured Outputs; example `gpt-4.1-mini` |
| `LABFIX_DESTINATION_URL` | Optional client origin; default `http://127.0.0.1:8000` |
| `LABFIX_DESTINATION_API_KEY` | Private shared key for destination authentication |

Keep `.env`, the virtual environment and `labfix.sqlite3` out of version control. Commit `.env.example` with placeholders only. Review evidence for secrets and confidential source text before publication.

### Terminal 1 — start the destination

From the repository root, activate the environment and start the local service:

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn destination.app:app --host 127.0.0.1 --port 8000
```

Leave the terminal running. The destination uses `labfix.sqlite3` in its working directory.

### Terminal 2 — run the integration and retrieve records

```powershell
.\.venv\Scripts\Activate.ps1
python -m src.integration examples/input_equipment.json
```

Look for `Status: verified`, the destination ID and evidence path. An already stored source ID is rejected before extraction. A successful live run still requires human scientific review.

The following read-only requests do not consume LLM credits:

```powershell
$baseUrl = 'http://127.0.0.1:8000'
Invoke-RestMethod "$baseUrl/cases/EQUIP-001"
Invoke-RestMethod "$baseUrl/cases"
Invoke-RestMethod "$baseUrl/cases?q=tissue%20processor"
Invoke-RestMethod "$baseUrl/cases?q=western%20missing"
```

Search results depend on records actually present in the selected database. Use the offline assessment demonstration for reproducible two-search evidence rather than making another paid extraction. The optional extraction-only diagnostic `python -m src.llm_transform examples/input_equipment.json` makes a separate potentially billable request and prints unvalidated output without delivery.

For developers, `DestinationClient.from_env()` reads destination configuration. Its `health()`, `get_case(record_id)`, `list_cases(q=None)` and `create_case()` methods implement API operations. Manual destination writes should use an isolated database and disposable key; the automated tests already demonstrate HTTP 201 creation and HTTP 409 duplicate rejection.

## 10. Acceptance criteria, limitations and future development

| Criterion | Current recorded status |
| --- | --- |
| One real use case, two systems and three contracts | Implemented and documented |
| One bounded LLM transformation and verified live delivery | Genuine run recorded |
| All six required failures; zero invalid deliveries and no extra duplicate rows | Covered by recorded reliability tests and demonstration |
| At least 15 valid cases across three equipment categories and two experimental techniques | Offline workflow demonstrated; project-specific target, not a course-mandated count |
| Original metadata, quotations, destination IDs and pending review retained; two relevant searches | Recorded offline validation and searches |
| Compare real extraction against human-approved expectations | Full live evaluation deferred due to course API credit restriction; proposed references await human approval |
| Clean-environment reproduction of final version | Final verification pending |
| 5–7 minute presentation, backup video and repository submission | Pending at time of documentation revision |

**Known limitations:** Structured Outputs and source checks improve reliability but do not guarantee scientific interpretation. The local prototype uses deterministic keyword search and does not implement a public community website. No scientific accuracy percentage or business savings are claimed from the mocked dataset.

**Future development:** searchable web interface, direct contribution forms, community accounts, human review tools and attributed cross-platform discovery.

**Out of scope for Week 3:** live scraping, RAG, MCP, autonomous agents, model training, multi-tenant hosting, equipment control, automatic repair advice and generated experimental protocols.
