import json

import pytest
from pydantic import ValidationError
import requests

from src.destination_client import DestinationClient, DestinationClientError


@pytest.mark.parametrize("record_id", ["Case / 7? # β", ".", ".."])
def test_actual_http_round_trip(live_client, case_payload, record_id):
    case_payload["record_id"] = record_id
    assert live_client.health().status == "ok"
    assert live_client.get_case(record_id) is None
    receipt = live_client.create_case(case_payload)
    assert receipt.record_id == record_id
    stored = live_client.get_case(record_id)
    assert stored.model_dump() == {**case_payload, "destination_id": receipt.destination_id}
    assert live_client.list_cases("processor paused") == [stored]
    with pytest.raises(DestinationClientError, match="duplicate record"):
        live_client.create_case(case_payload)
    assert live_client.list_cases() == [stored]


def wire_reply(status, body):
    response = requests.Response()
    response.status_code = status
    response.headers["Content-Type"] = "application/json"
    response._content = json.dumps(body).encode()
    return response


def wire_error(status, code):
    return wire_reply(status, {"error": {"code": code, "message": "Synthetic test error."}})


@pytest.fixture
def wire(monkeypatch):
    def prepare(replies):
        calls = []
        replies = iter(replies)

        def send(session, request, **kwargs):
            assert not session.trust_env
            assert kwargs["timeout"] == (2, 5)
            assert kwargs["allow_redirects"] is False
            if request.method == "POST":
                assert request.headers["X-API-Key"] == b"fixture-only"
            else:
                assert "X-API-Key" not in request.headers
            calls.append(request.method)
            reply = next(replies)
            if isinstance(reply, Exception):
                raise reply
            return reply

        monkeypatch.setattr(requests.Session, "send", send)
        return DestinationClient("http://127.0.0.1:8000", "fixture-only"), calls

    return prepare


def test_recovers_committed_write_after_lost_response(wire, case_payload):
    client, calls = wire([
        requests.ReadTimeout("fixture-only"),
        wire_reply(200, {**case_payload, "destination_id": 3}),
    ])
    assert client.create_case(case_payload).destination_id == 3
    assert calls == ["POST", "GET"]


def test_retries_once_after_confirmed_absence(wire, case_payload):
    client, calls = wire([
        wire_error(503, "service_unavailable"),
        wire_error(404, "case_not_found"),
        wire_reply(201, {"destination_id": 7, "record_id": case_payload["record_id"]}),
    ])
    assert client.create_case(case_payload).destination_id == 7
    assert calls == ["POST", "GET", "POST"]


def test_final_timeout_remains_uncertain_after_lookup(wire, case_payload):
    client, calls = wire([
        requests.ReadTimeout(), wire_error(404, "case_not_found"),
        requests.ReadTimeout(), wire_error(404, "case_not_found"),
    ])
    with pytest.raises(DestinationClientError, match="uncertain delivery"):
        client.create_case(case_payload)
    assert calls == ["POST", "GET", "POST", "GET"]


@pytest.mark.parametrize("lookup_status", [404, 503])
def test_inconclusive_lookup_prevents_retry(wire, case_payload, lookup_status):
    client, calls = wire([requests.ReadTimeout("fixture-only"), wire_reply(lookup_status, {"bad": True})])
    with pytest.raises(DestinationClientError, match="uncertain delivery") as error:
        client.create_case(case_payload)
    assert "fixture-only" not in str(error.value)
    assert calls == ["POST", "GET"]


def test_lookup_with_different_payload_is_conflict(wire, case_payload):
    client, calls = wire([
        requests.ConnectionError(),
        wire_reply(200, {**case_payload, "destination_id": 1, "problem": "Another synthetic case"}),
    ])
    with pytest.raises(DestinationClientError, match="record conflict"):
        client.create_case(case_payload)
    assert calls == ["POST", "GET"]


@pytest.mark.parametrize("status,code", [(401, "unauthorized"), (409, "duplicate_record"), (422, "invalid_request")])
def test_definitive_write_error_has_no_retry(wire, case_payload, status, code):
    client, calls = wire([wire_error(status, code)])
    with pytest.raises(DestinationClientError) as error:
        client.create_case(case_payload)
    assert error.value.code == code
    assert calls == ["POST"]


def test_invalid_payload_never_sent(wire, case_payload):
    client, calls = wire([])
    with pytest.raises(ValidationError):
        client.create_case({**case_payload, "record_id": 123})
    assert calls == []


def test_invalid_receipt_reconciled_by_lookup(wire, case_payload):
    client, calls = wire([
        wire_reply(201, {"destination_id": "3", "record_id": case_payload["record_id"]}),
        wire_reply(200, {**case_payload, "destination_id": 3}),
    ])
    assert client.create_case(case_payload).destination_id == 3
    assert calls == ["POST", "GET"]
