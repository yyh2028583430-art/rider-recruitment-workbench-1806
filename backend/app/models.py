import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid.uuid4())


class Employee(Base):
    __tablename__ = "employee"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    username: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    employee_no: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    role: Mapped[str] = mapped_column(String, nullable=False, default="recruiter")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=text("now()")
    )


class Station(Base):
    __tablename__ = "station"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    open_quota: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    area_text: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=text("now()")
    )

    __table_args__ = (
        CheckConstraint("lat >= -90 AND lat <= 90", name="ck_station_lat"),
        CheckConstraint("lng >= -180 AND lng <= 180", name="ck_station_lng"),
        CheckConstraint("open_quota >= 0", name="ck_station_quota"),
    )


class Candidate(Base):
    __tablename__ = "candidate"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name_token: Mapped[str] = mapped_column(String, nullable=False)
    phone_token: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    name_masked: Mapped[str] = mapped_column(String, nullable=False, default="")
    phone_masked: Mapped[str] = mapped_column(String, nullable=False, default="")
    birth_ym: Mapped[str | None] = mapped_column(String, nullable=True)
    area_text: Mapped[str | None] = mapped_column(String, nullable=True)
    job_type: Mapped[str] = mapped_column(String, nullable=False, default="undecided")
    has_ebike: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    start_text: Mapped[str | None] = mapped_column(String, nullable=True)
    experience_text: Mapped[str | None] = mapped_column(String, nullable=True)
    health_cert: Mapped[str] = mapped_column(String, nullable=False, default="unknown")
    source_channel: Mapped[str] = mapped_column(String, nullable=False, default="unknown")
    station_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("station.id"), nullable=True
    )
    status: Mapped[str] = mapped_column(String, nullable=False, default="new")
    interest_level: Mapped[str] = mapped_column(String, nullable=False, default="unknown")
    screening_suggestion: Mapped[str] = mapped_column(String, nullable=False, default="warn")
    conversation_summary: Mapped[str | None] = mapped_column(String, nullable=True)
    ai_extracted: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    consent_version: Mapped[str | None] = mapped_column(String, nullable=True)
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retention_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lead_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("lead.id", ondelete="SET NULL", name="fk_candidate_lead", use_alter=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=text("now()")
    )

    __table_args__ = (
        CheckConstraint(
            "birth_ym IS NULL OR birth_ym ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'",
            name="ck_candidate_birth_ym",
        ),
        CheckConstraint(
            "job_type IN ('fulltime','parttime','undecided')", name="ck_candidate_job_type"
        ),
        CheckConstraint(
            "health_cert IN ('none','holding','processing','unknown')", name="ck_candidate_health"
        ),
        CheckConstraint(
            "status IN ('new','collecting','complete','booked','interviewed','hired','rejected','handoff')",
            name="ck_candidate_status",
        ),
        CheckConstraint(
            "interest_level IN ('high','medium','low','unknown')", name="ck_candidate_interest"
        ),
        CheckConstraint("screening_suggestion IN ('pass','warn')", name="ck_candidate_screen"),
        Index("ix_candidate_status", "status"),
        Index("ix_candidate_station", "station_id"),
        Index("ix_candidate_source", "source_channel"),
        Index("ix_candidate_created", "created_at"),
    )


class LeadImportBatch(Base):
    __tablename__ = "lead_import_batch"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    filename: Mapped[str | None] = mapped_column(String, nullable=True)
    source: Mapped[str] = mapped_column(String, nullable=False)
    received: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    imported: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicates: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    invalid: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("employee.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=text("now()")
    )


class Lead(Base):
    __tablename__ = "lead"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name_token: Mapped[str] = mapped_column(String, nullable=False)
    phone_token: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    area_text: Mapped[str | None] = mapped_column(String, nullable=True)
    intended_station_text: Mapped[str | None] = mapped_column(String, nullable=True)
    station_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("station.id"), nullable=True
    )
    assignment_rule: Mapped[str] = mapped_column(String, nullable=False)
    source_channel: Mapped[str] = mapped_column(String, nullable=False, default="channel_import")
    region_text: Mapped[str | None] = mapped_column(String, nullable=True)
    batch_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("lead_import_batch.id"), nullable=True
    )
    candidate_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("candidate.id", ondelete="SET NULL"), nullable=True, unique=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=text("now()")
    )

    __table_args__ = (
        CheckConstraint(
            "assignment_rule IN ('station','region','round_robin','unassigned')",
            name="ck_lead_rule",
        ),
    )


class InterviewSlot(Base):
    __tablename__ = "interview_slot"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    station_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("station.id"), nullable=False
    )
    slot_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    slot_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    booked_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String, nullable=False, default="open")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=text("now()")
    )

    __table_args__ = (
        UniqueConstraint("station_id", "slot_start", name="uq_slot_station_start"),
        CheckConstraint("slot_end > slot_start", name="ck_slot_order"),
        CheckConstraint("capacity >= 1", name="ck_slot_capacity"),
        CheckConstraint("booked_count >= 0 AND booked_count <= capacity", name="ck_slot_booked"),
        CheckConstraint("status IN ('open','closed')", name="ck_slot_status"),
        Index("ix_slot_station_start", "station_id", "slot_start"),
    )


