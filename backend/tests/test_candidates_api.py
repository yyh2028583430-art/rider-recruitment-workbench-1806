"""AC5 / AC12: masked list, tracked field edits, reason-gated actions."""
from conftest import make_candidate, make_slot, make_station


async def test_list_returns_only_masked_phone(client, auth_headers):
    await make_candidate(status="complete")
    data = (await client.get("/api/v1/candidates", headers=auth_headers)).json()
    assert data["total"] == 1
    item = data["items"][0]
    assert "phone" not in item
    assert item["phone_masked"] == "199****0001"


async def test_detail_includes_active_booking(client, auth_headers):
    station_id = await make_station("站点", quota=5)
    slot_id = await make_slot(station_id)
    candidate_id = await make_candidate(status="complete")
    await client.post(
        "/api/v1/bookings",
        headers=auth_headers,
        json={"candidate_id": candidate_id, "station_id": station_id, "slot_id": slot_id},
    )
    detail = await client.get(f"/api/v1/candidates/{candidate_id}", headers=auth_headers)
    assert detail.status_code == 200
    booking = detail.json()["active_booking"]
    assert booking and booking["status"] == "booked"
    assert booking["station_name"] == "站点"


async def test_patch_tracks_changes(client, auth_headers):
    candidate_id = await make_candidate(status="complete")
    response = await client.patch(
        f"/api/v1/candidates/{candidate_id}",
        headers=auth_headers,
        json={"fields": {"has_ebike": True, "health_cert": "holding"}, "reason": "电话补充"},
    )
    assert response.status_code == 200
    assert len(response.json()["changes"]) == 2
    changes = (await client.get(
        f"/api/v1/candidates/{candidate_id}/changes", headers=auth_headers
    )).json()
    assert changes["total"] == 2
    assert {c["field_name"] for c in changes["items"]} == {"has_ebike", "health_cert"}
    assert changes["items"][0]["changed_by_name"] == "张伟"


async def test_patch_no_change_emits_no_event(client, auth_headers):
    candidate_id = await make_candidate(status="complete")
    response = await client.patch(
        f"/api/v1/candidates/{candidate_id}",
        headers=auth_headers,
        json={"fields": {"job_type": "undecided"}},
    )
    assert response.json()["changes"] == []
    events = (await client.get("/api/v1/events/outbox", headers=auth_headers)).json()["items"]
    assert events == []


async def test_patch_non_editable_rejected(client, auth_headers):
    candidate_id = await make_candidate(status="complete")
    response = await client.patch(
        f"/api/v1/candidates/{candidate_id}",
        headers=auth_headers,
        json={"fields": {"status": "hired"}},
    )
    assert response.status_code == 400
    assert response.json()["code"] == "FIELD_NOT_EDITABLE"


async def test_search_filters_by_masked_and_area(client, auth_headers):
    await make_candidate(status="complete")
    assert (await client.get(
        "/api/v1/candidates?q=199", headers=auth_headers
    )).json()["total"] == 1
    assert (await client.get(
        "/api/v1/candidates?q=not-match", headers=auth_headers
    )).json()["total"] == 0
    assert (await client.get(
        "/api/v1/candidates?status=complete", headers=auth_headers
    )).json()["total"] == 1
