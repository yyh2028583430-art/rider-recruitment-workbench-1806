import math
import uuid
from datetime import datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select

from ..db import get_db
from ..errors import AppError
from ..models import InterviewSlot, Station, utcnow
from ..outbox import audit
from ..schemas import InterviewSlot as SlotSchema
from ..schemas import Station as StationSchema
from ..security import current_employee
from ..services import serialize_slot, serialize_station

router = APIRouter(tags=["stations"])

CST = timezone(timedelta(hours=8))


def haversine(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)), 2)


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    if len(value) == 10:
        return datetime.combine(datetime.strptime(value, "%Y-%m-%d").date(), time.min, tzinfo=CST)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise AppError(400, "VALIDATION_ERROR", "Invalid datetime")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


class StationIn(BaseModel):
    name: str
    area_text: str | None = None
    lat: float
    lng: float
    open_quota: int = 0


class StationPatch(BaseModel):
    name: str | None = None
    area_text: str | None = None
    lat: float | None = None
    lng: float | None = None
    open_quota: int | None = None


class SlotIn(BaseModel):
    station_id: str
    slot_start: str
    slot_end: str
    capacity: int


class SlotPatch(BaseModel):
    capacity: int | None = None
    status: str | None = None


@router.get("/stations/recommendations", summary="Station recommendations by distance + quota")
async def recommendations(
    lat: float,
    lng: float,
    limit: int = 5,
    session=Depends(get_db),
    employee=Depends(current_employee),
):
    if not 1 <= limit <= 20:
        raise AppError(400, "VALIDATION_ERROR", "limit must be 1..20")
    stations = (
        (await session.execute(select(Station).where(Station.open_quota > 0)))
        .scalars()
        .all()
    )
    ranked = sorted(
        stations,
        key=lambda s: (haversine(lat, lng, s.lat, s.lng), -s.open_quota, s.id),
    )[:limit]
    items = []
    for station in ranked:
        slots = (
            (
                await session.execute(
                    select(InterviewSlot)
                    .where(
                        InterviewSlot.station_id == station.id,
                        InterviewSlot.slot_start > utcnow(),
                        InterviewSlot.status == "open",
                        InterviewSlot.booked_count < InterviewSlot.capacity,
                    )
                    .order_by(InterviewSlot.slot_start)
                    .limit(10)
                )
            )
            .scalars()
            .all()
        )
        items.append(
            {
                "station": serialize_station(station),
                "distance_km": haversine(lat, lng, station.lat, station.lng),
                "available_slots": [serialize_slot(s) for s in slots],
            }
        )
    return {"items": items}


@router.get("/stations", summary="List stations")
async def list_stations(session=Depends(get_db), employee=Depends(current_employee)):
    rows = (await session.execute(select(Station).order_by(Station.created_at, Station.id))).scalars().all()
    return {"items": [serialize_station(s) for s in rows]}


@router.post("/stations", status_code=201, response_model=StationSchema, summary="Create station")
async def create_station(payload: StationIn, session=Depends(get_db), employee=Depends(current_employee)):
    if not -90 <= payload.lat <= 90 or not -180 <= payload.lng <= 180 or payload.open_quota < 0:
        raise AppError(400, "VALIDATION_ERROR", "Invalid lat/lng/quota")
    if (await session.execute(select(Station).where(Station.name == payload.name))).first():
        raise AppError(409, "STATION_EXISTS", "Station name already exists")
    station = Station(
        id=str(uuid.uuid4()),
        name=payload.name,
        area_text=payload.area_text,
        lat=payload.lat,
        lng=payload.lng,
        open_quota=payload.open_quota,
    )
    session.add(station)
    await session.commit()
    return serialize_station(station)


@router.get("/stations/{station_id}", response_model=StationSchema, summary="Station detail")
async def get_station(station_id: str, session=Depends(get_db), employee=Depends(current_employee)):
    station = await session.get(Station, station_id)
    if station is None:
        raise AppError(404, "STATION_NOT_FOUND", "Station not found")
    return serialize_station(station)


