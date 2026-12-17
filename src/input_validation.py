"""Load and validate local LabFix AI source records."""

import argparse
from datetime import date
import json
from pathlib import Path
import re
import sys
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, ValidationError, field_validator


def require_non_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("Must contain at least one non-whitespace character")
    return value


NonBlankString = Annotated[str, AfterValidator(require_non_blank)]


class InputRecord(BaseModel):
    """One troubleshooting record as defined by Contract A."""

    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)

    record_id: NonBlankString
    source_type: Literal[
        "synthetic_lab_report",
        "simulated_forum_post",
        "manufacturer_documentation",
        "scientific_guidance",
        "community_submission",
    ]
    source_reference: NonBlankString
    text: NonBlankString
    record_date: str | None = None

    @field_validator("record_date")
    @classmethod
    def validate_record_date(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError("Use YYYY-MM-DD for the date")
        try:
            date.fromisoformat(value)
        except ValueError as error:
            raise ValueError("Must be a valid calendar date in YYYY-MM-DD format") from error
        return value


def reject_json_constant(value: str) -> None:
    raise ValueError(f"Malformed JSON: {value} is not a valid JSON value")


def load_input(path: str | Path) -> InputRecord:
    """Read a UTF-8 JSON file and return its validated record."""
    try:
        contents = Path(path).read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise ValueError(f"Input file must be UTF-8 encoded: {path}") from error
    except OSError as error:
        raise ValueError(f"Could not read input file {path}: {error.strerror}") from error

    try:
        data = json.loads(contents, parse_constant=reject_json_constant)
    except json.JSONDecodeError as error:
        raise ValueError(
            f"Malformed JSON at line {error.lineno}, column {error.colno}: {error.msg}"
        ) from error

    if not isinstance(data, dict):
        raise ValueError("Input must be a JSON object containing one record")
    return InputRecord.model_validate(data)


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a LabFix AI JSON input file.")
    parser.add_argument("path", type=Path, help="Path to the UTF-8 JSON file")
    args = parser.parse_args()

    try:
        load_input(args.path)
    except ValidationError as error:
        print("Input validation failed:", file=sys.stderr)
        for issue in error.errors(include_input=False):
            field = ".".join(str(part) for part in issue["loc"])
            print(f"  {field}: {issue['msg']}", file=sys.stderr)
        return 1
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1

    print(f"Valid input: {args.path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
