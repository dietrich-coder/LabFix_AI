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
