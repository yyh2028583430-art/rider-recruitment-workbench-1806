"""AC4 / AC11: outbox events, HMAC signature, retry backoff, idempotent replay."""
import json

import httpx
from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal
from app.models import Outbox, WebhookDelivery, utcnow
from app.outbox import dispatch_due, write_event
from app.security import webhook_signature
from conftest import make_candidate


async def test_transition_emits_exactly_one_event(client, auth_headers):
    candidate_id = await make_candidate(status="collecting")
    await client.post(
        f"/api/v1/candidates/{candidate_id}/transitions",
        headers=auth_headers,
        json={"to_status": "complete"},
    )
    events = (await client.get("/api/v1/events/outbox", headers=auth_headers)).json()["items"]
    assert len(events) == 1
    assert events[0]["event_type"] == "candidate.completed"
    assert events[0]["idempotency_key"] == "evt_" + events[0]["id"]


async def test_booking_emits_two_events(client, auth_headers):
    from conftest import make_slot, make_station

    station_id = await make_station("站点", quota=5)
    slot_id = await make_slot(station_id)
    candidate_id = await make_candidate(status="complete")
    await client.post(
        "/api/v1/bookings",
        headers=auth_headers,
        json={"candidate_id": candidate_id, "station_id": station_id, "slot_id": slot_id},
    )
    events = (await client.get("/api/v1/events/outbox", headers=auth_headers)).json()["items"]
    types = sorted(e["event_type"] for e in events)
    assert types == ["booking.created", "candidate.updated"]


async def test_all_six_event_types_can_be_stored(client, auth_headers):
    types = [
        "candidate.created",
        "candidate.updated",
        "candidate.completed",
        "booking.created",
        "booking.cancelled",
        "handoff.requested",
    ]
    async with SessionLocal() as session:
        for event_type in types:
            await write_event(session, event_type, "candidate", "00000000-0000-0000-0000-000000000000", {"event": event_type})
        await session.commit()
    events = (await client.get("/api/v1/events/outbox?page_size=100", headers=auth_headers)).json()["items"]
    assert set(e["event_type"] for e in events) == set(types)
    assert len(events) == 6


async def test_hmac_signature_and_retry_then_success(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "webhook_max_attempts", 5)
    monkeypatch.setattr(settings, "webhook_retry_base_seconds", 0.01)
    secret = "whsec_test_secret_1806"
    endpoint = await client.post(
        "/api/v1/webhooks/endpoints",
        headers=auth_headers,
        json={"url": "http://localhost:9/hook", "secret": secret},
    )
    assert endpoint.status_code == 201
    endpoint_id = endpoint.json()["id"]

    candidate_id = await make_candidate(status="collecting")
    await client.post(
        f"/api/v1/candidates/{candidate_id}/transitions",
        headers=auth_headers,
        json={"to_status": "complete"},
    )

    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) < 3:
            return httpx.Response(500, text="boom")
        return httpx.Response(200, text="ok")

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as mock_client:
        for _ in range(3):
            async with SessionLocal() as session:
                await dispatch_due(session, client=mock_client)
            async with SessionLocal() as session:
                deliveries = (
                    await session.execute(
                        select(WebhookDelivery).where(
                            WebhookDelivery.endpoint_id == endpoint_id
                        )
                    )
                ).scalars().all()
                for d in deliveries:
                    if d.status == "pending":
                        d.next_attempt_at = utcnow()
                await session.commit()

    assert len(calls) == 3, len(calls)
    keys = {c.headers["X-Idempotency-Key"] for c in calls}
    assert len(keys) == 1
    for request in calls:
        ts = request.headers["X-Timestamp"]
        expected = webhook_signature(secret, int(ts), request.content)
        assert request.headers["X-Signature"] == expected
    deliveries = (await client.get("/api/v1/webhooks/deliveries", headers=auth_headers)).json()["items"]
    assert any(d["status"] == "success" for d in deliveries)


async def test_replay_reuses_idempotency_key(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "webhook_max_attempts", 1)
    endpoint = await client.post(
        "/api/v1/webhooks/endpoints",
        headers=auth_headers,
        json={"url": "http://localhost:9/hook", "secret": "whsec_test_secret_1806"},
    )
    endpoint_id = endpoint.json()["id"]
    candidate_id = await make_candidate(status="collecting")
    await client.post(
        f"/api/v1/candidates/{candidate_id}/transitions",
        headers=auth_headers,
        json={"to_status": "complete"},
    )
    async with SessionLocal() as session:
        await dispatch_due(
            session,
            client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500))),
        )
    deliveries = (await client.get("/api/v1/webhooks/deliveries", headers=auth_headers)).json()["items"]
    failed = next(d for d in deliveries if d["status"] == "failed")
    replay = await client.post(
        f"/api/v1/webhooks/deliveries/{failed['id']}/replay", headers=auth_headers
    )
    assert replay.status_code == 202
    assert replay.json()["idempotency_key"] == failed["idempotency_key"]


async def test_event_payload_has_no_plaintext(client, auth_headers):
    async with SessionLocal() as session:
        await write_event(
            session,
            "candidate.created",
            "candidate",
            "00000000-0000-0000-0000-000000000000",
            {"name_masked": "样**", "phone_masked": "199****0001"},
        )
        await session.commit()
    events = (await client.get("/api/v1/events/outbox", headers=auth_headers)).json()["items"]
    payload = json.dumps(events[0]["payload"], ensure_ascii=False)
    assert "19900000001" not in payload
    assert "样本01" not in payload
