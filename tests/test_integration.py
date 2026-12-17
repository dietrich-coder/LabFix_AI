"""Mock only OpenAI on the successful loopback HTTP path."""
import json
from unittest.mock import MagicMock

import pytest
import requests

from src import integration as app, llm_transform
from src.destination_client import DestinationClientError

ROOT = llm_transform.ROOT
SOURCE = ROOT / "examples/input_equipment.json"


@pytest.fixture
def sdk(monkeypatch, tmp_path, live_client):
    monkeypatch.setenv("OPENAI_API_KEY", "mock-private-key")
    monkeypatch.setenv("OPENAI_MODEL", "mock-model")
    monkeypatch.setenv("LABFIX_DESTINATION_API_KEY", "fixture-only")
    monkeypatch.setattr(llm_transform, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(app, "EVIDENCE", tmp_path)
    monkeypatch.setattr(app.DestinationClient, "from_env", lambda: live_client)
    factory = MagicMock()
    monkeypatch.setattr(llm_transform.openai, "OpenAI", factory)
    create = factory.return_value.__enter__.return_value.responses.create
    contract = (ROOT / "contracts.md").read_text(encoding="utf8")
    create.return_value.status = "completed"
    create.return_value.output_text = contract.split("case EQUIP-001\n", 1)[1].split("```json")[1].split("```")[0]
    return create


def test_command_and_duplicate(sdk, live_client, monkeypatch):
    monkeypatch.setattr(app.sys, "argv", ["integration", str(SOURCE)])
    assert app.main() == 0
    data = next(app.EVIDENCE.glob("integration-*.json")).read_text(encoding="utf8")
    assert "mock-private-key" not in data and "fixture-only" not in data
    report = json.loads(data)
    assert report["request"] == sdk.call_args.kwargs
    assert set(json.loads(report["request"]["input"])) == {"source_type", "text"}
    assert report["response"] == sdk.return_value.output_text
    assert report["stored"]["review_status"] == "pending"
    assert report["stored"]["source_reference"] == report["source"]["source_reference"]
    assert report["stored"]["destination_id"] == report["receipt"]["destination_id"]
    assert app.run(SOURCE)["error"] == "duplicate_record"
    sdk.assert_called_once()
    assert len(live_client.list_cases()) == 1


def test_invalid_input(sdk, live_client):
    result = app.run(SOURCE.with_name("input_invalid.json"))
    assert "record_id" in result["error"] and "text" in result["error"]
    sdk.assert_not_called()
    assert not live_client.list_cases()


@pytest.mark.parametrize("raw", ["{", "{}", "invented"])
def test_bad_response(sdk, live_client, raw):
    if raw == "invented":
        raw = json.dumps({**json.loads(sdk.return_value.output_text), "supporting_quote": "invented"})
    sdk.return_value.output_text = raw
    report = app.run(SOURCE)
    assert report["stage"] == "validation" and "error" in report
    if raw == "{}":
        assert "outcome" in report["error"]
    assert not live_client.list_cases()


def test_destination_down_before_extraction(sdk, live_client, monkeypatch):
    with monkeypatch.context() as patch:
        send = MagicMock(side_effect=requests.ConnectionError())
        patch.setattr(requests.Session, "send", send)
        result = app.run(SOURCE)
    assert result["stage"] == "preflight"
    assert result["error"] == "transport_failure"
    send.assert_called_once()
    assert send.call_args.args[0].url.endswith("/health")
    sdk.assert_not_called()
    assert not live_client.list_cases()


def test_uncertain_write(sdk, live_client, monkeypatch):
    write = MagicMock(side_effect=DestinationClientError("uncertain_delivery"))
    monkeypatch.setattr(live_client, "create_case", write)
    assert app.run(SOURCE)["error"] == "uncertain_delivery"
    write.assert_called_once()


def test_extraction_failure(sdk, live_client):
    sdk.return_value.status = "incomplete"
    assert app.run(SOURCE)["stage"] == "extraction"
    assert not live_client.list_cases()


def test_day4_replay(sdk, live_client, monkeypatch):
    saved = ROOT / "evidence/integration-f2d66d5ed8dc4c95a240bac198f7e165.json"
    original = json.loads(saved.read_text(encoding="utf8"))
    assert original["request"]["model"] == "gpt-4.1-mini"
    monkeypatch.setenv("OPENAI_MODEL", "gpt-4.1-mini")
    sdk.return_value.output_text = original["response"]
    result = app.run(SOURCE)
    assert result["status"] == original["status"] == "verified"
    for field in ("source", "request", "response", "payload", "receipt", "stored"):
        assert result[field] == original[field], field
    # Keep the recording on the same isolated HTTP service for all nine steps.
    assert result["receipt"]["destination_id"] == 1
    rows = live_client.list_cases()
    assert len(rows) == 1 and rows[0].model_dump() == result["stored"]
    invalid = SOURCE.with_name("input_invalid.json")
    rejected = app.run(invalid)
    assert rejected["stage"] == "input"
    assert all(issue in rejected["error"] for issue in ("record_id: missing", "text: string_type"))
    assert live_client.list_cases() == rows
    duplicate = app.run(SOURCE)
    assert duplicate["stage"] == "preflight" and duplicate["error"] == "duplicate_record"
    assert live_client.list_cases() == rows
    sdk.assert_called_once_with(**result["request"])

    def show(title, value):
        print(f"\n=== {title} ===")
        print(value if isinstance(value, str) else json.dumps(value, indent=2))

    show("1. Original JSON | examples/input_equipment.json", SOURCE.read_text(encoding="utf8"))
    show("2. Contract A passed | validated source", result["source"])
    show("3. Extraction prompt | saved GPT-4.1 mini replay, zero live calls",
         result["request"]["instructions"])
    print("\nModel input", result["request"]["input"])
    print("\nSaved response", json.dumps(json.loads(result["response"]), indent=2))
    show("4. Contract B passed | required fields and exact source quote checked",
         result["payload"]["supporting_quote"])
    show("5. Contract C | validated pending payload", result["payload"])
    show("6. FastAPI POST /cases | HTTP 201 receipt", result["receipt"])
    show("7. GET /cases/EQUIP-001 | verified temporary SQLite readback", result["stored"])
    show("8. Invalid input | examples/input_invalid.json", invalid.read_text(encoding="utf8"))
    print(rejected["error"], "| stopped before extraction | 1 row unchanged")
    show("9. Duplicate blocked at preflight | 1 row unchanged, no second extraction",
         duplicate["error"])


def test_day4_failures(sdk, live_client, tmp_path, monkeypatch):
    source = json.loads(SOURCE.read_text(encoding="utf8"))
    raw = sdk.return_value.output_text
    missing = json.loads(raw)
    del missing["outcome"]
    path = tmp_path / "input.json"

    def check(label, data, response, stage, error, calls, expected):
        path.write_text(json.dumps(data), encoding="utf8")
        before = live_client.list_cases()
        sdk.reset_mock()
        sdk.return_value.output_text = response
        result = app.run(path)
        assert result["status"] == "failed" and result["stage"] == stage
        assert error in result["error"]
        assert sdk.call_count == calls
        after = live_client.list_cases()
        assert before == after
        print(f"{label} | expected {expected} | actual {stage} {result['error']} | "
              f"mock calls {calls} | rows {len(before)} -> {len(after)}, contents unchanged")

    no_id = source.copy()
    del no_id["record_id"]
    check("Missing ID", no_id, raw, "input", "record_id: missing", 0, "reject before extraction")
    check("Numeric text", dict(source, text=123), raw, "input", "text: string_type", 0,
          "reject before extraction")
    check("Broken JSON", source, "{", "validation", "Malformed JSON", 1, "skip delivery")
    check("Missing outcome", source, json.dumps(missing), "validation", "outcome: missing", 1,
          "skip delivery")
    with monkeypatch.context() as patch:
        patch.setattr(live_client, "_api_key", "invalid-test-value")
        write = MagicMock(wraps=live_client._write)
        patch.setattr(live_client, "_write", write)
        check("Invalid write key", source, raw, "delivery", "unauthorized", 1,
              "reject without retry")
        write.assert_called_once()
    assert app.run(SOURCE)["status"] == "verified"
    assert len(live_client.list_cases()) == 1
    check("Duplicate ID", source, raw, "preflight", "duplicate_record", 0, "keep original")


def test_day4_dataset(sdk, live_client):
    folder = ROOT / "evaluation/day4"
    references = json.loads(
        (folder / "proposed_references_human_approval_required.json").read_text(encoding="utf8")
    )
    paths = sorted((folder / "inputs").glob("*.json")) + sorted(
        p for p in (ROOT / "examples").glob("input_*.json") if p.name != "input_invalid.json"
    )
    assert len(paths) == len(references) == 15
    print("Proposed references as mocks | workflow only | human approval pending")
    stored = {}
    for path in paths:
        source = app.load_input(path)
        reference = references[source.record_id]
        sdk.return_value.output_text = json.dumps(reference)
        result = app.run(path)
        assert result["status"] == "verified", result.get("error")
        row = result["stored"]
        assert row == {**source.model_dump(exclude={"text"}), **reference,
                       "review_status": "pending", "destination_id": result["receipt"]["destination_id"]}
        stored[source.record_id] = row
        print(json.dumps(row))
    assert sdk.call_count == len(stored) == len(live_client.list_cases()) == 15
    for query, target in [("tissue processor warning", "EQUIP-001"), ("western missing", "EXP-001")]:
        matches = [case.model_dump() for case in live_client.list_cases(query)]
        assert matches == [stored[target]]
        print(json.dumps({"q": query, "cases": matches}))
