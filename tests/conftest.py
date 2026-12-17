import os
import socket
from threading import Thread
import time

import openai
import pytest
import uvicorn

# The destination loads dotenv at import time. Keep local secrets out of pytest.
os.environ["PYTHON_DOTENV_DISABLED"] = "1"

from destination.app import create_app
from src.destination_client import DestinationClient


@pytest.fixture(autouse=True)
def offline_openai(monkeypatch):
    def unexpected_client(*args, **kwargs):
        pytest.fail("Use a fake OpenAI client in automated tests")

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(openai, "OpenAI", unexpected_client)


@pytest.fixture
def case_payload():
    return {
        "record_id": "TEST-EQUIP-001",
        "source_type": "synthetic_lab_report",
        "source_reference": "synthetic_test_case_001",
        "record_date": "2024-02-29",
        "review_status": "pending",
        "case_type": "equipment",
        "equipment_type": "Tissue processor",
        "manufacturer": None,
        "model": None,
        "error_code": None,
        "experimental_technique": None,
        "problem": "Run paused during a synthetic test",
        "attempted_action": None,
        "guidance_action": None,
        "outcome": "not_reported",
        "root_cause": None,
        "suspected_cause": None,
        "escalation": None,
        "supporting_quote": "The run paused during a synthetic test.",
        "root_cause_quote": None,
        "suspected_cause_quote": None,
        "guidance_quote": None,
    }


@pytest.fixture
def live_client(tmp_path):
    app = create_app(tmp_path / "http.sqlite3", api_key="fixture-only")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 5
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert server.started
            yield DestinationClient(f"http://127.0.0.1:{port}", "fixture-only")
        finally:
            server.should_exit = True
            thread.join(timeout=5)
            assert not thread.is_alive()
