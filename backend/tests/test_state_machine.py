"""AC2 / AC9: 8x8 state machine, 16 legal and 48 illegal ordered pairs."""
from conftest import make_candidate, make_slot, make_station
from app.state_machine import all_pairs, can_transition, legal_pairs


async def test_pure_function_counts():
    assert len(all_pairs()) == 64
    assert len(legal_pairs()) == 16
    assert len(all_pairs()) - len(legal_pairs()) == 48


async def test_all_illegal_pairs_rejected_by_api(client, auth_headers):
    illegal = [(s, d) for s, d in all_pairs() if not can_transition(s, d)]
    assert len(illegal) == 48
    for src, dst in illegal:
        candidate_id = await make_candidate(status=src)
        response = await client.post(
            f"/api/v1/candidates/{candidate_id}/transitions",
            headers=auth_headers,
            json={"to_status": dst, "reason": "x" if dst == "rejected" else None},
        )
        assert response.status_code == 409, f"{src}->{dst}: {response.text}"
        assert set(response.json()) == {"code", "message"}


async def test_legal_pairs_via_transitions(client, auth_headers):
    special = {("complete", "booked"), ("booked", "complete")}
    checked = 0
    for src, dst in legal_pairs():
        if (src, dst) in special:
            continue
        candidate_id = await make_candidate(status=src)
        response = await client.post(
            f"/api/v1/candidates/{candidate_id}/transitions",
            headers=auth_headers,
            json={"to_status": dst, "reason": "x" if dst == "rejected" else None},
        )
        assert response.status_code == 200, f"{src}->{dst}: {response.text}"
        assert response.json()["status"] == dst
        checked += 1
    assert checked == 14


async def test_booking_entry_for_complete_to_booked(client, auth_headers):
    station_id = await make_station("并发测试站", quota=5)
    slot_id = await make_slot(station_id, capacity=5)
    candidate_id = await make_candidate(status="complete", station_id=station_id)

    forbidden = await client.post(
        f"/api/v1/candidates/{candidate_id}/transitions",
        headers=auth_headers,
        json={"to_status": "booked"},
    )
    assert forbidden.status_code == 409
    assert forbidden.json()["code"] == "BOOKING_REQUIRED"

    created = await client.post(
        "/api/v1/bookings",
        headers=auth_headers,
        json={"candidate_id": candidate_id, "station_id": station_id, "slot_id": slot_id},
    )
    assert created.status_code == 201
    assert created.json()["status"] == "booked"


async def test_leave_booked_via_cancel(client, auth_headers):
    station_id = await make_station("站点", quota=5)
    slot_id = await make_slot(station_id)
    candidate_id = await make_candidate(status="complete")
    booking = await client.post(
        "/api/v1/bookings",
        headers=auth_headers,
        json={"candidate_id": candidate_id, "station_id": station_id, "slot_id": slot_id},
    )
    assert booking.status_code == 201
    direct = await client.post(
        f"/api/v1/candidates/{candidate_id}/transitions",
        headers=auth_headers,
        json={"to_status": "complete"},
    )
    assert direct.status_code == 409
    assert direct.json()["code"] == "USE_CANCEL_BOOKING"
    cancelled = await client.post(
        f"/api/v1/bookings/{booking.json()['id']}/cancel",
        headers=auth_headers,
        json={"reason": "时间冲突"},
    )
    assert cancelled.status_code == 200
    detail = await client.get(f"/api/v1/candidates/{candidate_id}", headers=auth_headers)
    assert detail.json()["status"] == "complete"


async def test_rejected_requires_reason_and_terminal(client, auth_headers):
    candidate_id = await make_candidate(status="interviewed")
    no_reason = await client.post(
        f"/api/v1/candidates/{candidate_id}/transitions",
        headers=auth_headers,
        json={"to_status": "rejected"},
    )
    assert no_reason.status_code == 400
    assert no_reason.json()["code"] == "REASON_REQUIRED"
    ok = await client.post(
        f"/api/v1/candidates/{candidate_id}/transitions",
        headers=auth_headers,
        json={"to_status": "rejected", "reason": "技能不匹配"},
    )
    assert ok.status_code == 200
    again = await client.post(
        f"/api/v1/candidates/{candidate_id}/transitions",
        headers=auth_headers,
        json={"to_status": "hired"},
    )
    assert again.status_code == 409
    assert again.json()["code"] == "ILLEGAL_TRANSITION"
