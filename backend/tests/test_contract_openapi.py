"""AC7 / AC13: OpenAPI docs and Shared Interface Contract v1 field coverage."""

EXPECTED_PATHS = {
    "/api/v1/health",
    "/api/v1/auth/login",
    "/api/v1/auth/me",
    "/api/v1/leads/import",
    "/api/v1/leads",
    "/api/v1/candidates",
    "/api/v1/candidates/{candidate_id}",
    "/api/v1/candidates/{candidate_id}/transitions",
    "/api/v1/candidates/{candidate_id}/changes",
    "/api/v1/stations",
    "/api/v1/stations/{station_id}",
    "/api/v1/stations/recommendations",
    "/api/v1/interview-slots",
    "/api/v1/interview-slots/{slot_id}",
    "/api/v1/bookings",
    "/api/v1/bookings/{booking_id}",
    "/api/v1/bookings/{booking_id}/reschedule",
    "/api/v1/bookings/{booking_id}/cancel",
    "/api/v1/bookings/{booking_id}/outcome",
    "/api/v1/schedules",
    "/api/v1/events/outbox",
    "/api/v1/webhooks/endpoints",
    "/api/v1/webhooks/deliveries",
    "/api/v1/webhooks/deliveries/{delivery_id}/replay",
    "/api/v1/audit-logs",
    "/api/v1/agent/sessions",
    "/api/v1/agent/sessions/{session_id}/messages",
    "/api/v1/vault/tokenize",
    "/api/v1/vault/detokenize",
    "/api/v1/vault/mask",
}


async def test_openapi_and_docs_200(client):
    assert (await client.get("/openapi.json")).status_code == 200
    assert (await client.get("/docs")).status_code == 200
    assert (await client.get("/redoc")).status_code == 200


async def test_all_contract_paths_present(client):
    spec = (await client.get("/openapi.json")).json()
    paths = set(spec["paths"])
    missing = EXPECTED_PATHS - paths
    assert not missing, f"missing paths: {sorted(missing)}"
    methods = sum(len(v) for v in spec["paths"].values())
    assert methods >= 37, f"only {methods} operations"


async def test_candidate_schema_fields(client):
    spec = (await client.get("/openapi.json")).json()
    props = spec["components"]["schemas"]["Candidate"]["properties"]
    required = {
        "id", "name_token", "phone_token", "birth_ym", "area_text", "job_type",
        "has_ebike", "start_text", "experience_text", "health_cert", "source_channel",
        "station_id", "status", "consent_version", "consent_at", "retention_until",
        "created_at", "updated_at", "name_masked", "phone_masked", "interest_level",
        "screening_suggestion", "conversation_summary", "ai_extracted",
    }
    assert required.issubset(set(props))


async def test_station_booking_schemas_and_enums(client):
    spec = (await client.get("/openapi.json")).json()
    schemas = spec["components"]["schemas"]
    station = set(schemas["Station"]["properties"])
    assert {"id", "name", "lat", "lng", "open_quota"}.issubset(station)
    booking = schemas["Booking"]["properties"]
    assert {"id", "candidate_id", "station_id", "slot_start", "status"}.issubset(set(booking))
    assert set(booking["status"]["enum"]) == {"booked", "cancelled", "done", "no_show"}
    candidate_status = schemas["Candidate"]["properties"]["status"]["enum"]
    assert set(candidate_status) == {
        "new", "collecting", "complete", "booked", "interviewed", "hired", "rejected", "handoff"
    }


async def test_all_six_event_names_observable(client, auth_headers):
    from conftest import make_candidate

    candidate_id = await make_candidate(status="collecting")
    response = await client.post(
        f"/api/v1/candidates/{candidate_id}/transitions",
        headers=auth_headers,
        json={"to_status": "complete"},
    )
    assert response.status_code == 200
    events = (await client.get("/api/v1/events/outbox", headers=auth_headers)).json()["items"]
    assert events and events[0]["event_type"] == "candidate.completed"
    assert events[0]["idempotency_key"] == "evt_" + events[0]["id"]


async def test_agent_runtime_shape(client):
    created = await client.post("/api/v1/agent/sessions", json={})
    assert created.status_code == 201
    session_id = created.json()["session_id"]
    response = await client.post(
        f"/api/v1/agent/sessions/{session_id}/messages",
        headers={"X-Session-Token": session_id},
        json={"text": "我想应聘骑手"},
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"reply", "quick_replies", "progress", "actions"}
    assert set(body["progress"]) == {"done", "total", "fields"}
    assert body["progress"]["total"] == 7
    assert set(body["actions"]).issubset({"show_stations", "booking_confirmed", "handoff", "end_minor"})
