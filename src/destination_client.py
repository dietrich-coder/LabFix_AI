"""HTTP client for the LabFix case destination."""

import os
from typing import TypeVar
from urllib.parse import quote, urlsplit

from dotenv import load_dotenv
from pydantic import ValidationError
import requests

from src.destination_schema import (
    CaseList, CasePayload, DestinationModel, ErrorResponse, Health, Receipt, StoredCase,
)


ResponseModel = TypeVar("ResponseModel", bound=DestinationModel)

ERROR_CODES = {
    401: "unauthorized",
    404: "case_not_found",
    409: "duplicate_record",
    415: "unsupported_media_type",
    422: "invalid_request",
    500: "internal_error",
    503: "service_unavailable",
}


class DestinationClientError(Exception):
    """Sanitized destination failure suitable for reporting to the caller."""

    def __init__(self, code: str, *, status: int | None = None):
        self.code = code
        self.status = status
        label = code.replace("_", " ")
        super().__init__(f"Destination {label}" if status is None else f"Destination {label} (HTTP {status})")


class DestinationClient:
    """Send validated case payloads and reconcile uncertain writes by original ID."""

    def __init__(self, base_url: str, api_key: str = ""):
        parsed = urlsplit(base_url)
        if (
            parsed.scheme != "http"
            or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("The destination URL must be a loopback HTTP origin")
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key

    @classmethod
    def from_env(cls) -> "DestinationClient":
        load_dotenv()
        return cls(
            os.getenv("LABFIX_DESTINATION_URL", "http://127.0.0.1:8000"),
            os.getenv("LABFIX_DESTINATION_API_KEY", ""),
        )

    def _request(
        self,
        method: str,
        path: str,
        status: int,
        schema: type[ResponseModel],
        **kwargs,
    ) -> ResponseModel:
        try:
            with requests.Session() as session:
                session.trust_env = False
                request = requests.Request(method, self._base_url + path, **kwargs)
                prepared = session.prepare_request(request)
                # Preserve a URL-encoded ID even if requests normalizes an encoded dot segment.
                if path.endswith(("/%2E", "/%2E%2E")):
                    prepared.url = self._base_url + path
                response = session.send(prepared, timeout=(2, 5), allow_redirects=False)
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError,
                requests.exceptions.ChunkedEncodingError, requests.exceptions.ContentDecodingError):
            raise DestinationClientError("transport_failure") from None
        except requests.exceptions.RequestException:
            raise DestinationClientError("request_failed") from None

        response_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if response_type == "application/json":
            try:
                if response.status_code == status:
                    return schema.model_validate_json(response.content)
                error = ErrorResponse.model_validate_json(response.content)
            except ValidationError:
                pass
            else:
                if ERROR_CODES.get(response.status_code) == error.error.code:
                    raise DestinationClientError(error.error.code, status=response.status_code)
        raise DestinationClientError("invalid_response", status=response.status_code)

    def health(self) -> Health:
        return self._request("GET", "/health", 200, Health)

    def list_cases(self, q: str | None = None) -> list[StoredCase]:
        params = {"q": q} if q is not None else None
        return self._request("GET", "/cases", 200, CaseList, params=params).cases

    def get_case(self, record_id: str) -> StoredCase | None:
        if not record_id.strip():
            raise ValueError("Supply a non-blank record ID")
        encoded_id = quote(record_id, safe="")
        if record_id in {".", ".."}:
            encoded_id = "%2E" * len(record_id)
        try:
            case = self._request("GET", f"/cases/{encoded_id}", 200, StoredCase)
        except DestinationClientError as error:
            if error.code == "case_not_found":
                return None
            raise
        if case.record_id != record_id:
            raise DestinationClientError("invalid_response", status=200)
        return case

    def _write(self, payload: CasePayload) -> Receipt:
        receipt = self._request(
            "POST", "/cases", 201, Receipt,
            headers={"X-API-Key": self._api_key.encode("utf-8")}, json=payload.model_dump(mode="json"),
        )
        if receipt.record_id != payload.record_id:
            raise DestinationClientError("invalid_response", status=201)
        return receipt

    def _reconcile(self, payload: CasePayload) -> Receipt | None:
        try:
            case = self.get_case(payload.record_id)
        except DestinationClientError:
            raise DestinationClientError("uncertain_delivery") from None
        if case is None:
            return None
        if case.model_dump(exclude={"destination_id"}) != payload.model_dump():
            raise DestinationClientError("record_conflict", status=409)
        return Receipt(destination_id=case.destination_id, record_id=case.record_id)

    def create_case(self, data: CasePayload | dict) -> Receipt:
        """Require a matching receipt or reconcile a potentially committed write."""
        payload = CasePayload.model_validate(
            data.model_dump() if isinstance(data, CasePayload) else data
        )
        if not self._api_key.strip():
            raise DestinationClientError("missing_write_key")
        for attempt in range(2):
            try:
                return self._write(payload)
            except DestinationClientError as error:
                temporary = error.code == "transport_failure" or error.status in {500, 503}
                invalid_success = error.code == "invalid_response" and (
                    error.status is not None and 200 <= error.status < 300
                )
                if not (temporary or invalid_success):
                    raise
                receipt = self._reconcile(payload)
                if receipt is not None:
                    return receipt
                if attempt == 1 or not temporary:
                    raise DestinationClientError("uncertain_delivery") from None
        raise AssertionError("Write attempts exhausted without a result")
