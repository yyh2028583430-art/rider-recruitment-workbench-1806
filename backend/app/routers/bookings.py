import uuid
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..db import get_db
from ..errors import AppError
from ..models import Booking, Candidate, InterviewSlot, Station, utcnow
from ..outbox import audit, notify_dispatch, write_event
from ..schemas import Booking as BookingSchema
from ..security import current_employee
from ..services import serialize_booking

router = APIRouter(tags=["bookings", "schedules"])

CST = timezone(timedelta(hours=8))
WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


class BookingIn(BaseModel):
    candidate_id: str
    station_id: str
    slot_id: str | None = None
    slot_start: str | None = None


class RescheduleIn(BaseModel):
    slot_id: str
    station_id: str | None = None


class CancelIn(BaseModel):
    reason: str | None = None


class OutcomeIn(BaseModel):
    outcome: str


def _parse_dt(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise AppError(400, "VALIDATION_ERROR", "Invalid datetime")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


async def _lock_candidate(session, candidate_id: str) -> Candidate:
    candidate = (
        await session.execute(
            select(Candidate).where(Candidate.id == candidate_id).with_for_update()
        )
    ).scalar_one_or_none()
    if candidate is None:
        raise AppError(404, "CANDIDATE_NOT_FOUND", "Candidate not found")
    return candidate


async def _lock_station(session, station_id: str) -> Station:
    station = (
        await session.execute(select(Station).where(Station.id == station_id).with_for_update())
    ).scalar_one_or_none()
    if station is None:
        raise AppError(404, "STATION_NOT_FOUND", "Station not found")
    return station


async def _lock_slot(session, slot_id: str, station_id: str | None = None) -> InterviewSlot:
    slot = (
        await session.execute(select(InterviewSlot).where(InterviewSlot.id == slot_id).with_for_update())
    ).scalar_one_or_none()
    if slot is None:
        raise AppError(404, "SLOT_NOT_FOUND", "Slot not found")
    if station_id is not None and slot.station_id != station_id:
        raise AppError(404, "SLOT_NOT_FOUND", "Slot does not belong to station")
    return slot


def _check_slot(slot: InterviewSlot) -> None:
    if slot.slot_start <= utcnow():
        raise AppError(409, "SLOT_IN_PAST", "Slot in the past")
    if slot.status != "open":
        raise AppError(409, "SLOT_CLOSED", "Slot is closed")
    if slot.booked_count >= slot.capacity:
        raise AppError(409, "SLOT_FULL", "Slot is full")


@router.post("/bookings", status_code=201, response_model=BookingSchema, summary="Create booking")
async def create_booking(payload: BookingIn, session=Depends(get_db), employee=Depends(current_employee)):
    if payload.slot_id and payload.slot_start:
        slot_by_start = (
            await session.execute(
                select(InterviewSlot).where(
                    InterviewSlot.station_id == payload.station_id,
                    InterviewSlot.slot_start == _parse_dt(payload.slot_start),
                )
            )
        ).scalar_one_or_none()
        if slot_by_start is None or (payload.slot_id != slot_by_start.id):
            raise AppError(400, "VALIDATION_ERROR", "slot_id and slot_start disagree")
    slot_id = payload.slot_id
    if not slot_id and payload.slot_start:
        slot = (
            await session.execute(
                select(InterviewSlot).where(
                    InterviewSlot.station_id == payload.station_id,
                    InterviewSlot.slot_start == _parse_dt(payload.slot_start),
                )
            )
        ).scalar_one_or_none()
        if slot is None:
            raise AppError(404, "SLOT_NOT_FOUND", "Slot not found")
        slot_id = slot.id
    if not slot_id:
        raise AppError(400, "VALIDATION_ERROR", "slot_id or slot_start required")

    candidate = await _lock_candidate(session, payload.candidate_id)
    if candidate.status != "complete":
        existing = (
            await session.execute(
                select(Booking.id).where(
                    Booking.candidate_id == candidate.id, Booking.status == "booked"
                )
            )
        ).first()
        if existing:
            raise AppError(409, "ALREADY_BOOKED", "Candidate already has an active booking")
        raise AppError(409, "ILLEGAL_TRANSITION", f"Illegal transition: {candidate.status} -> booked")
    station = await _lock_station(session, payload.station_id)
    if station.open_quota <= 0:
        raise AppError(409, "QUOTA_EXHAUSTED", "Station quota exhausted")
    slot = await _lock_slot(session, slot_id, station.id)
    _check_slot(slot)

    station.open_quota -= 1
    slot.booked_count += 1
    candidate.status = "booked"
    candidate.updated_at = utcnow()
    booking = Booking(
        id=str(uuid.uuid4()),
        candidate_id=candidate.id,
        station_id=station.id,
        slot_id=slot.id,
        slot_start=slot.slot_start,
        slot_end=slot.slot_end,
        status="booked",
    )
    session.add(booking)
    await write_event(
        session,
        "candidate.updated",
        "candidate",
        candidate.id,
        {
            "candidate_id": candidate.id,
            "from_status": "complete",
            "to_status": "booked",
            "status": "booked",
            "changed_fields": ["status"],
            "updated_at": candidate.updated_at.isoformat().replace("+00:00", "Z"),
        },
    )
    await write_event(
        session,
        "booking.created",
        "booking",
        booking.id,
        {
            "booking_id": booking.id,
            "candidate_id": candidate.id,
            "station_id": station.id,
            "slot_id": slot.id,
            "slot_start": slot.slot_start.isoformat().replace("+00:00", "Z"),
            "slot_end": slot.slot_end.isoformat().replace("+00:00", "Z"),
            "status": "booked",
        },
    )
    await audit(
        session,
        "employee",
        employee.get("id", "system"),
        "booking.create",
        "booking",
        booking.id,
    )
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "ALREADY_BOOKED", "Candidate already has an active booking")
    notify_dispatch()
    return serialize_booking(booking, station.name)


