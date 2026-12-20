from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from redis import asyncio as aioredis
from sqlalchemy import select, text

from ..config import settings
from ..db import SessionLocal, get_db
from ..errors import AppError
from ..models import Employee
from ..schemas import LoginRequest
from ..security import current_employee, issue_token, verify_password

router = APIRouter(tags=["health", "auth"])


@router.get("/health", summary="Health check (DB + Redis)")
async def health():
    db_ok = False
    redis_ok = False
    try:
        async with SessionLocal() as session:
            await session.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    try:
        client = aioredis.from_url(settings.redis_url, socket_connect_timeout=1)
        await client.ping()
        await client.aclose()
        redis_ok = True
    except Exception:
        redis_ok = False
    ok = db_ok and redis_ok
    return JSONResponse(
        status_code=200 if ok else 503,
        content={
            "status": "ok" if ok else "degraded",
            "db": "ok" if db_ok else "error",
            "redis": "ok" if redis_ok else "error",
        },
    )


@router.post("/auth/login", summary="Employee login")
async def login(payload: LoginRequest, session=Depends(get_db)):
    emp = (
        await session.execute(select(Employee).where(Employee.username == payload.username))
    ).scalar_one_or_none()
    if emp is None or not verify_password(payload.password, emp.password_hash):
        raise AppError(401, "UNAUTHORIZED", "Invalid username or password")
    employee = {
        "id": emp.id,
        "username": emp.username,
        "name": emp.name,
        "employee_no": emp.employee_no,
        "role": emp.role,
    }
    token = issue_token(employee)
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": settings.jwt_expire_minutes * 60,
        "employee": employee,
    }


@router.get("/auth/me", summary="Current employee")
async def me(employee=Depends(current_employee)):
    return employee
