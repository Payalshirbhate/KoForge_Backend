from datetime import datetime
import re
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.schemas.job import JobMinimalResponse


ApplicationStatusLiteral = Literal[
    "applied",
    "under_review",
    "shortlisted",
    "on_hold",
    "selected",
    "rejected",
]


class ApplicationCreatePayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    job: int = Field(gt=0)
    candidate_name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    phone: str = Field(min_length=7, max_length=20)
    total_experience: float = Field(ge=0, le=60, allow_inf_nan=False)
    current_company: str = Field(default="", max_length=150)
    portfolio_url: str = Field(default="", max_length=500)
    cover_note: str = Field(default="", max_length=500)
    consent: bool

    @field_validator("candidate_name")
    @classmethod
    def validate_candidate_name(cls, value: str) -> str:
        if not any(ch.isalpha() for ch in value):
            raise ValueError("Please enter a valid full name.")
        return value

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        cleaned = re.sub(r"[\s\-\(\)]", "", value or "")
        if not re.match(r"^\+?[0-9]{7,15}$", cleaned):
            raise ValueError("Enter a valid phone number (7 to 15 digits).")
        return value

    @field_validator("portfolio_url")
    @classmethod
    def validate_portfolio_url(cls, value: str) -> str:
        if not value:
            return ""
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError(
                "Enter a valid LinkedIn or portfolio URL starting with http:// or https://."
            )
        return value

    @field_validator("consent")
    @classmethod
    def validate_consent(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Consent to store recruitment data is required.")
        return value


class ApplicationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: int
    job: int = Field(validation_alias="job_id")
    candidate_name: str
    email: str
    phone: str
    total_experience: float | None = None
    current_company: str
    portfolio_url: str
    cover_note: str
    consent: bool
    resume: str
    tracking_id: str | None = None
    status: str
    created_at: datetime


class StatusHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: str
    candidate_note: str
    changed_at: datetime


class HRStatusHistoryResponse(StatusHistoryResponse):
    internal_note: str
    changed_by_id: int | None = None


class HRApplicationDetailResponse(ApplicationResponse):
    status_history: list[HRStatusHistoryResponse] = []


class ApplicationTrackRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    tracking_id: str = Field(min_length=1, max_length=30)
    email: EmailStr


class ApplicationTrackingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    tracking_id: str | None
    candidate_name: str
    job: JobMinimalResponse
    status: str
    created_at: datetime
    status_history: list[StatusHistoryResponse]


class ApplicationStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    status: ApplicationStatusLiteral
    candidate_note: str = ""
    internal_note: str = ""