@router.get("/bookings", summary="List bookings")
async def list_bookings(
    status: str | None = None,
    station_id: str | None = None,
    candidate_id: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    page: int = 1,
    page_size: int = 20,
    session=Depends(get_db),
    employee=Depends(current_employee),
):
    query = select(Booking)
    if status:
        query = query.where(Booking.status == status)
    if station_id:
        query = query.where(Booking.station_id == station_id)
    if candidate_id:
        query = query.where(Booking.candidate_id == candidate_id)
    if date_from:
        query = query.where(Booking.slot_start >= _parse_dt(date_from))
    if date_to:
        query = query.where(Booking.slot_start <= _parse_dt(date_to))
    total = len((await session.execute(query)).scalars().all())
    rows = (
        await session.execute(
            query.order_by(Booking.slot_start, Booking.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    names = {}
    for b in rows:
        if b.station_id not in names:
            s = await session.get(Station, b.station_id)
            names[b.station_id] = s.name if s else None
    return {
        "items": [serialize_booking(b, names.get(b.station_id)) for b in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/bookings/{booking_id}", response_model=BookingSchema, summary="Booking detail")
async def get_booking(booking_id: str, session=Depends(get_db), employee=Depends(current_employee)):
    booking = await session.get(Booking, booking_id)
    if booking is None:
        raise AppError(404, "BOOKING_NOT_FOUND", "Booking not found")
    station = await session.get(Station, booking.station_id)
    return serialize_booking(booking, station.name if station else None)


@router.post("/bookings/{booking_id}/reschedule", summary="Reschedule booking")
async def reschedule(
    booking_id: str,
    payload: RescheduleIn,
    session=Depends(get_db),
    employee=Depends(current_employee),
):
    candidate = None
    booking = (
        await session.execute(select(Booking).where(Booking.id == booking_id).with_for_update())
    ).scalar_one_or_none()
    if booking is None:
        raise AppError(404, "BOOKING_NOT_FOUND", "Booking not found")
    if booking.status != "booked":
        raise AppError(409, "BOOKING_NOT_ACTIVE", "Booking is not active")
    candidate = await _lock_candidate(session, booking.candidate_id)
    new_station_id = payload.station_id or booking.station_id
    old_slot = await _lock_slot(session, booking.slot_id)
    if new_station_id == booking.station_id and payload.slot_id == booking.slot_id:
        raise AppError(400, "VALIDATION_ERROR", "Target slot equals current slot")
    new_slot = await _lock_slot(session, payload.slot_id, new_station_id)
    _check_slot(new_slot)

    old_station = await _lock_station(session, booking.station_id)
    new_station = old_station if new_station_id == booking.station_id else await _lock_station(session, new_station_id)
    if new_station_id != booking.station_id and new_station.open_quota <= 0:
        raise AppError(409, "QUOTA_EXHAUSTED", "New station quota exhausted")

    old_slot.booked_count -= 1
    new_slot.booked_count += 1
    if new_station_id != booking.station_id:
        old_station.open_quota += 1
        new_station.open_quota -= 1
    booking.station_id = new_station_id
    booking.slot_id = new_slot.id
    booking.slot_start = new_slot.slot_start
    booking.slot_end = new_slot.slot_end
    booking.updated_at = utcnow()

    await write_event(
        session,
        "booking.cancelled",
        "booking",
        booking.id,
        {
            "booking_id": booking.id,
            "candidate_id": booking.candidate_id,
            "station_id": booking.station_id,
            "slot_id": booking.slot_id,
            "slot_start": old_slot.slot_start.isoformat().replace("+00:00", "Z"),
            "status": "cancelled",
            "reason": "rescheduled",
            "released_quota": True,
            "replaced_by_booking_id": booking.id,
        },
    )
    await write_event(
        session,
        "booking.created",
        "booking",
        booking.id,
        {
            "booking_id": booking.id,
            "candidate_id": booking.candidate_id,
            "station_id": new_station_id,
            "slot_id": new_slot.id,
            "slot_start": new_slot.slot_start.isoformat().replace("+00:00", "Z"),
            "slot_end": new_slot.slot_end.isoformat().replace("+00:00", "Z"),
            "status": "booked",
        },
    )
    await audit(session, "employee", employee.get("id", "system"), "booking.reschedule", "booking", booking.id)
    await session.commit()
    notify_dispatch()
    return serialize_booking(booking, new_station.name)


@router.post("/bookings/{booking_id}/cancel", summary="Cancel booking")
async def cancel_booking(
    booking_id: str, payload: CancelIn, session=Depends(get_db), employee=Depends(current_employee)
):
    booking = (
        await session.execute(select(Booking).where(Booking.id == booking_id).with_for_update())
    ).scalar_one_or_none()
    if booking is None:
        raise AppError(404, "BOOKING_NOT_FOUND", "Booking not found")
    if booking.status != "booked":
        raise AppError(409, "BOOKING_NOT_ACTIVE", "Booking is not active")
    candidate = await _lock_candidate(session, booking.candidate_id)
    station = await _lock_station(session, booking.station_id)
    slot = await _lock_slot(session, booking.slot_id)

    booking.status = "cancelled"
    booking.cancel_reason = payload.reason
    booking.updated_at = utcnow()
    station.open_quota += 1
    slot.booked_count -= 1
    candidate.status = "complete"
    candidate.updated_at = utcnow()
    await write_event(
        session,
        "candidate.updated",
        "candidate",
        candidate.id,
        {
            "candidate_id": candidate.id,
            "from_status": "booked",
            "to_status": "complete",
            "status": "complete",
            "changed_fields": ["status"],
            "updated_at": candidate.updated_at.isoformat().replace("+00:00", "Z"),
        },
    )
    await write_event(
        session,
        "booking.cancelled",
        "booking",
        booking.id,
        {
            "booking_id": booking.id,
            "candidate_id": candidate.id,
            "station_id": station.id,
            "slot_id": slot.id,
            "slot_start": slot.slot_start.isoformat().replace("+00:00", "Z"),
            "status": "cancelled",
            "reason": payload.reason,
            "released_quota": True,
            "replaced_by_booking_id": None,
        },
    )
    await audit(
        session,
        "employee",
        employee.get("id", "system"),
        "booking.cancel",
        "booking",
        booking.id,
        reason=payload.reason,
    )
    await session.commit()
    notify_dispatch()
    return serialize_booking(booking, station.name)


@router.post("/bookings/{booking_id}/outcome", summary="Register attendance outcome")
async def outcome(
    booking_id: str, payload: OutcomeIn, session=Depends(get_db), employee=Depends(current_employee)
):
    if payload.outcome not in ("done", "no_show"):
        raise AppError(400, "VALIDATION_ERROR", "Invalid outcome")
    booking = (
        await session.execute(select(Booking).where(Booking.id == booking_id).with_for_update())
    ).scalar_one_or_none()
    if booking is None:
        raise AppError(404, "BOOKING_NOT_FOUND", "Booking not found")
    if booking.status != "booked":
        raise AppError(409, "BOOKING_NOT_ACTIVE", "Booking is not active")
    candidate = await _lock_candidate(session, booking.candidate_id)
    booking.status = "done" if payload.outcome == "done" else "no_show"
    booking.updated_at = utcnow()
    candidate.status = "interviewed" if payload.outcome == "done" else "complete"
    candidate.updated_at = utcnow()
    await write_event(
        session,
        "candidate.updated",
        "candidate",
        candidate.id,
        {
            "candidate_id": candidate.id,
            "from_status": "booked",
            "to_status": candidate.status,
            "status": candidate.status,
            "changed_fields": ["status"],
            "updated_at": candidate.updated_at.isoformat().replace("+00:00", "Z"),
        },
    )
    await audit(
        session,
        "employee",
        employee.get("id", "system"),
        "booking.outcome",
        "booking",
        booking.id,
        after={"outcome": payload.outcome},
    )
    await session.commit()
    notify_dispatch()
    station = await session.get(Station, booking.station_id)
    return serialize_booking(booking, station.name if station else None)


@router.get("/schedules", summary="Interview schedule (day/week)")
async def schedules(
    view: str = "day",
    date: str | None = None,
    station_id: str | None = None,
    session=Depends(get_db),
    employee=Depends(current_employee),
):
    if view not in ("day", "week"):
        raise AppError(400, "VALIDATION_ERROR", "view must be day or week")
    if date:
        try:
            target = datetime.strptime(date, "%Y-%m-%d").date()
        except ValueError:
            raise AppError(400, "VALIDATION_ERROR", "Invalid date")
    else:
        target = datetime.now(CST).date()
    if view == "week":
        monday = target - timedelta(days=target.weekday())
        dates = [monday + timedelta(days=i) for i in range(7)]
    else:
        dates = [target]

    query = select(Booking).where(
        Booking.status.in_(["booked", "done", "no_show"]),
        Booking.slot_start >= datetime.combine(dates[0], time.min, tzinfo=CST),
        Booking.slot_start < datetime.combine(dates[-1] + timedelta(days=1), time.min, tzinfo=CST),
    )
    if station_id:
        query = query.where(Booking.station_id == station_id)
    rows = (await session.execute(query.order_by(Booking.slot_start))).scalars().all()
    days = []
    for day in dates:
        items = []
        for b in rows:
            if b.slot_start.astimezone(CST).date() != day:
                continue
            candidate = await session.get(Candidate, b.candidate_id)
            station = await session.get(Station, b.station_id)
            items.append(
                {
                    "booking_id": b.id,
                    "candidate_id": b.candidate_id,
                    "candidate_name_masked": candidate.name_masked if candidate else None,
                    "candidate_phone_masked": candidate.phone_masked if candidate else None,
                    "candidate_status": candidate.status if candidate else None,
                    "station_id": b.station_id,
                    "station_name": station.name if station else None,
                    "slot_start": b.slot_start,
                    "slot_end": b.slot_end,
                    "booking_status": b.status,
                    "interest_level": candidate.interest_level if candidate else None,
                }
            )
        days.append(
            {
                "date": day.isoformat(),
                "weekday": WEEKDAYS[day.weekday()],
                "items": items,
            }
        )
    return {
        "view": view,
        "date": target.isoformat(),
        "from": datetime.combine(dates[0], time.min, tzinfo=CST).isoformat(),
        "to": datetime.combine(dates[-1] + timedelta(days=1), time.min, tzinfo=CST).isoformat(),
        "days": days,
    }
