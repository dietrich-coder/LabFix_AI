"""Run one LabFix case and retain a credential-free audit record."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

from pydantic import ValidationError

from src.destination_client import DestinationClient, DestinationClientError
from src.input_validation import InputRecord, load_input
from src.llm_transform import ExtractionError, build_request, send_request
from src.destination_schema import CasePayload
from src.output_validation import validate_output

EVIDENCE = Path(__file__).resolve().parents[1] / "evidence"


def _save(report):
    EVIDENCE.mkdir(exist_ok=True)
    path = EVIDENCE / f"integration-{uuid4().hex}.json"
    secrets = [os.getenv(name, "").strip() for name in
               ("OPENAI_API_KEY", "LABFIX_DESTINATION_API_KEY")]

    def redact(value):
        if isinstance(value, dict):
            return {k: redact(v) for k, v in value.items()}
        if isinstance(value, list):
            return [redact(v) for v in value]
        if isinstance(value, str):
            for secret in filter(None, secrets):
                value = value.replace(secret, "[redacted]")
        return value

    data = json.dumps(redact(report), ensure_ascii=False, indent=2)
    with path.open("x", encoding="utf-8") as stream:
        stream.write(data + "\n")
    return path


def run(path):
    report = {"started": datetime.now(timezone.utc).isoformat(), "status": "failed"}
    stage = "input"
    try:
        source = load_input(path)
        report["source"] = source.model_dump()
        stage = "configuration"
        request = build_request(source)
        client = DestinationClient.from_env()
        if not os.getenv("LABFIX_DESTINATION_API_KEY", "").strip():
            raise DestinationClientError("missing_write_key")
        stage = "preflight"
        client.health()
        if client.get_case(source.record_id) is not None:
            raise DestinationClientError("duplicate_record", status=409)

        stage = "extraction"
        report["request"] = request
        raw = send_request(request)
        stage = "validation"
        case = validate_output(raw, source)
        report.update(response=raw, payload=case.model_dump())
        stage = "delivery"
        receipt = client.create_case(case)
        report.update(receipt=receipt.model_dump(), status="delivered")
        stage = "verification"
        stored = client.get_case(source.record_id)
        if stored is None or stored.model_dump() != {
            **case.model_dump(), "destination_id": receipt.destination_id
        }:
            raise DestinationClientError("readback_mismatch")
        report.update(stored=stored.model_dump(), status="verified")
    except DestinationClientError as error:
        report["error"] = error.code
    except ExtractionError as error:
        report["error"] = str(error)
    except ValidationError as error:
        fields = set(InputRecord.model_fields) | set(CasePayload.model_fields)
        report["error"] = ", ".join(
            f"{loc[0] if loc and loc[0] in fields else 'record'}: {issue['type']}"
            for issue in error.errors(include_input=False)
            for loc in [issue["loc"]]
        )
    except json.JSONDecodeError:
        report["error"] = f"Malformed JSON in {stage} data"
    except (ValueError, OSError, IndexError):
        report["error"] = f"Invalid {stage} data or unreadable file"
    report["stage"] = stage
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path")
    report = run(parser.parse_args().path)
    print("Status:", report["status"])
    if "receipt" in report:
        print("Destination ID:", report["receipt"]["destination_id"])
    try:
        print("Evidence:", _save(report))
    except OSError:
        print("Evidence could not be saved. Check delivery status before retrying.", file=sys.stderr)
        return 1
    if "error" in report:
        print(report["stage"], report["error"], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
