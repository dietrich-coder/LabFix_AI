"""Validate raw Contract B output against a validated source, entirely offline."""
import json
import re

from src.destination_schema import CasePayload
from src.input_validation import InputRecord, reject_json_constant


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field in extraction")
        result[key] = value
    return result


def validate_output(raw: str, source: InputRecord) -> CasePayload:
    """Return a pending case only after schema and source checks succeed."""
    if not isinstance(raw, str):
        raise ValueError("Expected JSON text")
    data = json.loads(raw, parse_constant=reject_json_constant, object_pairs_hook=_unique_object)
    if not isinstance(data, dict):
        raise ValueError("Expected one JSON object")

    metadata = source.model_dump(exclude={"text"})
    metadata["review_status"] = "pending"
    if data.keys() & metadata.keys():
        raise ValueError("Extraction contains Python-controlled metadata")

    # Reuse strict fields, source/outcome rules and paired quote checks.
    case = CasePayload.model_validate({**data, **metadata})
    for field in ("supporting_quote", "root_cause_quote", "suspected_cause_quote", "guidance_quote"):
        quote = getattr(case, field)
        if quote is not None and quote not in source.text:
            raise ValueError(f"{field} must be an exact excerpt from the source")

    for field in ("manufacturer", "model", "error_code", "experimental_technique"):
        value = getattr(case, field)
        if value is not None and not re.search(r"(?<!\w)" + re.escape(value) + r"(?!\w)", source.text):
            raise ValueError(f"{field} must be explicitly mentioned in the source")
    return case
