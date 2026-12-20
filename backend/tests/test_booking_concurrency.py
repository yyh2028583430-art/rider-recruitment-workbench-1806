"""AC3 / AC10: 50 concurrent bookings for the last 5 seats, no overselling."""
import asyncio

from conftest import make_candidate, make_slot, make_station


async def test_50_concurrent_bookings_no_oversell(client, auth_headers):
    station_id = await make_station("并发测试站", quota=5)
    slot_id = await make_slot(station_id, capacity=50)
    candidate_ids = [
        await make_candidate(status="complete", source_channel="seed-loadtest")
        for _ in range(50)
    ]

    async def attempt(candidate_id):
        return (
            await client.post(
                "/api/v1/bookings",
                headers=auth_headers,
                json={"candidate_id": candidate_id, "station_id": station_id, "slot_id": slot_id},
            )
        ).status_code

    statuses = await asyncio.gather(*[attempt(cid) for cid in candidate_ids])
    assert statuses.count(201) == 5, statuses
    assert statuses.count(409) == 45, statuses

    from app.db import SessionLocal
    from app.models import InterviewSlot, Station

    async with SessionLocal() as session:
        station = await session.get(Station, station_id)
        slot = await session.get(InterviewSlot, slot_id)
        assert station.open_quota == 0
        assert slot.booked_count == 5
        assert slot.booked_count <= slot.capacity


async def test_duplicate_active_booking_rejected(client, auth_headers):
    station_id = await make_station("站点", quota=5)
    slot_id = await make_slot(station_id)
    candidate_id = await make_candidate(status="complete")
    first = await client.post(
        "/api/v1/bookings",
        headers=auth_headers,
        json={"candidate_id": candidate_id, "station_id": station_id, "slot_id": slot_id},
    )
    assert first.status_code == 201
    second = await client.post(
        "/api/v1/bookings",
        headers=auth_headers,
        json={"candidate_id": candidate_id, "station_id": station_id, "slot_id": slot_id},
    )
    assert second.status_code == 409
    assert second.json()["code"] in {"ALREADY_BOOKED", "ILLEGAL_TRANSITION"}


async def test_quota_exhausted_error_code(client, auth_headers):
    station_id = await make_station("小站", quota=0)
    slot_id = await make_slot(station_id)
    candidate_id = await make_candidate(status="complete")
    response = await client.post(
        "/api/v1/bookings",
        headers=auth_headers,
        json={"candidate_id": candidate_id, "station_id": station_id, "slot_id": slot_id},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "QUOTA_EXHAUSTED"


async def test_outcome_no_show_releases_candidate_not_quota(client, auth_headers):
    station_id = await make_station("站点", quota=5)
    slot_id = await make_slot(station_id)
    candidate_id = await make_candidate(status="complete")
    booking = await client.post(
        "/api/v1/bookings",
        headers=auth_headers,
        json={"candidate_id": candidate_id, "station_id": station_id, "slot_id": slot_id},
    )
    outcome = await client.post(
        f"/api/v1/bookings/{booking.json()['id']}/outcome",
        headers=auth_headers,
        json={"outcome": "no_show"},
    )
    assert outcome.status_code == 200
    assert outcome.json()["status"] == "no_show"
    detail = await client.get(f"/api/v1/candidates/{candidate_id}", headers=auth_headers)
    assert detail.json()["status"] == "complete"
