"""Request one raw extraction. No output validation or destination delivery."""
import argparse
import json
import os
import re
from pathlib import Path
import sys

from dotenv import load_dotenv
import openai
from pydantic import ValidationError

from src.input_validation import InputRecord, load_input

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env"


class ExtractionError(Exception):
    """Safe diagnostic for the command line."""


def _diagnostics(error, schema):
    """Keep only known API vocabulary. Never print raw exceptions or bodies."""
    body = error.body if isinstance(error.body, dict) else {}
    if isinstance(body.get("error"), dict):
        body = body["error"]
    words = set("""
        invalid_request_error invalid_json_schema invalid_schema unsupported_parameter
        unsupported_value unknown_parameter missing_required_parameter invalid_value
        invalid_type model_not_found insufficient_quota rate_limit_exceeded invalid_api_key
        context_length_exceeded server_error invalid_parameter invalid_prompt
        input instructions model store text text.format text.format.schema text.format.type
        text.format.name text.format.strict response_format response_format.json_schema.schema
        json_schema labfix format name type strict schema properties required additionalProperties
        anyOf enum string object null true false array pattern minLength maxLength
        temperature top_p max_tokens max_output_tokens reasoning reasoning.effort
        a an the for in of to on with or and this is are be must not only does
        invalid unsupported unknown parameter value supported supports support allowed
        permitted missing expected received got context response request include every
        key supplied extra set default provided available use instead requires
    """.split()) | set(schema["properties"])
    allowed = {word.lower() for word in words}
    parts = []
    for field in ("type", "code", "param", "message"):
        value = body.get(field) or getattr(error, field, None)
        if field == "message" and not body.get(field):
            continue  # SDK exception messages may contain a serialized response.
        if not isinstance(value, str) or not value:
            continue
        for variable in ("OPENAI_API_KEY", "LABFIX_DESTINATION_API_KEY"):
            secret = os.getenv(variable, "").strip()
            if secret:
                value = value.replace(secret, "[redacted]")
        tokens = re.findall(r"[\w.-]+", value[:600])
        safe = [t.rstrip(".") if t.rstrip(".").lower() in allowed else "[redacted]"
                for t in tokens]
        parts.append(f"{field}=" + (" ".join(safe) or "[redacted]"))
    return " | ".join(parts)


def _status_error(error: openai.APIStatusError, schema) -> ExtractionError:
    status = error.status_code
    tags = (error.code, error.type)
    if status == 401:
        detail = "authentication_error] OpenAI rejected the API key."
    elif "insufficient_quota" in tags or "billing_hard_limit_reached" in tags:
        detail = "insufficient_quota] Check project billing and available credits."
    elif "model_not_found" in tags or error.param == "model" or status == 404:
        detail = "model_access_error] Check OPENAI_MODEL and project model access."
    elif status == 403:
        detail = "permission_denied] Check project, key and model permissions."
    elif status == 429:
        detail = "rate_limit_error] Check request limits and quota before retrying."
    elif status in (400, 422):
        if ("invalid_json_schema" in tags or "invalid_schema" in tags
                or error.param in ("text.format.schema", "response_format.json_schema.schema")
                or "invalid schema" in str(error).lower()):
            detail = "invalid_json_schema] OpenAI rejected the Structured Outputs schema."
        else:
            detail = "invalid_request_error] Check request parameters and model support."
    elif status >= 500:
        detail = "server_error] OpenAI request failed on the server."
    else:
        detail = "api_error] OpenAI request failed."
    diagnostics = _diagnostics(error, schema)
    return ExtractionError(f"OpenAI HTTP {status} [{detail}" +
                           (f"\n{diagnostics}" if diagnostics else ""))


def extract(path: str | Path) -> str:
    return send_request(build_request(load_input(path)))


def build_request(record: InputRecord) -> dict:
    load_dotenv(ENV_FILE, override=False)
    model = os.getenv("OPENAI_MODEL", "").strip()
    if not model or model == "your_openai_model":
        raise ExtractionError("Set OPENAI_MODEL to a Structured Outputs model.")

    prompt = (ROOT / "prompts/extraction_prompt.md").read_text(encoding="utf-8")
    instructions, block = prompt.split("## Output schema")
    schema = json.loads(block.split("```json")[1].split("```")[0])
    return {
        "model": model,
        "instructions": instructions.strip(),
        "input": record.model_dump_json(include={"source_type", "text"}),
        "text": {"format": {"type": "json_schema", "name": "labfix",
                            "strict": True, "schema": schema}},
        "store": False,
    }


def send_request(request: dict) -> str:
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key or key == "your_openai_api_key":
        raise ExtractionError("Set OPENAI_API_KEY before running extraction.")
    try:
        with openai.OpenAI(api_key=key, base_url="https://api.openai.com/v1",
                           timeout=30.0, max_retries=0) as client:
            response = client.responses.create(**request)
    except openai.APITimeoutError:
        raise ExtractionError("[timeout] OpenAI request timed out. No retry attempted.") from None
    except openai.APIStatusError as error:
        raise _status_error(error, request["text"]["format"]["schema"]) from None
    except openai.APIConnectionError:
        raise ExtractionError("[connection_error] Could not connect to OpenAI. Check network or proxy.") from None
    except openai.OpenAIError:
        raise ExtractionError("[sdk_error] OpenAI request failed. Check SDK configuration.") from None

    if response.status != "completed" or not (response.output_text or "").strip():
        raise ExtractionError("OpenAI returned incomplete, refused or empty output.")
    return response.output_text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path")
    args = parser.parse_args()
    try:
        output = extract(args.path)
    except ValidationError as error:
        for issue in error.errors(include_input=False):
            print(*issue["loc"], issue["msg"], file=sys.stderr)
        return 1
    except ExtractionError as error:
        print(error, file=sys.stderr)
        return 1
    except (ValueError, OSError, IndexError):
        print("Check the source file and extraction prompt format.", file=sys.stderr)
        return 1
    print("Unvalidated OpenAI output. No delivery performed.", file=sys.stderr)
    print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
