"""Offline Contract B checks using synthetic and hand-written examples."""
import json
from pathlib import Path

import pytest

from src.input_validation import InputRecord, load_input
from src.output_validation import validate_output

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def source():
    return load_input(ROOT / "examples/input_equipment.json")


@pytest.fixture
def output(case_payload):
    data = {k: v for k, v in case_payload.items()
            if k not in InputRecord.model_fields and k != "review_status"}
    data.update(problem="Warning", supporting_quote="paused and displayed a warning.")
    return data


@pytest.mark.parametrize("name", ["equipment", "experiment"])
def test_contract_responses(name):
    record = load_input(ROOT / f"examples/input_{name}.json")
    contract = (ROOT / "contracts.md").read_text(encoding="utf-8")
    raw = contract.split(f"case {record.record_id}\n", 1)[1].split("```json")[1].split("```")[0]
    case = validate_output(raw, record)
    assert case.model_dump() == {**json.loads(raw), **record.model_dump(exclude={"text"}),
                                 "review_status": "pending"}


@pytest.mark.parametrize("raw", ['{"broken":', "[]", "null", "{} {}", '{"a":1,"a":2}', "NaN"])
def test_bad_json_or_shape(raw, source):
    with pytest.raises(ValueError):
        validate_output(raw, source)


def test_every_key_required(output, source):
    for field in output:
        with pytest.raises(ValueError, match=field):
            validate_output(json.dumps({k: v for k, v in output.items() if k != field}), source)


@pytest.mark.parametrize("field", ["record_id", "source_type", "record_date", "source_reference",
                                   "review_status", "destination_id", "text", "extra"])
def test_no_extra_fields(field, output, source):
    with pytest.raises(ValueError):
        validate_output(json.dumps({**output, field: "injected"}), source)


@pytest.mark.parametrize("changes", [
    {"problem": 4}, {"model": " "}, {"case_type": "device"}, {"outcome": "fixed"},
    {"outcome": "guidance_only"}, {"supporting_quote": None},
    {"supporting_quote": "Paused and displayed a warning."},
    {"root_cause": "unknown"}, {"suspected_cause_quote": "warning"},
    {"root_cause": "fault", "root_cause_quote": "invented"},
    {"suspected_cause": "fault", "suspected_cause_quote": "invented"},
    {"guidance_action": "contact support", "guidance_quote": "support"},
])
def test_invalid_fields(changes, source, output):
    with pytest.raises(ValueError):
        validate_output(json.dumps({**output, **changes}), source)


@pytest.mark.parametrize("field", ["manufacturer", "model", "error_code", "experimental_technique"])
def test_explicit_mentions(field, source, output):
    record = source.model_copy(update={"text": source.text + " Example X.12", "record_date": "2024-02-29"})
    output[field] = "X.12"
    assert validate_output(json.dumps(output), record).record_date == "2024-02-29"
    for invalid in ("X.1", "Xa12"):
        with pytest.raises(ValueError, match=field):
            validate_output(json.dumps({**output, field: invalid}), record)


@pytest.mark.parametrize("kind", ["scientific_guidance", "manufacturer_documentation"])
def test_synthetic_guidance(kind, source, output):
    record = source.model_copy(update={"source_type": kind, "text": "Synthetic fixture. Record the warning."})
    output.update(outcome="guidance_only", problem=None, equipment_type=None,
                  supporting_quote="Record the warning.", guidance_action="Record the warning",
                  guidance_quote="Record the warning.")
    assert validate_output(json.dumps(output), record).source_type == kind
    for changes in ({"attempted_action": "Recorded"}, {"outcome": "resolved"},
                    {"guidance_quote": None}, {"guidance_quote": "Missing"}):
        with pytest.raises(ValueError):
            validate_output(json.dumps({**output, **changes}), record)
