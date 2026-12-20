import csv
import io
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, Form, UploadFile
from openpyxl import load_workbook
from pydantic import BaseModel
from sqlalchemy import select

from ..db import get_db
from ..errors import AppError
from ..models import Candidate, Lead, LeadImportBatch, Station, VaultToken
from ..outbox import audit, notify_dispatch, write_event
from ..security import current_employee
from ..services import (
    assign_station,
    mask_value,
    normalize_name,
    normalize_phone,
    token_for,
)

router = APIRouter(prefix="/leads", tags=["leads"])

MAX_FILE_SIZE = 2 * 1024 * 1024


class LeadIn(BaseModel):
    name: str
    phone: str
    area_text: str | None = None
    intended_station: str | None = None
    source_channel: str | None = None


class LeadsBatchIn(BaseModel):
    source_channel: str = "api"
    leads: list[LeadIn]


def _parse_csv(content: bytes) -> list[dict]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise AppError(400, "INVALID_FILE", "CSV must be UTF-8")
    reader = csv.DictReader(io.StringIO(text))
    fields = reader.fieldnames or []
    if "name" not in fields or "phone" not in fields:
        raise AppError(400, "INVALID_FILE", "CSV header must include name,phone")
    return list(reader)


def _parse_xlsx(content: bytes) -> list[dict]:
    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception:
        raise AppError(400, "INVALID_FILE", "Cannot parse xlsx")
    ws = wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        raise AppError(400, "EMPTY_FILE", "xlsx has no rows")
    header = [str(v).strip() if v is not None else "" for v in rows[0]]
    if "name" not in header or "phone" not in header:
        raise AppError(400, "INVALID_FILE", "xlsx header must include name,phone")
    out = []
    for row in rows[1:]:
        out.append({header[i]: row[i] for i in range(min(len(header), len(row)))})
    wb.close()
    return out


async def import_rows(session, rows: list[dict], source: str, filename: str | None, employee: dict) -> dict:
    if not rows:
        raise AppError(400, "EMPTY_FILE", "No data rows")
    counts = {"station": 0, "region": 0, "round_robin": 0, "unassigned": 0}
    received = imported = duplicates = invalid = 0
    created_ids: list[str] = []
    batch = LeadImportBatch(
        id=str(uuid.uuid4()),
        filename=filename,
        source=source,
        received=len(rows),
        imported=0,
        duplicates=0,
        invalid=0,
        created_by=employee.get("id"),
    )
    session.add(batch)
    await session.flush()

    seen: set[str] = set()
    for row in rows:
        received += 1
        try:
            raw_name = row.get("name") or ""
            raw_phone = row.get("phone") or ""
            name = normalize_name(str(raw_name))
            phone = normalize_phone(str(raw_phone))
        except AppError:
            invalid += 1
            continue
        phone_token = token_for("phone", phone)
        name_token = token_for("name", name)
        for kind, value, token in (("phone", phone, phone_token), ("name", name, name_token)):
            if await session.get(VaultToken, token) is None:
                session.add(VaultToken(token=token, type=kind, value=value))
        if phone_token in seen or (
            await session.execute(select(Lead.id).where(Lead.phone_token == phone_token))
        ).first():
            duplicates += 1
            continue
        seen.add(phone_token)

        area_text = row.get("area_text") or None
        intended = row.get("intended_station") or None
        source_channel = row.get("source_channel") or "channel_import"
        station_id, rule, region_text = await assign_station(session, intended, area_text)
        counts[rule] += 1

        lead = Lead(
            id=str(uuid.uuid4()),
            name_token=name_token,
            phone_token=phone_token,
            area_text=str(area_text) if area_text else None,
            intended_station_text=str(intended) if intended else None,
            station_id=station_id,
            assignment_rule=rule,
            source_channel=str(source_channel),
            region_text=region_text,
            batch_id=batch.id,
        )
        session.add(lead)
        await session.flush()

        consent_at = datetime.now(timezone.utc)
        candidate = Candidate(
            id=str(uuid.uuid4()),
            name_token=name_token,
            phone_token=phone_token,
            name_masked=mask_value("name", name),
            phone_masked=mask_value("phone", phone),
            area_text=str(area_text) if area_text else None,
            source_channel=str(source_channel),
            station_id=station_id,
            status="new",
            lead_id=lead.id,
            consent_version="v1",
            consent_at=consent_at,
            retention_until=consent_at + timedelta(days=180),
            ai_extracted={},
        )
        session.add(candidate)
        await session.flush()
        lead.candidate_id = candidate.id
        await write_event(
            session,
            "candidate.created",
            "candidate",
            candidate.id,
            {
                "candidate_id": candidate.id,
                "status": "new",
                "source_channel": source_channel,
                "station_id": station_id,
                "name_masked": candidate.name_masked,
                "phone_masked": candidate.phone_masked,
                "created_at": candidate.created_at.isoformat().replace("+00:00", "Z"),
            },
        )
        await audit(
            session,
            "employee",
            employee.get("id", "system"),
            "lead.import",
            "lead",
            lead.id,
            metadata={"phone_token": phone_token, "rule": rule},
        )
        created_ids.append(candidate.id)
        imported += 1

    batch.received = received
    batch.imported = imported
    batch.duplicates = duplicates
    batch.invalid = invalid
    await session.commit()
    notify_dispatch()
    return {
        "batch_id": batch.id,
        "source": source,
        "received": received,
        "imported": imported,
        "duplicates": duplicates,
        "invalid": invalid,
        "assigned_by_rule": counts,
        "created_candidate_ids": created_ids,
    }


