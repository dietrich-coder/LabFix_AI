import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.input_validation import load_input


@pytest.mark.parametrize(
    ("filename", "record_id", "source_type", "source_reference"),
    [
        ("input_experiment.json", "EXP-001", "synthetic_lab_report", "synthetic_case_exp_001"),
        ("input_equipment.json", "EQUIP-001", "synthetic_lab_report", "synthetic_case_equip_001"),
        ("input_community.json", "COMM-001", "community_submission", "synthetic_submission_comm_001"),
        ("input_scientific_guidance.json", "GUIDE-001", "scientific_guidance", "synthetic_guidance_fixture_guide_001"),
    ],
)
def test_new_valid_example(filename, record_id, source_type, source_reference):
    examples = Path(__file__).resolve().parents[1] / "examples"
    record = load_input(examples / filename)
    assert record.record_id == record_id
    assert record.source_type == source_type
    assert record.source_reference == source_reference


@pytest.fixture
def record():
    return {
        "record_id": "LAB-001",
        "source_type": "synthetic_lab_report",
        "source_reference": "case_001",
        "text": "  The centrifuge displayed a warning.\n",
        "record_date": "2024-02-29",
    }


def write_input(tmp_path, data):
    path = tmp_path / "input.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_valid_input(tmp_path, record):
    assert load_input(write_input(tmp_path, record)).model_dump() == record


def test_missing_record_id(tmp_path, record):
    del record["record_id"]
    with pytest.raises(ValidationError, match=r"record_id\s+Field required"):
        load_input(write_input(tmp_path, record))


def test_incorrect_text_type(tmp_path, record):
    record["text"] = 12345
    with pytest.raises(ValidationError, match=r"text\s+Input should be a valid string"):
        load_input(write_input(tmp_path, record))


@pytest.mark.parametrize("text", ["", " \t\n"])
def test_empty_text(tmp_path, record, text):
    record["text"] = text
    with pytest.raises(ValidationError, match=r"text\s+.*non-whitespace character"):
        load_input(write_input(tmp_path, record))


def test_invalid_source_type(tmp_path, record):
    record["source_type"] = "live_forum_post"
    with pytest.raises(ValidationError, match=r"source_type\s+Input should be"):
        load_input(write_input(tmp_path, record))


@pytest.mark.parametrize("value", ["2025-02-29", "20241215", "2024-12-15T00:00:00"])
def test_invalid_date(tmp_path, record, value):
    record["record_date"] = value
    with pytest.raises(ValidationError, match=r"record_date\s+.*YYYY-MM-DD"):
        load_input(write_input(tmp_path, record))


def test_missing_optional_date(tmp_path, record):
    del record["record_date"]
    assert load_input(write_input(tmp_path, record)).record_date is None


def test_null_date(tmp_path, record):
    record["record_date"] = None
    assert load_input(write_input(tmp_path, record)).record_date is None


def test_unexpected_field(tmp_path, record):
    record["extra"] = "unexpected"
    with pytest.raises(ValidationError, match=r"extra\s+Extra inputs are not permitted"):
        load_input(write_input(tmp_path, record))


@pytest.mark.parametrize("contents", ['{"text": }', '{"text": NaN}'])
def test_malformed_json(tmp_path, contents):
    path = tmp_path / "input.json"
    path.write_text(contents, encoding="utf-8")
    with pytest.raises(ValueError, match="Malformed JSON"):
        load_input(path)


@pytest.mark.parametrize("data", [[], None, "record", 123])
def test_non_object_input(tmp_path, data):
    with pytest.raises(ValueError, match="Input must be a JSON object"):
        load_input(write_input(tmp_path, data))
