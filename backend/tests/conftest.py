import os
import uuid
from datetime import datetime, timedelta, timezone

os.environ["TESTING"] = "1"

import httpx
import pytest
from sqlalchemy import select, text

from app.config import settings
from app.db import SessionLocal, engine, ensure_database, get_db
from app.main import app
from app.models import Base, Booking, Candidate, Employee, InterviewSlot, Station
from app.security import hash_password, issue_token

CST = timezone(timedelta(hours=8))


@pytest.fixture(scope="session", autouse=True)
async def _schema():
    await ensure_database(settings.test_database_url)
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


@pytest.fixture(autouse=True)
async def _clean(_schema):
    async with engine.begin() as conn:
        names = ", ".join(f'"{name}"' for name in Base.metadata.tables)
        await conn.execute(text(f"TRUNCATE TABLE {names} RESTART IDENTITY CASCADE"))


@pytest.fixture
async def client(_schema):
    async def _override():
        async with SessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = _override
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c
    app.dependency_overrides.clear()


async def make_employee(username="zhang.wei", name="张伟", employee_no="E1001"):
    async with SessionLocal() as session:
        emp = Employee(
            id=str(uuid.uuid4()),
            username=username,
            password_hash=hash_password("Demo@1806"),
            name=name,
            employee_no=employee_no,
            role="recruiter",
        )
        session.add(emp)
        await session.commit()
        return emp.id


@pytest.fixture
async def auth_headers():
    emp_id = await make_employee()
    token = issue_token(
        {
            "id": emp_id,
            "username": "zhang.wei",
            "name": "张伟",
            "employee_no": "E1001",
            "role": "recruiter",
        }
    )
    return {"Authorization": f"Bearer {token}"}


async def make_station(name="测试站", quota=10, area_text="测试区/测试路", lat=31.2, lng=121.4):
    async with SessionLocal() as session:
        station = Station(
            id=str(uuid.uuid4()),
            name=name,
            area_text=area_text,
            lat=lat,
            lng=lng,
            open_quota=quota,
        )
        session.add(station)
        await session.commit()
        return station.id


async def make_slot(station_id, capacity=5, days_ahead=1, hour=10):
    async with SessionLocal() as session:
        day = datetime.now(CST).date() + timedelta(days=days_ahead)
        slot = InterviewSlot(
            id=str(uuid.uuid4()),
            station_id=station_id,
            slot_start=datetime.combine(day, datetime.min.time().replace(hour=hour), tzinfo=CST),
            slot_end=datetime.combine(day, datetime.min.time().replace(hour=hour + 1), tzinfo=CST),
            capacity=capacity,
            booked_count=0,
            status="open",
        )
        session.add(slot)
        await session.commit()
        return slot.id


async def make_candidate(status="new", station_id=None, source_channel="api", phone_token=None):
    async with SessionLocal() as session:
        candidate = Candidate(
            id=str(uuid.uuid4()),
            name_token="vt_name_" + uuid.uuid4().hex[:16],
            phone_token=phone_token or "vt_phone_" + uuid.uuid4().hex[:16],
            name_masked="样**",
            phone_masked="199****0001",
            status=status,
            station_id=station_id,
            source_channel=source_channel,
            ai_extracted={},
        )
        session.add(candidate)
        await session.commit()
        return candidate.id


async def make_booking(candidate_id, station_id, slot_id):
    async with SessionLocal() as session:
        slot = await session.get(InterviewSlot, slot_id)
        slot.booked_count += 1
        station = await session.get(Station, station_id)
        station.open_quota -= 1
        booking = Booking(
            id=str(uuid.uuid4()),
            candidate_id=candidate_id,
            station_id=station_id,
            slot_id=slot_id,
            slot_start=slot.slot_start,
            slot_end=slot.slot_end,
            status="booked",
        )
        session.add(booking)
        await session.commit()
        return booking.id


async def count_rows(model):
    async with SessionLocal() as session:
        return len((await session.execute(select(model))).scalars().all())