@router.post("/import", summary="Import leads from CSV/XLSX")
async def import_file(
    file: UploadFile = File(...),
    source_channel: str | None = Form(default=None),
    session=Depends(get_db),
    employee=Depends(current_employee),
):
    content = await file.read()
    if len(content) > MAX_FILE_SIZE:
        raise AppError(413, "FILE_TOO_LARGE", "File exceeds 2 MB")
    filename = file.filename or ""
    if filename.lower().endswith(".csv"):
        rows = _parse_csv(content)
    elif filename.lower().endswith(".xlsx"):
        rows = _parse_xlsx(content)
    else:
        raise AppError(400, "INVALID_FILE", "Only .csv and .xlsx are supported")
    if source_channel:
        for row in rows:
            row["source_channel"] = source_channel
    return await import_rows(session, rows, "csv" if filename.lower().endswith(".csv") else "xlsx", filename, employee)


@router.post("", summary="Import leads from JSON")
async def import_json(payload: LeadsBatchIn, session=Depends(get_db), employee=Depends(current_employee)):
    rows = [
        {
            "name": item.name,
            "phone": item.phone,
            "area_text": item.area_text,
            "intended_station": item.intended_station,
            "source_channel": item.source_channel or payload.source_channel,
        }
        for item in payload.leads
    ]
    if len(rows) > 1000:
        raise AppError(400, "VALIDATION_ERROR", "leads exceeds 1000")
    return await import_rows(session, rows, "api", None, employee)


@router.get("", summary="List leads")
async def list_leads(
    page: int = 1,
    page_size: int = 20,
    source_channel: str | None = None,
    station_id: str | None = None,
    assignment_rule: str | None = None,
    session=Depends(get_db),
    employee=Depends(current_employee),
):
    if page < 1 or not 1 <= page_size <= 100:
        raise AppError(400, "VALIDATION_ERROR", "Invalid pagination")
    q = select(Lead)
    if source_channel:
        q = q.where(Lead.source_channel == source_channel)
    if station_id:
        q = q.where(Lead.station_id == station_id)
    if assignment_rule:
        q = q.where(Lead.assignment_rule == assignment_rule)
    total = len((await session.execute(q)).scalars().all())
    rows = (await session.execute(q.order_by(Lead.created_at.desc(), Lead.id).offset((page - 1) * page_size).limit(page_size))).scalars().all()
    station_names = {}
    for row in rows:
        if row.station_id and row.station_id not in station_names:
            station = await session.get(Station, row.station_id)
            station_names[row.station_id] = station.name if station else None
    items = [
        {
            "id": r.id,
            "name_token": r.name_token,
            "phone_token": r.phone_token,
            "name_masked": mask_value("name", ""),
            "phone_masked": mask_value("phone", r.phone_token),
            "area_text": r.area_text,
            "intended_station_text": r.intended_station_text,
            "station_id": r.station_id,
            "station_name": station_names.get(r.station_id),
            "assignment_rule": r.assignment_rule,
            "source_channel": r.source_channel,
            "batch_id": r.batch_id,
            "candidate_id": r.candidate_id,
            "created_at": r.created_at,
        }
        for r in rows
    ]
    return {"items": items, "total": total, "page": page, "page_size": page_size}
