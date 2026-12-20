import hashlib
import re
from datetime import datetime, timedelta, timezone

from redis import asyncio as aioredis
from sqlalchemy import func, select

from .config import settings
from .errors import AppError
from .models import Booking, Candidate, InterviewSlot, Station

PHONE_DIGITS = re.compile(r"\D")


def normalize_phone(value: str) -> str:
    digits = PHONE_DIGITS.sub("", value or "")
    if len(digits) == 13 and digits.startswith("86"):
        digits = digits[2:]
    if len(digits) != 11 or not digits.startswith("1"):
        raise AppError(400, "VALIDATION_ERROR", "Invalid phone number")
    return digits


def normalize_name(value: str) -> str:
    name = (value or "").strip()
    if not name:
        raise AppError(400, "VALIDATION_ERROR", "Invalid name")
    return name


def token_for(kind: str, normalized: str) -> str:
    digest = hashlib.sha256(f"{kind}:{normalized}".encode("utf-8")).hexdigest()[:16]
    return f"vt_{kind}_{digest}"


def mask_value(kind: str, value: str) -> str:
    if kind == "name":
        return (value or "")[:1] + "**"
    digits = value or ""
    if len(digits) >= 11:
        return digits[:3] + "****" + digits[-4:]
    if len(digits) >= 5:
        return digits[:3] + "****" + digits[-2:]
    return "****"


def serialize_station(s: Station) -> dict:
    return {
        "id": s.id,
        "name": s.name,
        "area_text": s.area_text,
        "lat": s.lat,
        "lng": s.lng,
        "open_quota": s.open_quota,
        "created_at": s.created_at,
        "updated_at": s.updated_at,
    }


def serialize_slot(s: InterviewSlot) -> dict:
    return {
        "id": s.id,
        "station_id": s.station_id,
        "slot_start": s.slot_start,
        "slot_end": s.slot_end,
        "capacity": s.capacity,
        "booked_count": s.booked_count,
        "remaining": max(0, s.capacity - s.booked_count),
        "status": s.status,
    }


def serialize_booking(b: Booking, station_name: str | None = None) -> dict:
    return {
        "id": b.id,
        "candidate_id": b.candidate_id,
        "station_id": b.station_id,
        "station_name": station_name,
        "slot_id": b.slot_id,
        "slot_start": b.slot_start,
        "slot_end": b.slot_end,
        "status": b.status,
        "cancel_reason": b.cancel_reason,
        "created_at": b.created_at,
        "updated_at": b.updated_at,
    }


async def serialize_candidate(session, c: Candidate, include_booking: bool = False) -> dict:
    station_name = None
    if c.station_id:
        station = await session.get(Station, c.station_id)
        if station:
            station_name = station.name
    data = {
        "id": c.id,
        "name_token": c.name_token,
        "phone_token": c.phone_token,
        "name_masked": c.name_masked,
        "phone_masked": c.phone_masked,
        "birth_ym": c.birth_ym,
        "area_text": c.area_text,
        "job_type": c.job_type,
        "has_ebike": c.has_ebike,
        "start_text": c.start_text,
        "experience_text": c.experience_text,
        "health_cert": c.health_cert,
        "source_channel": c.source_channel,
        "station_id": c.station_id,
        "station_name": station_name,
        "status": c.status,
        "interest_level": c.interest_level,
        "screening_suggestion": c.screening_suggestion,
        "conversation_summary": c.conversation_summary,
        "ai_extracted": c.ai_extracted or {},
        "consent_version": c.consent_version,
        "consent_at": c.consent_at,
        "retention_until": c.retention_until,
        "created_at": c.created_at,
        "updated_at": c.updated_at,
        "lead_id": c.lead_id,
    }
    if include_booking:
        booking = (
            await session.execute(
                select(Booking).where(
                    Booking.candidate_id == c.id, Booking.status == "booked"
                )
            )
        ).scalar_one_or_none()
        if booking:
            booking_station = await session.get(Station, booking.station_id)
            data["active_booking"] = {
                "id": booking.id,
                "slot_id": booking.slot_id,
                "station_id": booking.station_id,
                "station_name": booking_station.name if booking_station else None,
                "slot_start": booking.slot_start,
                "slot_end": booking.slot_end,
                "status": booking.status,
            }
        else:
            data["active_booking"] = None
    return data


def parse_area(area_text: str | None) -> str | None:
    if not area_text:
        return None
    return area_text.split("/", 1)[0].strip() or None


async def assign_station(
    session, intended_station: str | None, area_text: str | None
) -> tuple[str | None, str, str | None]:
    """Return (station_id, rule, region_text). Short-circuit order: station, region, round_robin."""
    stations = (
        (await session.execute(select(Station).order_by(Station.created_at, Station.id)))
        .scalars()
        .all()
    )
    if not stations:
        return None, "unassigned", parse_area(area_text)

    intended = (intended_station or "").strip()
    if intended:
        for station in stations:
            if station.name.strip() == intended:
                return station.id, "station", parse_area(area_text)

    region = parse_area(area_text)
    if region:
        matches = [
            s
            for s in stations
            if (s.area_text == area_text)
            or (parse_area(s.area_text) == region)
        ]
        if matches:
            matches.sort(key=lambda s: (-s.open_quota, s.created_at or datetime.max.replace(tzinfo=timezone.utc), s.id))
            return matches[0].id, "region", region

    try:
        client = aioredis.from_url(settings.redis_url, socket_connect_timeout=1)
        try:
            cursor = await client.incr("lead:rr:cursor")
        finally:
            await client.aclose()
    except Exception:
        raise AppError(503, "DEPENDENCY_UNAVAILABLE", "Redis unavailable for round-robin assignment")
    chosen = stations[(cursor - 1) % len(stations)]
    return chosen.id, "round_robin", region