@router.patch("/stations/{station_id}", response_model=StationSchema, summary="Update station / quota")
async def patch_station(
    station_id: str,
    payload: StationPatch,
    session=Depends(get_db),
    employee=Depends(current_employee),
):
    station = await session.get(Station, station_id)
    if station is None:
        raise AppError(404, "STATION_NOT_FOUND", "Station not found")
    updates = payload.model_dump(exclude_unset=True)
    if "lat" in updates and not -90 <= updates["lat"] <= 90:
        raise AppError(400, "VALIDATION_ERROR", "Invalid lat")
    if "lng" in updates and not -180 <= updates["lng"] <= 180:
        raise AppError(400, "VALIDATION_ERROR", "Invalid lng")
    if "open_quota" in updates and updates["open_quota"] < 0:
        raise AppError(400, "VALIDATION_ERROR", "Invalid open_quota")
    if "name" in updates and updates["name"] != station.name:
        if (await session.execute(select(Station).where(Station.name == updates["name"]))).first():
            raise AppError(409, "STATION_EXISTS", "Station name already exists")
    old_quota = station.open_quota
    for key, value in updates.items():
        setattr(station, key, value)
    if "open_quota" in updates and updates["open_quota"] != old_quota:
        await audit(
            session,
            "employee",
            employee.get("id", "system"),
            "station.update_quota",
            "station",
            station.id,
            before={"open_quota": old_quota},
            after={"open_quota": station.open_quota},
        )
    await session.commit()
    return serialize_station(station)


@router.get("/interview-slots", summary="List interview slots")
async def list_slots(
    station_id: str | None = None,
    from_: str | None = Query(default=None, alias="from"),
    to: str | None = None,
    only_available: bool = False,
    page: int = 1,
    page_size: int = 50,
    session=Depends(get_db),
    employee=Depends(current_employee),
):
    query = select(InterviewSlot)
    if station_id:
        query = query.where(InterviewSlot.station_id == station_id)
    dt_from, dt_to = _parse_dt(from_), _parse_dt(to)
    if dt_from:
        query = query.where(InterviewSlot.slot_start >= dt_from)
    if dt_to:
        query = query.where(InterviewSlot.slot_start <= dt_to)
    if only_available:
        query = query.where(
            InterviewSlot.slot_start > utcnow(),
            InterviewSlot.status == "open",
            InterviewSlot.booked_count < InterviewSlot.capacity,
        )
    total = len((await session.execute(query)).scalars().all())
    rows = (
        await session.execute(
            query.order_by(InterviewSlot.slot_start, InterviewSlot.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    return {
        "items": [serialize_slot(s) for s in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("/interview-slots", status_code=201, response_model=SlotSchema, summary="Create slot")
async def create_slot(payload: SlotIn, session=Depends(get_db), employee=Depends(current_employee)):
    if await session.get(Station, payload.station_id) is None:
        raise AppError(404, "STATION_NOT_FOUND", "Station not found")
    start, end = _parse_dt(payload.slot_start), _parse_dt(payload.slot_end)
    if start is None or end is None or end <= start or payload.capacity < 1:
        raise AppError(400, "VALIDATION_ERROR", "Invalid slot range/capacity")
    if (
        await session.execute(
            select(InterviewSlot).where(
                InterviewSlot.station_id == payload.station_id,
                InterviewSlot.slot_start == start,
            )
        )
    ).first():
        raise AppError(409, "SLOT_EXISTS", "Slot already exists at this station/time")
    slot = InterviewSlot(
        id=str(uuid.uuid4()),
        station_id=payload.station_id,
        slot_start=start,
        slot_end=end,
        capacity=payload.capacity,
        booked_count=0,
        status="open",
    )
    session.add(slot)
    await audit(
        session,
        "employee",
        employee.get("id", "system"),
        "slot.create",
        "interview_slot",
        slot.id,
    )
    await session.commit()
    return serialize_slot(slot)


@router.patch("/interview-slots/{slot_id}", response_model=SlotSchema, summary="Update slot")
async def patch_slot(
    slot_id: str,
    payload: SlotPatch,
    session=Depends(get_db),
    employee=Depends(current_employee),
):
    slot = await session.get(InterviewSlot, slot_id)
    if slot is None:
        raise AppError(404, "SLOT_NOT_FOUND", "Slot not found")
    updates = payload.model_dump(exclude_unset=True)
    if "capacity" in updates:
        if updates["capacity"] < slot.booked_count:
            raise AppError(409, "CAPACITY_BELOW_BOOKED", "Capacity below booked_count")
        if updates["capacity"] < 1:
            raise AppError(400, "VALIDATION_ERROR", "Invalid capacity")
    if "status" in updates and updates["status"] not in ("open", "closed"):
        raise AppError(400, "VALIDATION_ERROR", "Invalid status")
    for key, value in updates.items():
        setattr(slot, key, value)
    await audit(
        session,
        "employee",
        employee.get("id", "system"),
        "slot.update",
        "interview_slot",
        slot.id,
        after=updates,
    )
    await session.commit()
    return serialize_slot(slot)
