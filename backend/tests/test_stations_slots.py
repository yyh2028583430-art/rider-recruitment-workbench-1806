"""Station recommendation, quota management, slots and schedules."""
from datetime import datetime, timedelta

from conftest import CST, make_booking, make_candidate, make_slot, make_station


async def test_station_crud_and_quota_audit(client, auth_headers):
    created = await client.post(
        "/api/v1/stations",
        headers=auth_headers,
        json={"name": "新站", "area_text": "新区/新路", "lat": 31.2, "lng": 121.4, "open_quota": 5},
    )
    assert created.status_code == 201
    station_id = created.json()["id"]
    patched = await client.patch(
        f"/api/v1/stations/{station_id}", headers=auth_headers, json={"open_quota": 9}
    )
    assert patched.json()["open_quota"] == 9
    audit = await client.get(
        f"/api/v1/audit-logs?action=station.update_quota&resource_id={station_id}",
        headers=auth_headers,
    )
    assert audit.json()["total"] == 1
    assert audit.json()["items"][0]["before"]["open_quota"] == 5


async def test_recommendation_sorts_by_distance_then_quota(client, auth_headers):
    far = await make_station("远站", quota=10, area_text="A", lat=31.0, lng=121.0)
    near = await make_station("近站", quota=2, area_text="B", lat=31.2304, lng=121.4737)
    await make_slot(near, capacity=3)
    result = await client.get(
        "/api/v1/stations/recommendations?lat=31.2304&lng=121.4737&limit=5",
        headers=auth_headers,
    )
    assert result.status_code == 200
    items = result.json()["items"]
    assert items[0]["station"]["id"] == near
    assert items[0]["distance_km"] == 0.0
    assert items[0]["available_slots"]
    assert {i["station"]["id"] for i in items} == {far, near}


async def test_duplicate_slot_rejected(client, auth_headers):
    station_id = await make_station("站点", quota=5)
    first = await client.post(
        "/api/v1/interview-slots",
        headers=auth_headers,
        json={
            "station_id": station_id,
            "slot_start": "2030-01-01T10:00:00+08:00",
            "slot_end": "2030-01-01T11:00:00+08:00",
            "capacity": 5,
        },
    )
    assert first.status_code == 201
    second = await client.post(
        "/api/v1/interview-slots",
        headers=auth_headers,
        json={
            "station_id": station_id,
            "slot_start": "2030-01-01T10:00:00+08:00",
            "slot_end": "2030-01-01T11:00:00+08:00",
            "capacity": 5,
        },
    )
    assert second.status_code == 409
    assert second.json()["code"] == "SLOT_EXISTS"


async def test_capacity_below_booked_rejected(client, auth_headers):
    station_id = await make_station("站点", quota=5)
    slot_id = await make_slot(station_id, capacity=2)
    candidate_id = await make_candidate(status="complete")
    await make_booking(candidate_id, station_id, slot_id)
    response = await client.patch(
        f"/api/v1/interview-slots/{slot_id}", headers=auth_headers, json={"capacity": 0}
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CAPACITY_BELOW_BOOKED"


async def test_schedule_day_and_week_views(client, auth_headers):
    station_id = await make_station("站点", quota=5)
    slot_id = await make_slot(station_id)
    candidate_id = await make_candidate(status="complete")
    await make_booking(candidate_id, station_id, slot_id)
    tomorrow = (datetime.now(CST).date() + timedelta(days=1)).isoformat()
    day = await client.get(
        f"/api/v1/schedules?view=day&date={tomorrow}", headers=auth_headers
    )
    assert day.status_code == 200
    assert len(day.json()["days"]) == 1
    assert len(day.json()["days"][0]["items"]) == 1
    week = await client.get("/api/v1/schedules?view=week", headers=auth_headers)
    assert len(week.json()["days"]) == 7
    assert week.json()["days"][0]["weekday"] == "周一"
