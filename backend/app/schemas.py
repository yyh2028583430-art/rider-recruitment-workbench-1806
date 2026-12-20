from datetime import datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ErrorResponse(BaseModel):
    code: str
    message: str


class LoginRequest(BaseModel):
    username: str
    password: str


class EmployeeOut(ORMModel):
    id: str
    username: str
    name: str
    employee_no: str
    role: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    employee: EmployeeOut


CandidateStatus = Literal[
    "new", "collecting", "complete", "booked", "interviewed", "hired", "rejected", "handoff"
]
BookingStatus = Literal["booked", "cancelled", "done", "no_show"]


class ActiveBooking(ORMModel):
    id: str
    slot_id: str
    station_id: str
    station_name: str | None = None
    slot_start: datetime
    slot_end: datetime
    status: str


class Candidate(ORMModel):
    id: str
    name_token: str
    phone_token: str
    name_masked: str
    phone_masked: str
    birth_ym: str | None = None
    area_text: str | None = None
    job_type: str = "undecided"
    has_ebike: bool | None = None
    start_text: str | None = None
    experience_text: str | None = None
    health_cert: str = "unknown"
    source_channel: str = "unknown"
    station_id: str | None = None
    station_name: str | None = None
    status: CandidateStatus = "new"
    interest_level: str = "unknown"
    screening_suggestion: str = "pass"
    conversation_summary: str | None = None
    ai_extracted: dict[str, Any] = Field(default_factory=dict)
    consent_version: str | None = None
    consent_at: datetime | None = None
    retention_until: datetime | None = None
    created_at: datetime
    updated_at: datetime
    lead_id: str | None = None
    active_booking: ActiveBooking | None = None


class Station(ORMModel):
    id: str
    name: str
    area_text: str | None = None
    lat: float
    lng: float
    open_quota: int
    created_at: datetime
    updated_at: datetime


class Booking(ORMModel):
    id: str
    candidate_id: str
    station_id: str
    station_name: str | None = None
    slot_id: str
    slot_start: datetime
    slot_end: datetime
    status: BookingStatus
    cancel_reason: str | None = None
    created_at: datetime
    updated_at: datetime


class InterviewSlot(ORMModel):
    id: str
    station_id: str
    slot_start: datetime
    slot_end: datetime
    capacity: int
    booked_count: int
    remaining: int
    status: str


T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
