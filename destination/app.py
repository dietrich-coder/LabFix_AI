"""Loopback FastAPI destination backed by a local SQLite file."""

from contextlib import contextmanager
from hmac import compare_digest
import os
from pathlib import Path
import sqlite3

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from src.destination_schema import CaseList, CasePayload, ErrorDetail, ErrorResponse, Health, Receipt, StoredCase


class DestinationError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status = status
        self.detail = ErrorDetail(code=code, message=message)


@contextmanager
def database(path: Path):
    connection = sqlite3.connect(path, timeout=2)
    try:
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS cases (
                    destination_id INTEGER PRIMARY KEY,
                    record_id TEXT NOT NULL UNIQUE COLLATE BINARY,
                    payload TEXT NOT NULL
                )
            """)
            yield connection
    finally:
        connection.close()


def stored_case(row: tuple[int, str]) -> StoredCase:
    destination_id, content = row
    payload = CasePayload.model_validate_json(content)
    return StoredCase(**payload.model_dump(), destination_id=destination_id)


def matches(case: StoredCase, terms: list[str]) -> bool:
    fields = [
        (value or "").casefold()
        for value in (case.error_code, case.equipment_type, case.experimental_technique, case.problem)
    ]
    return all(any(term in field for field in fields) for term in terms)


async def require_empty_body(request: Request) -> None:
    if await request.body():
        raise DestinationError(422, "invalid_request", "Read requests do not accept a body.")


def create_app(database_path: str | Path = "labfix.sqlite3", *, api_key: str | None = None) -> FastAPI:
    path = Path(database_path)
    service = FastAPI(title="LabFix destination", redirect_slashes=False)

    def configured_key() -> str:
        key = api_key if api_key is not None else os.getenv("LABFIX_DESTINATION_API_KEY", "")
        if not key.strip():
            raise DestinationError(503, "service_unavailable", "Write authentication is unavailable.")
        return key

    @service.exception_handler(DestinationError)
    async def contract_error(_request: Request, error: DestinationError) -> JSONResponse:
        return JSONResponse(ErrorResponse(error=error.detail).model_dump(), status_code=error.status)

    @service.exception_handler(sqlite3.OperationalError)
    async def database_error(request: Request, _error: sqlite3.OperationalError) -> JSONResponse:
        return await contract_error(
            request, DestinationError(503, "service_unavailable", "The database is unavailable.")
        )

    @service.exception_handler(Exception)
    async def unexpected_error(request: Request, _error: Exception) -> JSONResponse:
        return await contract_error(
            request, DestinationError(500, "internal_error", "An unexpected service failure occurred.")
        )

    @service.get("/health", response_model=Health, dependencies=[Depends(require_empty_body)])
    def health(request: Request) -> Health:
        if request.query_params:
            raise DestinationError(422, "invalid_request", "Health does not accept query parameters.")
        configured_key()
        with database(path) as connection:
            connection.execute("SELECT destination_id FROM cases LIMIT 1").fetchone()
        return Health(status="ok")

    def insert_case(payload: CasePayload) -> Receipt:
        with database(path) as connection:
            cursor = connection.execute(
                """INSERT INTO cases (record_id, payload) VALUES (?, ?)
                   ON CONFLICT(record_id) DO NOTHING""",
                (payload.record_id, payload.model_dump_json()),
            )
            if cursor.rowcount == 0:
                raise DestinationError(409, "duplicate_record", "The original record ID already exists.")
            return Receipt(destination_id=cursor.lastrowid, record_id=payload.record_id)

    @service.post("/cases", response_model=Receipt, status_code=201)
    async def create_case(request: Request) -> Receipt:
        key = configured_key()
        supplied = request.headers.getlist("x-api-key")
        if len(supplied) != 1 or not compare_digest(supplied[0].encode("latin-1"), key.encode("utf-8")):
            raise DestinationError(401, "unauthorized", "A valid write key is required.")
        media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if media_type != "application/json":
            raise DestinationError(415, "unsupported_media_type", "Use application/json for writes.")
        if request.query_params:
            raise DestinationError(422, "invalid_request", "Writes do not accept query parameters.")
        try:
            payload = CasePayload.model_validate_json(await request.body())
        except ValidationError:
            raise DestinationError(422, "invalid_request", "The write payload does not satisfy Contract C.") from None
        return await run_in_threadpool(insert_case, payload)

    @service.get("/cases", response_model=CaseList, dependencies=[Depends(require_empty_body)])
    def list_cases(request: Request) -> CaseList:
        params = request.query_params.multi_items()
        terms = []
        if params:
            if len(params) != 1 or params[0][0] != "q" or not params[0][1].strip():
                raise DestinationError(422, "invalid_request", "Supply one non-blank q parameter.")
            terms = params[0][1].casefold().split()
        with database(path) as connection:
            rows = connection.execute("SELECT destination_id, payload FROM cases ORDER BY destination_id").fetchall()
        cases = (stored_case(row) for row in rows)
        return CaseList(cases=[case for case in cases if matches(case, terms)])

    @service.get("/cases/{record_id:path}", response_model=StoredCase, dependencies=[Depends(require_empty_body)])
    def get_case(record_id: str, request: Request) -> StoredCase:
        if not record_id.strip() or request.query_params:
            raise DestinationError(422, "invalid_request", "Supply a non-blank record ID and no query parameters.")
        with database(path) as connection:
            row = connection.execute(
                "SELECT destination_id, payload FROM cases WHERE record_id = ?", (record_id,)
            ).fetchone()
        if row is None:
            raise DestinationError(404, "case_not_found", "The original record ID was not found.")
        return stored_case(row)

    return service


load_dotenv()
app = create_app()
