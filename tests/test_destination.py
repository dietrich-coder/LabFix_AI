from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
import pytest

from destination.app import create_app


TEST_HEADERS = {"X-API-Key": "fixture-only"}


@pytest.fixture
def service(tmp_path):
    with TestClient(create_app(tmp_path / "destination.sqlite3", api_key="fixture-only")) as client:
        yield client


def assert_error(response, status, code):
    assert response.status_code == status
    assert set(response.json()) == {"error"}
    assert set(response.json()["error"]) == {"code", "message"}
    assert response.json()["error"]["code"] == code
    assert response.json()["error"]["message"].strip()


def test_store_retrieve_and_search(service, case_payload):
    assert service.get("/health").json() == {"status": "ok"}
    receipt = service.post("/cases", headers=TEST_HEADERS, json=case_payload)
    assert receipt.status_code == 201
    assert receipt.json() == {"destination_id": 1, "record_id": case_payload["record_id"]}
    equipment = {"destination_id": 1, **case_payload}
    assert service.get(f"/cases/{case_payload['record_id']}").json() == equipment
    assert_error(service.get("/cases/test-equip-001"), 404, "case_not_found")

    experiment = {
        **case_payload,
        "record_id": "TEST-EXP-001",
        "case_type": "experimental",
        "equipment_type": None,
        "experimental_technique": "Western blotting",
        "problem": "Missing bands in a synthetic test",
        "source_reference": "synthetic_test_case_002",
        "outcome": "unresolved",
        "supporting_quote": "The bands were still missing.",
    }
    assert service.post("/cases", headers=TEST_HEADERS, json=experiment).status_code == 201
    experiment = {"destination_id": 2, **experiment}
    assert service.get("/cases").json() == {"cases": [equipment, experiment]}
    assert service.get("/cases", params={"q": "PROCESSOR paused"}).json() == {"cases": [equipment]}
    assert service.get("/cases", params={"q": "Western Missing"}).json() == {"cases": [experiment]}
    assert service.get("/cases", params={"q": "%"}).json() == {"cases": []}


def test_duplicate_writes_preserve_original_under_concurrency(service, case_payload):
    def post(_):
        return service.post("/cases", headers=TEST_HEADERS, json=case_payload)

    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(post, range(4)))
    assert sorted(response.status_code for response in responses) == [201, 409, 409, 409]
    duplicate = service.post(
        "/cases", headers=TEST_HEADERS, json={**case_payload, "problem": "Different problem"}
    )
    assert_error(duplicate, 409, "duplicate_record")
    assert service.get("/cases").json() == {"cases": [{"destination_id": 1, **case_payload}]}


@pytest.mark.parametrize("key", [None, "wrong-fixture-key"])
def test_unauthorized_writes(service, case_payload, key):
    headers = {"X-API-Key": key} if key is not None else {}
    response = service.post("/cases", headers=headers, json=case_payload)
    assert_error(response, 401, "unauthorized")
    assert "wrong-fixture-key" not in response.text
    assert service.get("/cases").json() == {"cases": []}


@pytest.mark.parametrize(
    "changes",
    [
        {"record_date": "2025-02-29"},
        {"record_id": 1},
        {"record_id": " "},
        {"supporting_quote": " "},
        {"review_status": "approved"},
        {"source_type": "other"},
        {"outcome": "guidance_only"},
        {"source_type": "scientific_guidance", "outcome": "resolved"},
        {"source_type": "manufacturer_documentation", "outcome": "guidance_only", "attempted_action": "example"},
        {"root_cause": "Example cause"},
        {"suspected_cause_quote": "Example quote"},
        {"guidance_quote": "Example quote"},
        {"unexpected": "extra"},
    ],
)
def test_rejects_invalid_payloads(service, case_payload, changes):
    response = service.post("/cases", headers=TEST_HEADERS, json={**case_payload, **changes})
    assert_error(response, 422, "invalid_request")
    assert service.get("/cases").json() == {"cases": []}


def test_rejects_missing_fields_and_bad_json(service, case_payload):
    del case_payload["record_date"]
    assert_error(service.post("/cases", headers=TEST_HEADERS, json=case_payload), 422, "invalid_request")
    assert_error(
        service.post("/cases", headers={**TEST_HEADERS, "Content-Type": "application/json"}, content="{"),
        422, "invalid_request",
    )
    assert_error(service.post("/cases", headers=TEST_HEADERS, content="bad"), 415, "unsupported_media_type")
    assert service.get("/cases").json() == {"cases": []}


def test_accepts_attributed_guidance(service, case_payload):
    guidance = {
        **case_payload,
        "source_type": "scientific_guidance",
        "outcome": "guidance_only",
        "guidance_action": "Record the observation",
        "guidance_quote": "Record the observation.",
        "supporting_quote": "Record the observation.",
    }
    assert service.post("/cases", headers=TEST_HEADERS, json=guidance).status_code == 201


@pytest.mark.parametrize("path", ["/health?q=one", "/cases?q=+", "/cases?q=a&q=b", "/cases/%20"])
def test_rejects_invalid_read_parameters(service, path):
    assert_error(service.get(path), 422, "invalid_request")


def test_unavailable_database_or_key(tmp_path, case_payload):
    with TestClient(create_app(tmp_path / "missing" / "db.sqlite3", api_key="fixture-only")) as service:
        assert_error(service.get("/health"), 503, "service_unavailable")
    with TestClient(create_app(tmp_path / "db.sqlite3", api_key="")) as service:
        assert_error(service.get("/health"), 503, "service_unavailable")
        assert_error(service.post("/cases", headers=TEST_HEADERS, json=case_payload), 503, "service_unavailable")


def test_records_persist_across_service_instances(tmp_path, case_payload):
    path = tmp_path / "persist.sqlite3"
    with TestClient(create_app(path, api_key="fixture-only")) as service:
        assert service.post("/cases", headers=TEST_HEADERS, json=case_payload).status_code == 201
    with TestClient(create_app(path, api_key="fixture-only")) as service:
        assert service.get("/cases").json() == {"cases": [{"destination_id": 1, **case_payload}]}