class Booking(Base):
    __tablename__ = "booking"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    candidate_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("candidate.id"), nullable=False
    )
    station_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("station.id"), nullable=False
    )
    slot_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="booked")
    slot_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("interview_slot.id"), nullable=False
    )
    slot_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    cancel_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=text("now()")
    )

    __table_args__ = (
        CheckConstraint("status IN ('booked','cancelled','done','no_show')", name="ck_booking_status"),
        Index(
            "uq_booking_active_candidate",
            "candidate_id",
            unique=True,
            postgresql_where=text("status = 'booked'"),
        ),
        Index("ix_booking_station_start", "station_id", "slot_start"),
        Index("ix_booking_status", "status"),
    )


class Outbox(Base):
    __tablename__ = "outbox"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    event_type: Mapped[str] = mapped_column(String, nullable=False)
    aggregate_type: Mapped[str] = mapped_column(String, nullable=False)
    aggregate_id: Mapped[str] = mapped_column(String(36), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="queued")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    last_error: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "event_type IN ('candidate.created','candidate.updated','candidate.completed',"
            "'booking.created','booking.cancelled','handoff.requested')",
            name="ck_outbox_event_type",
        ),
        CheckConstraint(
            "aggregate_type IN ('candidate','booking')", name="ck_outbox_aggregate"
        ),
        CheckConstraint(
            "status IN ('queued','delivered','failed')", name="ck_outbox_status"
        ),
        Index("ix_outbox_status_next", "status", "next_attempt_at"),
        Index("ix_outbox_aggregate", "aggregate_id"),
    )


class WebhookEndpoint(Base):
    __tablename__ = "webhook_endpoint"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    url: Mapped[str] = mapped_column(String, nullable=False)
    secret: Mapped[str] = mapped_column(String, nullable=False)
    event_types: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    description: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class WebhookDelivery(Base):
    __tablename__ = "webhook_delivery"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    outbox_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("outbox.id", ondelete="CASCADE"), nullable=False
    )
    endpoint_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("webhook_endpoint.id", ondelete="CASCADE"), nullable=False
    )
    idempotency_key: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="pending")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_error: Mapped[str | None] = mapped_column(String, nullable=True)
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("outbox_id", "endpoint_id", name="uq_delivery_outbox_endpoint"),
        CheckConstraint("status IN ('pending','success','failed')", name="ck_delivery_status"),
        Index("ix_delivery_status_next", "status", "next_attempt_at"),
    )


class WebhookAttempt(Base):
    __tablename__ = "webhook_attempt"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    delivery_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("webhook_delivery.id", ondelete="CASCADE"), nullable=False
    )
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False)
    request_headers: Mapped[dict] = mapped_column(JSONB, nullable=False)
    request_body_sha256: Mapped[str] = mapped_column(String, nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    response_excerpt: Mapped[str | None] = mapped_column(String, nullable=True)
    error: Mapped[str | None] = mapped_column(String, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    actor_type: Mapped[str] = mapped_column(String, nullable=False)
    actor_id: Mapped[str] = mapped_column(String, nullable=False)
    action: Mapped[str] = mapped_column(String, nullable=False)
    resource_type: Mapped[str] = mapped_column(String, nullable=False)
    resource_id: Mapped[str] = mapped_column(String, nullable=False)
    reason: Mapped[str | None] = mapped_column(String, nullable=True)
    before: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    after: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    meta: Mapped[dict] = mapped_column("metadata", JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=text("now()")
    )

    __table_args__ = (
        Index("ix_audit_resource", "resource_type", "resource_id", "created_at"),
        Index("ix_audit_action", "action", "created_at"),
    )


class CandidateFieldChange(Base):
    __tablename__ = "candidate_field_change"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    candidate_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("candidate.id", ondelete="CASCADE"), nullable=False
    )
    field_name: Mapped[str] = mapped_column(String, nullable=False)
    old_value: Mapped[object | None] = mapped_column(JSONB, nullable=True)
    new_value: Mapped[object | None] = mapped_column(JSONB, nullable=True)
    changed_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("employee.id"), nullable=True
    )
    changed_by_name: Mapped[str | None] = mapped_column(String, nullable=True)
    reason: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    __table_args__ = (Index("ix_change_candidate", "candidate_id", "created_at"),)


class VaultToken(Base):
    __tablename__ = "vault_token"

    token: Mapped[str] = mapped_column(String, primary_key=True)
    type: Mapped[str] = mapped_column(String, nullable=False)
    value: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    __table_args__ = (
        CheckConstraint("type IN ('phone','name')", name="ck_vault_type"),
    )


class AgentSession(Base):
    __tablename__ = "agent_session"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    state: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
