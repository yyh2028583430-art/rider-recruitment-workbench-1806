import secrets
import uuid
from urllib.parse import urlparse

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select

from ..db import get_db
from ..errors import AppError
from ..models import AuditLog, Outbox, WebhookDelivery, WebhookEndpoint, utcnow
from ..outbox import audit, notify_dispatch
from ..security import current_employee

router = APIRouter(tags=["webhooks", "audit"])

EVENT_NAMES = {
    "candidate.created",
    "candidate.updated",
    "candidate.completed",
    "booking.created",
    "booking.cancelled",
    "handoff.requested",
}


class EndpointIn(BaseModel):
    url: str
    secret: str | None = None
    event_types: list[str] | None = None
    description: str | None = None


@router.get("/events/outbox", summary="Outbox event list")
async def list_outbox(
    event_type: str | None = None,
    aggregate_id: str | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
    session=Depends(get_db),
    employee=Depends(current_employee),
):
    query = select(Outbox)
    if event_type:
        query = query.where(Outbox.event_type == event_type)
    if aggregate_id:
        query = query.where(Outbox.aggregate_id == aggregate_id)
    if status:
        query = query.where(Outbox.status == status)
    total = len((await session.execute(query)).scalars().all())
    rows = (
        await session.execute(
            query.order_by(Outbox.created_at.desc(), Outbox.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    items = [
        {
            "id": r.id,
            "event_type": r.event_type,
            "aggregate_type": r.aggregate_type,
            "aggregate_id": r.aggregate_id,
            "payload": r.payload,
            "idempotency_key": r.idempotency_key,
            "status": r.status,
            "attempt_count": r.attempt_count,
            "created_at": r.created_at,
            "delivered_at": r.delivered_at,
        }
        for r in rows
    ]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/webhooks/endpoints", summary="List webhook endpoints")
async def list_endpoints(session=Depends(get_db), employee=Depends(current_employee)):
    rows = (await session.execute(select(WebhookEndpoint).order_by(WebhookEndpoint.created_at))).scalars().all()
    items = [
        {
            "id": r.id,
            "url": r.url,
            "event_types": r.event_types,
            "active": r.active,
            "description": r.description,
            "secret_masked": r.secret[:4] + "…" + r.secret[-4:],
            "created_at": r.created_at,
        }
        for r in rows
    ]
    return {"items": items}


@router.post("/webhooks/endpoints", status_code=201, summary="Register webhook endpoint")
async def create_endpoint(
    payload: EndpointIn, session=Depends(get_db), employee=Depends(current_employee)
):
    parsed = urlparse(payload.url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise AppError(400, "VALIDATION_ERROR", "url must be http/https")
    if payload.event_types is not None:
        if not set(payload.event_types).issubset(EVENT_NAMES):
            raise AppError(400, "VALIDATION_ERROR", "Unknown event type")
    secret = payload.secret or secrets.token_hex(32)
    if len(secret) < 8:
        raise AppError(400, "VALIDATION_ERROR", "secret too short")
    endpoint = WebhookEndpoint(
        id=str(uuid.uuid4()),
        url=payload.url,
        secret=secret,
        event_types=payload.event_types,
        active=True,
        description=payload.description,
    )
    session.add(endpoint)
    await audit(
        session,
        "employee",
        employee.get("id", "system"),
        "webhook_endpoint.create",
        "webhook_endpoint",
        endpoint.id,
    )
    await session.commit()
    notify_dispatch()
    return {
        "id": endpoint.id,
        "url": endpoint.url,
        "secret": secret,
        "event_types": endpoint.event_types,
        "active": endpoint.active,
        "description": endpoint.description,
        "created_at": endpoint.created_at,
    }


@router.get("/webhooks/deliveries", summary="Webhook delivery list")
async def list_deliveries(
    status: str | None = None,
    outbox_id: str | None = None,
    endpoint_id: str | None = None,
    page: int = 1,
    page_size: int = 20,
    session=Depends(get_db),
    employee=Depends(current_employee),
):
    query = select(WebhookDelivery)
    if status:
        query = query.where(WebhookDelivery.status == status)
    if outbox_id:
        query = query.where(WebhookDelivery.outbox_id == outbox_id)
    if endpoint_id:
        query = query.where(WebhookDelivery.endpoint_id == endpoint_id)
    total = len((await session.execute(query)).scalars().all())
    rows = (
        await session.execute(
            query.order_by(WebhookDelivery.created_at.desc(), WebhookDelivery.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    items = []
    for r in rows:
        event = await session.get(Outbox, r.outbox_id)
        items.append(
            {
                "id": r.id,
                "outbox_id": r.outbox_id,
                "event_type": event.event_type if event else None,
                "endpoint_id": r.endpoint_id,
                "idempotency_key": r.idempotency_key,
                "status": r.status,
                "attempt_count": r.attempt_count,
                "http_status": r.http_status,
                "last_error": r.last_error,
                "next_attempt_at": r.next_attempt_at,
                "created_at": r.created_at,
                "updated_at": r.updated_at,
                "delivered_at": r.delivered_at,
            }
        )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.post("/webhooks/deliveries/{delivery_id}/replay", status_code=202, summary="Replay delivery")
async def replay(
    delivery_id: str, session=Depends(get_db), employee=Depends(current_employee)
):
    delivery = await session.get(WebhookDelivery, delivery_id)
    if delivery is None:
        raise AppError(404, "DELIVERY_NOT_FOUND", "Delivery not found")
    delivery.status = "pending"
    delivery.next_attempt_at = utcnow()
    await audit(
        session,
        "employee",
        employee.get("id", "system"),
        "webhook_delivery.replay",
        "webhook_delivery",
        delivery.id,
    )
    await session.commit()
    notify_dispatch()
    return {
        "delivery_id": delivery.id,
        "status": "pending",
        "idempotency_key": delivery.idempotency_key,
    }


@router.get("/audit-logs", summary="Audit log list")
async def audit_logs(
    action: str | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    actor_id: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    page: int = 1,
    page_size: int = 20,
    session=Depends(get_db),
    employee=Depends(current_employee),
):
    query = select(AuditLog)
    if action:
        query = query.where(AuditLog.action == action)
    if resource_type:
        query = query.where(AuditLog.resource_type == resource_type)
    if resource_id:
        query = query.where(AuditLog.resource_id == resource_id)
    if actor_id:
        query = query.where(AuditLog.actor_id == actor_id)
    if date_from:
        query = query.where(AuditLog.created_at >= date_from)
    if date_to:
        query = query.where(AuditLog.created_at <= date_to)
    total = len((await session.execute(query)).scalars().all())
    rows = (
        await session.execute(
            query.order_by(AuditLog.created_at.desc(), AuditLog.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    items = [
        {
            "id": r.id,
            "actor_type": r.actor_type,
            "actor_id": r.actor_id,
            "action": r.action,
            "resource_type": r.resource_type,
            "resource_id": r.resource_id,
            "reason": r.reason,
            "before": r.before,
            "after": r.after,
            "metadata": r.meta,
            "created_at": r.created_at,
        }
        for r in rows
    ]
    return {"items": items, "total": total, "page": page, "page_size": page_size}
