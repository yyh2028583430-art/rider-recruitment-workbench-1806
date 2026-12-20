import re
import uuid

from fastapi import APIRouter, Depends, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select

from ..db import get_db
from ..errors import AppError
from ..models import AgentSession, VaultToken
from ..outbox import audit
from ..security import current_employee
from ..services import mask_value, normalize_name, normalize_phone, token_for

router = APIRouter(tags=["mocks"])

FIELDS = ["name", "phone", "birth_ym", "area_text", "job_type", "has_ebike", "start_text"]
STATION_NAMES = ["星海站", "云栖站", "并发测试站"]


class MessageIn(BaseModel):
    text: str


class TokenizeIn(BaseModel):
    type: str
    value: str


class DetokenizeIn(BaseModel):
    token: str
    reason: str | None = None


class MaskIn(BaseModel):
    token: str


@router.post("/agent/sessions", status_code=201, summary="Create agent session (Task 1 mock)")
async def create_session(session=Depends(get_db)):
    sess = AgentSession(
        id=str(uuid.uuid4()), state={"filled": {}, "history": []}
    )
    session.add(sess)
    await session.commit()
    return {"session_id": sess.id}


@router.post("/agent/sessions/{session_id}/messages", summary="Send agent message (Task 1 mock)")
async def send_message(
    session_id: str,
    payload: MessageIn,
    x_session_token: str | None = Header(default=None),
    session=Depends(get_db),
):
    if not x_session_token or x_session_token != session_id:
        raise AppError(401, "INVALID_TOKEN", "X-Session-Token mismatch")
    text = (payload.text or "").strip()
    if not text or len(text) > 1000:
        raise AppError(400, "VALIDATION_ERROR", "text must be 1..1000 chars")
    sess = await session.get(AgentSession, session_id)
    if sess is None:
        raise AppError(404, "SESSION_NOT_FOUND", "Session not found")
    state = dict(sess.state or {})
    filled = dict(state.get("filled", {}))
    history = list(state.get("history", []))

    lower = text.lower()
    actions: list[str] = []
    quick: list[str] = []
    reply = ""
    birth_match = re.search(r"((?:19|20)\d{2})-(0[1-9]|1[0-2])", text)
    if "未成年" in text or "minor" in lower or (birth_match and int(birth_match.group(1)) < 2008):
        actions = ["end_minor"]
        reply = "抱歉，本平台仅面向年满 18 周岁的求职者，本次收集已终止。"
    elif any(k in text for k in ("人工", "human", "投诉")):
        actions = ["handoff"]
        reply = "已为您转接人工客服，请稍候。"
    elif any(k in text for k in ("站点", "station", "最近", "网点")):
        actions = ["show_stations"]
        quick = STATION_NAMES
        reply = "附近可预约站点如下，请选择一个。"
    elif any(k in text for k in ("预约", "book")) and len(filled) == len(FIELDS):
        actions = ["booking_confirmed"]
        reply = "预约信息已记录，请到岗前确认时间。"
    else:
        target = next((f for f in FIELDS if f not in filled), None)
        if target is None:
            reply = "信息已收集完整，感谢配合。"
        elif target == "birth_ym":
            match = re.search(r"(19|20)\d{2}-(0[1-9]|1[0-2])", text)
            if match:
                filled[target] = match.group()
            else:
                reply = "请提供出生年月，格式 YYYY-MM。"
        else:
            filled[target] = text
        if not reply:
            nxt = next((f for f in FIELDS if f not in filled), None)
            labels = {
                "name": "姓名",
                "phone": "手机号",
                "birth_ym": "出生年月",
                "area_text": "所在区域",
                "job_type": "工作类型",
                "has_ebike": "是否有电动车",
                "start_text": "可到岗时间",
            }
            reply = f"请问您的{labels.get(nxt, '信息')}是？" if nxt else "信息已收集完整，感谢配合。"

    history.append({"text": text, "reply": reply, "actions": actions})
    sess.state = {"filled": filled, "history": history}
    await session.commit()
    return {
        "reply": reply,
        "quick_replies": quick,
        "progress": {"done": len(filled), "total": len(FIELDS), "fields": [f for f in FIELDS if f in filled]},
        "actions": actions,
    }


@router.post("/vault/tokenize", summary="Vault tokenize (Task 5 mock)")
async def tokenize(
    payload: TokenizeIn, session=Depends(get_db), employee=Depends(current_employee)
):
    if payload.type not in ("phone", "name"):
        raise AppError(400, "VALIDATION_ERROR", "type must be phone or name")
    try:
        normalized = normalize_phone(payload.value) if payload.type == "phone" else normalize_name(payload.value)
    except AppError:
        raise
    token = token_for(payload.type, normalized)
    existing = await session.get(VaultToken, token)
    if existing is None:
        session.add(VaultToken(token=token, type=payload.type, value=normalized))
    await audit(
        session,
        "employee",
        employee.get("id", "system"),
        "vault.tokenize",
        "vault_token",
        token,
    )
    await session.commit()
    return {"token": token}


@router.post("/vault/detokenize", summary="Vault detokenize (Task 5 mock)")
async def detokenize(
    payload: DetokenizeIn, session=Depends(get_db), employee=Depends(current_employee)
):
    reason = (payload.reason or "").strip()
    if not reason or len(reason) > 200:
        raise AppError(400, "REASON_REQUIRED", "Reason is required (1..200 chars)")
    row = await session.get(VaultToken, payload.token)
    if row is None:
        raise AppError(404, "TOKEN_NOT_FOUND", "Token not found")
    await audit(
        session,
        "employee",
        employee.get("id", "system"),
        "vault.detokenize",
        "vault_token",
        payload.token,
        reason=reason,
    )
    await session.commit()
    return JSONResponse(
        content={"value": row.value, "type": row.type},
        headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
    )


@router.post("/vault/mask", summary="Vault mask (extension mock)")
async def mask(payload: MaskIn, session=Depends(get_db), employee=Depends(current_employee)):
    row = await session.get(VaultToken, payload.token)
    if row is None:
        raise AppError(404, "TOKEN_NOT_FOUND", "Token not found")
    await audit(
        session,
        "employee",
        employee.get("id", "system"),
        "vault.mask",
        "vault_token",
        payload.token,
    )
    await session.commit()
    return {"masked": mask_value(row.type, row.value)}
