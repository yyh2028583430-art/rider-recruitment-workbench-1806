"""Idempotent synthetic seed. Run with: python -m app.seed.seed"""
import asyncio
import os
import sys
import uuid
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal, engine, ensure_database
from app.models import (
    AuditLog,
    Base,
    Booking,
    Candidate,
    Employee,
    InterviewSlot,
    Station,
    VaultToken,
)
from app.routers.leads import import_rows
from app.security import hash_password
from app.services import mask_value, token_for

CST = timezone(timedelta(hours=8))
EMP_IDS = [
    "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaab",
]
STATION_SPECS = [
    ("11111111-1111-4111-8111-111111111111", "星海站", "滨江区/星河街道", 31.2304, 121.4737, 12),
    ("22222222-2222-4222-8222-222222222222", "云栖站", "高新区/云栖路", 31.2150, 121.4450, 8),
    ("33333333-3333-4333-8333-333333333333", "并发测试站", "测试区/并发路", 31.2000, 121.4600, 5),
]


async def _seed() -> None:
    await ensure_database(settings.database_url)
    await ensure_database(settings.test_database_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with SessionLocal() as session:
        if (await session.execute(select(Station).limit(1))).first():
            print("seed: station table non-empty, skipping")
            return

        for idx, (eid, username, name, emp_no, role) in enumerate(
            [
                (EMP_IDS[0], "zhang.wei", "张伟", "E1001", "recruiter"),
                (EMP_IDS[1], "li.na", "李娜", "E1002", "manager"),
            ]
        ):
            session.add(
                Employee(
                    id=eid,
                    username=username,
                    password_hash=hash_password("Demo@1806"),
                    name=name,
                    employee_no=emp_no,
                    role=role,
                )
            )
        await session.flush()

        stations = []
        for sid, name, area, lat, lng, quota in STATION_SPECS:
            station = Station(id=sid, name=name, area_text=area, lat=lat, lng=lng, open_quota=quota)
            session.add(station)
            stations.append(station)
        await session.flush()

        today = datetime.now(CST).date()
        # 星海站: D+1..D+7, 3 slots/day, capacity 5
        for d in range(1, 8):
            day = today + timedelta(days=d)
            for h, m, dur in ((10, 0, 1), (14, 0, 1), (16, 0, 1)):
                session.add(
                    InterviewSlot(
                        id=str(uuid.uuid4()),
                        station_id=STATION_SPECS[0][0],
                        slot_start=datetime.combine(day, time(h, m), tzinfo=CST),
                        slot_end=datetime.combine(day, time(h + dur, m), tzinfo=CST),
                        capacity=5,
                    )
                )
        # 云栖站: D+1..D+7, 2 slots/day, capacity 4
        for d in range(1, 8):
            day = today + timedelta(days=d)
            for h, m in ((10, 30), (15, 0)):
                session.add(
                    InterviewSlot(
                        id=str(uuid.uuid4()),
                        station_id=STATION_SPECS[1][0],
                        slot_start=datetime.combine(day, time(h, m), tzinfo=CST),
                        slot_end=datetime.combine(day, time(h + 1, m), tzinfo=CST),
                        capacity=4,
                    )
                )
        # 并发测试站: D+1..D+3, 1 slot/day, capacity 50
        for d in range(1, 4):
            day = today + timedelta(days=d)
            session.add(
                InterviewSlot(
                    id="dddddddd-dddd-4ddd-8ddd-dddddddddd01" if d == 1 else str(uuid.uuid4()),
                    station_id=STATION_SPECS[2][0],
                    slot_start=datetime.combine(day, time(10, 0), tzinfo=CST),
                    slot_end=datetime.combine(day, time(12, 0), tzinfo=CST),
                    capacity=50,
                )
            )
        await session.flush()

        csv_path = os.path.join(os.path.dirname(__file__), "leads-100.csv")
        with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
            import csv

            rows = list(csv.DictReader(f))
        employee = {"id": EMP_IDS[0], "name": "张伟", "username": "zhang.wei"}
        result = await import_rows(session, rows, "csv", "leads-100.csv", employee)
        print("seed: import", {k: v for k, v in result.items() if k != "created_candidate_ids"})

        all_candidates = (
            (await session.execute(select(Candidate).order_by(Candidate.created_at, Candidate.id)))
            .scalars()
            .all()
        )
        loadtest = [c for c in all_candidates if c.source_channel == "seed-loadtest"]
        others = [c for c in all_candidates if c.source_channel != "seed-loadtest"]
        status_plan = (
            ["complete"] * 6
            + ["new"] * 8
            + ["collecting"] * 8
            + ["booked"] * 8
            + ["interviewed"] * 4
            + ["hired"] * 3
            + ["rejected"] * 3
            + ["handoff"] * 2
        )
        if len(others) != len(status_plan):
            raise RuntimeError(f"seed status plan mismatch: {len(others)} != {len(status_plan)}")

        now = datetime.now(timezone.utc)
        for c in loadtest:
            c.status = "complete"
        for c, status in zip(others, status_plan):
            c.status = status
            if status == "new":
                continue
            c.birth_ym = "1998-05"
            c.job_type = "fulltime"
            c.has_ebike = True
            c.start_text = "一周内"
            c.experience_text = "有 1 年配送经验"
            c.health_cert = "holding"
            c.interest_level = "high" if status not in ("hired", "rejected", "handoff") else "medium"
            c.screening_suggestion = "pass"
            c.conversation_summary = "求职者希望尽快入职，可自带电动车，健康证在有效期内。"
            c.ai_extracted = {
                "confidence": {"job_type": 0.95, "health_cert": 0.92},
                "screening_reasons": ["健康证在有效期内", "可一周内到岗"],
            }
            c.updated_at = now

        booked = [c for c in all_candidates if c.status == "booked"]
        for idx, c in enumerate(booked):
            station_id = STATION_SPECS[0][0] if idx < 4 else STATION_SPECS[1][0]
            slot = (
                await session.execute(
                    select(InterviewSlot)
                    .where(InterviewSlot.station_id == station_id)
                    .order_by(InterviewSlot.slot_start, InterviewSlot.id)
                    .limit(1)
                    .offset(idx % 4)
                )
            ).scalar_one_or_none()
            if slot is None:
                continue
            slot.booked_count += 1
            station = await session.get(Station, station_id)
            station.open_quota -= 1
            session.add(
                Booking(
                    id=str(uuid.uuid4()),
                    candidate_id=c.id,
                    station_id=station_id,
                    slot_id=slot.id,
                    slot_start=slot.slot_start,
                    slot_end=slot.slot_end,
                    status="booked",
                )
            )
        for c in all_candidates:
            if c.status == "rejected":
                session.add(
                    AuditLog(
                        actor_type="system",
                        actor_id="seed",
                        action="candidate.rejected",
                        resource_type="candidate",
                        resource_id=c.id,
                        reason="合成种子：资格不符",
                    )
                )
        await session.commit()
        print("seed: done, candidates =", len(all_candidates))


if __name__ == "__main__":
    asyncio.run(_seed())
