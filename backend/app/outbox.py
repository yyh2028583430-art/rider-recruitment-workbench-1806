import asyncio
import hashlib
import json
import time
from datetime import timedelta

import httpx
from sqlalchemy import select

from .config import settings
from .db import SessionLocal
from .models import (
    AuditLog,
    Outbox,
    WebhookAttempt,
    WebhookDelivery,
    WebhookEndpoint,
    utcnow,
)
from .security import webhook_signature

EVENT_TYPES = {
    "candidate.created",
    "candidate.updated",
    "candidate.completed",
    "booking.created",
    "booking.cancelled",
    "handoff.requested",
}

wakeup = asyncio.Event()


def notify_dispatch() -> None:
    wakeup.set()


def envelope(event_id: str, event_type: str, data: dict) -> dict:
    return {
        "id": event_id,
        "type": event_type,
        "occurred_at": utcnow().isoformat().replace("+00:00", "Z"),
        "idempotency_key": f"evt_{event_id}",
        "data": data,
    }


async def write_event(session, event_type: str, aggregate_type: str, aggregate_id: str, data: dict) -> Outbox:
    event_id = str(__import__("uuid").uuid4())
    row = Outbox(
        id=event_id,
        event_type=event_type,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        payload=envelope(event_id, event_type, data),
        idempotency_key=f"evt_{event_id}",
        status="queued",
        attempt_count=0,
        next_attempt_at=utcnow(),
    )
    session.add(row)
    await session.flush()
    return row


async def audit(
    session,
    actor_type: str,
    actor_id: str,
    action: str,
    resource_type: str,
    resource_id: str,
    reason: str | None = None,
    before: dict | None = None,
    after: dict | None = None,
    metadata: dict | None = None,
) -> AuditLog:
    row = AuditLog(
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        reason=reason,
        before=before,
        after=after,
        meta=metadata or {},
    )
    session.add(row)
    await session.flush()
    return row


async def dispatch_due(session, client: httpx.AsyncClient | None = None) -> dict:
    """Create deliveries for queued events, then attempt due deliveries.

    A caller-supplied httpx client is used when present (tests use MockTransport).
    """
    created = 0
    endpoints = (
        (await session.execute(select(WebhookEndpoint).where(WebhookEndpoint.active.is_(True))))
        .scalars()
        .all()
    )
    queued = (
        (await session.execute(select(Outbox).where(Outbox.status == "queued")))
        .scalars()
        .all()
    )
    for event in queued:
        for ep in endpoints:
            if ep.event_types is None or event.event_type in ep.event_types:
                exists = (
                    await session.execute(
                        select(WebhookDelivery.id).where(
                            WebhookDelivery.outbox_id == event.id,
                            WebhookDelivery.endpoint_id == ep.id,
                        )
                    )
                ).first()
                if not exists:
                    session.add(
                        WebhookDelivery(
                            outbox_id=event.id,
                            endpoint_id=ep.id,
                            idempotency_key=event.idempotency_key,
                            status="pending",
                            attempt_count=0,
                            next_attempt_at=utcnow(),
                        )
                    )
                    created += 1
    if created:
        await session.commit()

    rows = (
        (
            await session.execute(
                select(WebhookDelivery)
                .where(
                    WebhookDelivery.status == "pending",
                    WebhookDelivery.next_attempt_at <= utcnow(),
                )
                .order_by(WebhookDelivery.next_attempt_at, WebhookDelivery.id)
                .with_for_update(skip_locked=True)
                .limit(20)
            )
        )
        .scalars()
        .all()
    )

    owns_client = client is None
    if owns_client:
        client = httpx.AsyncClient(timeout=settings.webhook_timeout_seconds)
    succeeded = failed = attempted = 0
    try:
        for delivery in rows:
            event = await session.get(Outbox, delivery.outbox_id)
            ep = await session.get(WebhookEndpoint, delivery.endpoint_id)
            if event is None or ep is None:
                delivery.status = "failed"
                delivery.last_error = "missing event or endpoint"
                await session.commit()
                continue
            raw = json.dumps(event.payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            ts = int(time.time())
            headers = {
                "Content-Type": "application/json; charset=utf-8",
                "User-Agent": "recruit1806-webhook/1.0",
                "X-Event-Id": event.id,
                "X-Event-Type": event.event_type,
                "X-Idempotency-Key": event.idempotency_key,
                "X-Timestamp": str(ts),
                "X-Signature": webhook_signature(ep.secret, ts, raw),
            }
            start = time.monotonic()
            status_code = None
            error = None
            excerpt = None
            try:
                resp = await client.post(ep.url, content=raw, headers=headers)
                status_code = resp.status_code
                excerpt = resp.text[:500]
            except Exception as exc:  # network failures are retryable
                error = str(exc)[:500]
            duration_ms = int((time.monotonic() - start) * 1000)
            attempt_no = delivery.attempt_count + 1
            session.add(
                WebhookAttempt(
                    delivery_id=delivery.id,
                    attempt_no=attempt_no,
                    request_headers=headers,
                    request_body_sha256=hashlib.sha256(raw).hexdigest(),
                    http_status=status_code,
                    response_excerpt=excerpt,
                    error=error,
                    duration_ms=duration_ms,
                )
            )
            attempted += 1
            ok = status_code is not None and 200 <= status_code < 300
            delivery.attempt_count = attempt_no
            if ok:
                delivery.status = "success"
                delivery.http_status = status_code
                delivery.delivered_at = utcnow()
                delivery.last_error = None
                succeeded += 1
            else:
                delivery.last_error = error or f"HTTP {status_code}"
                if delivery.attempt_count >= settings.webhook_max_attempts:
                    delivery.status = "failed"
                    failed += 1
                else:
                    delay = settings.webhook_retry_base_seconds * (2 ** (attempt_no - 1))
                    delivery.next_attempt_at = utcnow() + timedelta(seconds=delay)
            await session.commit()

            remaining = (
                await session.execute(
                    select(WebhookDelivery.status).where(
                        WebhookDelivery.outbox_id == event.id,
                        WebhookDelivery.status != "success",
                    )
                )
            ).scalars().all()
            if not remaining:
                event.status = "delivered"
                event.delivered_at = utcnow()
            elif all(s == "failed" for s in remaining):
                event.status = "failed"
            await session.commit()
    finally:
        if owns_client:
            await client.aclose()
    return {"created_deliveries": created, "attempted": attempted, "succeeded": succeeded, "failed": failed}


async def dispatcher_loop() -> None:
    while True:
        try:
            async with SessionLocal() as session:
                await dispatch_due(session)
        except Exception:
            pass
        wakeup.clear()
        try:
            await asyncio.wait_for(wakeup.wait(), timeout=settings.webhook_poll_interval_seconds)
        except asyncio.TimeoutError:
            pass
