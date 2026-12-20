import re
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, or_, select

from ..db import get_db
from ..errors import AppError
from ..models import Candidate, CandidateFieldChange, Station
from ..outbox import audit, notify_dispatch, write_event
from ..schemas import Candidate as CandidateSchema
from ..security import current_employee
from ..services import serialize_candidate
from ..state_machine import STATES, can_transition

router = APIRouter(prefix="/candidates", tags=["candidates"])

EDITABLE = {
    "birth_ym",
    "area_text",
    "job_type",
    "has_ebike",
    "start_text",
    "experience_text",
    "health_cert",
    "station_id",
    "interest_level",
    "conversation_summary",
    "screening_suggestion",
}

BIRTH_YM = re.compile(r"^[0-9]{4}-(0[1-9]|1[0-2])$")


class PatchIn(BaseModel):
    fields: dict
    reason: str | None = None


class TransitionIn(BaseModel):
    to_status: str
    reason: str | None = None


@router.get("", summary="List candidates (masked by default)")
async def list_candidates(
    status: str | None = None,
    station_id: str | None = None,
    source_channel: str | None = None,
    interest_level: str | None = None,
    q: str | None = None,
    page: int = 1,
    page_size: int = 20,
    session=Depends(get_db),
    employee=Depends(current_employee),
):
    if page < 1 or not 1 <= page_size <= 100:
        raise AppError(400, "VALIDATION_ERROR", "Invalid pagination")
    query = select(Candidate)
    if status:
        query = query.where(Candidate.status == status)
    if station_id:
        query = query.where(Candidate.station_id == station_id)
    if source_channel:
        query = query.where(Candidate.source_channel == source_channel)
    if interest_level:
        query = query.where(Candidate.interest_level == interest_level)
    if q:
        like = f"%{q}%"
        query = query.where(
            or_(
                Candidate.name_masked.ilike(like),
                Candidate.phone_masked.ilike(like),
                Candidate.area_text.ilike(like),
                Candidate.source_channel.ilike(like),
            )
        )
    total = len((await session.execute(query)).scalars().all())
    rows = (
        await session.execute(
            query.order_by(Candidate.created_at.desc(), Candidate.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    items = [await serialize_candidate(session, row, include_booking=False) for row in rows]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/{candidate_id}", response_model=CandidateSchema, summary="Candidate detail")
async def get_candidate(candidate_id: str, session=Depends(get_db), employee=Depends(current_employee)):
    candidate = await session.get(Candidate, candidate_id)
    if candidate is None:
        raise AppError(404, "CANDIDATE_NOT_FOUND", "Candidate not found")
    return await serialize_candidate(session, candidate, include_booking=True)


@router.patch("/{candidate_id}", summary="Edit AI profile fields (tracked)")
async def patch_candidate(
    candidate_id: str, payload: PatchIn, session=Depends(get_db), employee=Depends(current_employee)
):
    candidate = await session.get(Candidate, candidate_id)
    if candidate is None:
        raise AppError(404, "CANDIDATE_NOT_FOUND", "Candidate not found")
    if not isinstance(payload.fields, dict) or not payload.fields:
        raise AppError(400, "VALIDATION_ERROR", "fields must be a non-empty object")
    unknown = set(payload.fields) - EDITABLE
    if unknown:
        raise AppError(400, "FIELD_NOT_EDITABLE", f"Fields not editable: {sorted(unknown)}")
    fields = dict(payload.fields)
    if "birth_ym" in fields and fields["birth_ym"] is not None:
        if not BIRTH_YM.match(str(fields["birth_ym"])):
            raise AppError(400, "VALIDATION_ERROR", "birth_ym must be YYYY-MM")
    if "job_type" in fields and fields["job_type"] not in ("fulltime", "parttime", "undecided"):
        raise AppError(400, "VALIDATION_ERROR", "Invalid job_type")
    if "health_cert" in fields and fields["health_cert"] not in ("none", "holding", "processing", "unknown"):
        raise AppError(400, "VALIDATION_ERROR", "Invalid health_cert")
    if "interest_level" in fields and fields["interest_level"] not in ("high", "medium", "low", "unknown"):
        raise AppError(400, "VALIDATION_ERROR", "Invalid interest_level")
    if "screening_suggestion" in fields and fields["screening_suggestion"] not in ("pass", "warn"):
        raise AppError(400, "VALIDATION_ERROR", "Invalid screening_suggestion")
    if "station_id" in fields and fields["station_id"] is not None:
        if await session.get(Station, fields["station_id"]) is None:
            raise AppError(404, "STATION_NOT_FOUND", "Station not found")

    changes = []
    for field, new_value in fields.items():
        old_value = getattr(candidate, field)
        if old_value == new_value:
            continue
        change = CandidateFieldChange(
            id=str(uuid.uuid4()),
            candidate_id=candidate.id,
            field_name=field,
            old_value=old_value,
            new_value=new_value,
            changed_by=employee.get("id"),
            changed_by_name=employee.get("name"),
            reason=payload.reason,
        )
        session.add(change)
        await session.flush()
        changes.append(
            {
                "id": change.id,
                "field_name": field,
                "old_value": old_value,
                "new_value": new_value,
                "changed_by": employee.get("id"),
                "changed_by_name": employee.get("name"),
                "reason": payload.reason,
                "created_at": change.created_at,
            }
        )
        setattr(candidate, field, new_value)
    if changes:
        from ..models import utcnow

        candidate.updated_at = utcnow()
        await audit(
            session,
            "employee",
            employee.get("id", "system"),
            "candidate.update",
            "candidate",
            candidate.id,
            reason=payload.reason,
            after={c["field_name"]: c["new_value"] for c in changes},
        )
        await write_event(
            session,
            "candidate.updated",
            "candidate",
            candidate.id,
            {
                "candidate_id": candidate.id,
                "status": candidate.status,
                "changed_fields": [c["field_name"] for c in changes],
                "updated_at": candidate.updated_at.isoformat().replace("+00:00", "Z"),
            },
        )
    await session.commit()
    notify_dispatch()
    return {"candidate": await serialize_candidate(session, candidate, include_booking=True), "changes": changes}


@router.post("/{candidate_id}/transitions", summary="State transition")
async def transition(
    candidate_id: str, payload: TransitionIn, session=Depends(get_db), employee=Depends(current_employee)
):
    candidate = await session.get(Candidate, candidate_id)
    if candidate is None:
        raise AppError(404, "CANDIDATE_NOT_FOUND", "Candidate not found")
    src, dst = candidate.status, payload.to_status
    if dst not in STATES:
        raise AppError(400, "VALIDATION_ERROR", "Invalid to_status")
    if dst == "booked":
        raise AppError(409, "BOOKING_REQUIRED", "Use POST /bookings to enter booked")
    if src == "booked" and dst == "complete":
        raise AppError(409, "USE_CANCEL_BOOKING", "Use booking cancel/no_show to leave booked")
    if not can_transition(src, dst):
        raise AppError(409, "ILLEGAL_TRANSITION", f"Illegal transition: {src} -> {dst}")
    reason = (payload.reason or "").strip()
    if dst == "rejected" and not reason:
        raise AppError(400, "REASON_REQUIRED", "Reason is required to mark unsuitable")

    from ..models import utcnow

    candidate.status = dst
    candidate.updated_at = utcnow()
    base = {"candidate_id": candidate.id, "from_status": src, "to_status": dst}
    if dst == "complete":
        event_type = "candidate.completed"
        base["status"] = "complete"
        base["profile"] = {
            "job_type": candidate.job_type,
            "area_text": candidate.area_text,
            "health_cert": candidate.health_cert,
            "has_ebike": candidate.has_ebike,
            "start_text": candidate.start_text,
            "experience_text": candidate.experience_text,
        }
        base["completed_at"] = candidate.updated_at.isoformat().replace("+00:00", "Z")
        action = "candidate.transition"
    elif dst == "handoff":
        event_type = "handoff.requested"
        base["reason"] = reason
        base["requested_at"] = candidate.updated_at.isoformat().replace("+00:00", "Z")
        action = "candidate.handoff_requested"
    else:
        event_type = "candidate.updated"
        base["changed_fields"] = ["status"]
        base["updated_at"] = candidate.updated_at.isoformat().replace("+00:00", "Z")
        action = "candidate.rejected" if dst == "rejected" else "candidate.transition"
    await write_event(session, event_type, "candidate", candidate.id, base)
    await audit(
        session,
        "employee",
        employee.get("id", "system"),
        action,
        "candidate",
        candidate.id,
        reason=reason or None,
        before={"status": src},
        after={"status": dst},
    )
    await session.commit()
    notify_dispatch()
    return await serialize_candidate(session, candidate, include_booking=True)


@router.get("/{candidate_id}/changes", summary="Candidate field change history")
async def get_changes(
    candidate_id: str,
    page: int = 1,
    page_size: int = 20,
    session=Depends(get_db),
    employee=Depends(current_employee),
):
    if await session.get(Candidate, candidate_id) is None:
        raise AppError(404, "CANDIDATE_NOT_FOUND", "Candidate not found")
    query = select(CandidateFieldChange).where(CandidateFieldChange.candidate_id == candidate_id)
    total = len((await session.execute(query)).scalars().all())
    rows = (
        await session.execute(
            query.order_by(CandidateFieldChange.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    items = [
        {
            "id": r.id,
            "field_name": r.field_name,
            "old_value": r.old_value,
            "new_value": r.new_value,
            "changed_by": r.changed_by,
            "changed_by_name": r.changed_by_name,
            "reason": r.reason,
            "created_at": r.created_at,
        }
        for r in rows
    ]
    return {"items": items, "total": total, "page": page, "page_size": page_size}
