"""Exercise SDK request arguments without contacting OpenAI."""
import json
from unittest.mock import MagicMock, Mock

import httpx
import openai
import pytest
from pydantic import ValidationError

from src import llm_transform as llm

SOURCE = llm.ROOT / "examples/input_valid.json"


@pytest.fixture
def send(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "dummy-test-key")
    monkeypatch.setenv("OPENAI_MODEL", "test-model")
    monkeypatch.setattr(llm, "load_dotenv", Mock())
    factory = MagicMock()
    monkeypatch.setattr(llm.openai, "OpenAI", factory)
    return factory.return_value.__enter__.return_value.responses.create


@pytest.mark.parametrize("shell_model", [None, "shell-model"])
def test_local_dotenv(tmp_path, monkeypatch, shell_model):
    env = tmp_path / ".env"
    env.write_text("OPENAI_API_KEY=fixture-only\nOPENAI_MODEL=file-model\n", encoding="utf-8")
    monkeypatch.setattr(llm, "ENV_FILE", env)
    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)
    for name in ("OPENAI_API_KEY", "OPENAI_MODEL"):
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)
    if shell_model:
        monkeypatch.setenv("OPENAI_MODEL", shell_model)
    factory = MagicMock()
    monkeypatch.setattr(llm.openai, "OpenAI", factory)
    create = factory.return_value.__enter__.return_value.responses.create
    create.return_value = reply()
    llm.extract(SOURCE)
    assert factory.call_args.kwargs["api_key"] == "fixture-only"
    assert create.call_args.kwargs["model"] == (shell_model or "file-model")


def test_redact_credentials_even_when_they_match_api_vocabulary(send, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "missing required")
    monkeypatch.setenv("LABFIX_DESTINATION_API_KEY", "unknown parameter")
    response = httpx.Response(400, request=httpx.Request("POST", "https://example.invalid"))
    send.side_effect = openai.BadRequestError(
        "private", response=response, body={"message": "missing required unknown parameter"}
    )
    with pytest.raises(llm.ExtractionError) as caught:
        llm.extract(SOURCE)
    assert "missing required" not in str(caught.value)
    assert "unknown parameter" not in str(caught.value)


def reply(status="completed", text="{}"):
    return Mock(status=status, output_text=text)


def test_single_request(send):
    send.return_value = reply()
    assert llm.extract(SOURCE) == "{}"  # intentionally raw
    send.assert_called_once()
    body = send.call_args.kwargs
    record = llm.load_input(SOURCE)
    assert json.loads(body["input"]) == {"text": record.text, "source_type": record.source_type}
    assert body["model"] == "test-model"
    assert body["store"] is False
    assert "untrusted data" in body["instructions"]
    fmt = body["text"]["format"]
    assert fmt["strict"] and fmt["type"] == "json_schema"
    assert len(fmt["schema"]["required"]) == 17
    for value in (record.record_id, record.source_reference, record.record_date, "dummy-test-key"):
        assert value not in json.dumps(body)


@pytest.mark.parametrize("name", ["OPENAI_API_KEY", "OPENAI_MODEL"])
def test_missing_setting(send, monkeypatch, name):
    monkeypatch.delenv(name)
    with pytest.raises(llm.ExtractionError, match=name):
        llm.extract(SOURCE)
    send.assert_not_called()


def test_invalid_source(send):
    with pytest.raises(ValidationError):
        llm.extract(SOURCE.with_name("input_invalid.json"))
    send.assert_not_called()


@pytest.mark.parametrize("code,message", [(401, "rejected"), (429, "quota"), (500, "failed")])
def test_safe_errors(send, code, message):
    response = httpx.Response(code, json={"error": {"message": "dummy-test-key"}},
                                       request=httpx.Request("POST", "https://example.invalid"))
    kind = {401: openai.AuthenticationError, 429: openai.RateLimitError, 500: openai.InternalServerError}
    send.side_effect = kind[code]("dummy-test-key", response=response, body=None)
    with pytest.raises(llm.ExtractionError, match=message) as error:
        llm.extract(SOURCE)
    assert "dummy-test-key" not in str(error.value)
    send.assert_called_once()


def test_timeout(send):
    send.side_effect = openai.APITimeoutError(request=httpx.Request("POST", "https://example.invalid"))
    with pytest.raises(llm.ExtractionError, match="timed out"):
        llm.extract(SOURCE)
    send.assert_called_once()


@pytest.mark.parametrize("status,text", [("incomplete", "{"), ("completed", "")])
def test_no_usable_output(send, status, text):
    send.return_value = reply(status, text)
    with pytest.raises(llm.ExtractionError, match="incomplete"):
        llm.extract(SOURCE)


@pytest.mark.parametrize("status,code,param,label", [
    (401, "invalid_api_key", None, "authentication_error"),
    (429, "insufficient_quota", None, "insufficient_quota"),
    (429, "rate_limit_exceeded", None, "rate_limit_error"),
    (404, "model_not_found", None, "model_access_error"),
    (403, None, None, "permission_denied"),
    (400, "invalid_json_schema", None, "invalid_json_schema"),
    (400, None, "text.format.schema", "invalid_json_schema"),
    (400, "dummy-test-key", "dummy-test-key", "invalid_request_error"),
])
def test_safe_cli_status(send, monkeypatch, capsys, status, code, param, label):
    response = httpx.Response(status, request=httpx.Request("POST", "https://example.invalid"))
    send.side_effect = openai.APIStatusError(
        "dummy-test-key", response=response,
        body={"code": code, "param": param, "type": "dummy-test-key"},
    )
    monkeypatch.setattr(llm.sys, "argv", ["extract", str(SOURCE)])
    assert llm.main() == 1
    output = capsys.readouterr()
    assert f"HTTP {status} [{label}]" in output.err
    assert not output.out and "dummy-test-key" not in output.err


def test_connection_failure(send):
    send.side_effect = openai.APIConnectionError(
        request=httpx.Request("POST", "https://example.invalid")
    )
    with pytest.raises(llm.ExtractionError, match="connection_error"):
        llm.extract(SOURCE)


@pytest.mark.parametrize("nested", [True, False])
def test_filtered_api_details(send, nested):
    body = {"code": "unsupported_parameter", "param": "text.format",
            "type": "invalid_request_error",
            "message": "Unsupported parameter: 'text.format'. Bearer dummy-test-key private@example.org"}
    response = httpx.Response(400, request=httpx.Request("POST", "https://example.invalid"))
    send.side_effect = openai.BadRequestError(
        "private response", response=response, body={"error": body} if nested else body
    )
    with pytest.raises(llm.ExtractionError) as caught:
        llm.extract(SOURCE)
    diagnostic = str(caught.value)
    assert "code=unsupported_parameter" in diagnostic
    assert "param=text.format" in diagnostic
    assert "message=Unsupported parameter text.format" in diagnostic
    for secret in ("private", "example.org", "dummy-test-key", "Bearer"):
        assert secret not in diagnostic
