"""Shared validation for the payloads and responses in Contract C."""

from typing import Annotated, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.input_validation import InputRecord, NonBlankString


SourceType = Literal[*get_args(InputRecord.model_fields["source_type"].annotation)]


class DestinationModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)


class CasePayload(DestinationModel):
    record_id: NonBlankString
    source_type: SourceType
    source_reference: NonBlankString
    record_date: str | None
    review_status: Literal["pending"]
    case_type: Literal["equipment", "experimental", "unclear"]
    equipment_type: NonBlankString | None
    manufacturer: NonBlankString | None
    model: NonBlankString | None
    error_code: NonBlankString | None
    experimental_technique: NonBlankString | None
    problem: NonBlankString | None
    attempted_action: NonBlankString | None
    guidance_action: NonBlankString | None
    outcome: Literal["resolved", "unresolved", "partially_resolved", "not_reported", "guidance_only"]
    root_cause: NonBlankString | None
    suspected_cause: NonBlankString | None
    escalation: NonBlankString | None
    supporting_quote: NonBlankString
    root_cause_quote: NonBlankString | None
    suspected_cause_quote: NonBlankString | None
    guidance_quote: NonBlankString | None

    @field_validator("record_date")
    @classmethod
    def validate_record_date(cls, value: str | None) -> str | None:
        return InputRecord.validate_record_date(value)

    @model_validator(mode="after")
    def validate_consistency(self) -> "CasePayload":
        guidance_source = self.source_type in {"manufacturer_documentation", "scientific_guidance"}
        if guidance_source:
            if self.outcome != "guidance_only" or self.attempted_action is not None:
                raise ValueError("Guidance sources require guidance_only and a null attempted_action")
        elif self.outcome == "guidance_only" or self.guidance_action is not None:
            raise ValueError("Report sources cannot contain official guidance")

        pairs = (
            (self.root_cause, self.root_cause_quote),
            (self.suspected_cause, self.suspected_cause_quote),
            (self.guidance_action, self.guidance_quote),
        )
        if any((value is None) != (quote is None) for value, quote in pairs):
            raise ValueError("Each cause or guidance value must be paired with its quotation")
        return self


DestinationId = Annotated[int, Field(gt=0)]


class StoredCase(CasePayload):
    destination_id: DestinationId


class Receipt(DestinationModel):
    destination_id: DestinationId
    record_id: NonBlankString


class CaseList(DestinationModel):
    cases: list[StoredCase]


class Health(DestinationModel):
    status: Literal["ok"]


class ErrorDetail(DestinationModel):
    code: NonBlankString
    message: NonBlankString


class ErrorResponse(DestinationModel):
    error: ErrorDetail
