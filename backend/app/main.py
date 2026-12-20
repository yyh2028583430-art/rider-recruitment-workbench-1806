import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .config import settings
from .errors import register_error_handlers
from .outbox import dispatcher_loop
from .routers import bookings, candidates, health_auth, leads, mocks, stations, webhooks
from .schemas import ErrorResponse


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = None
    if not settings.testing:
        task = asyncio.create_task(dispatcher_loop())
    yield
    if task is not None:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="Recruit 1806 Workbench & Business Services API",
    version="1.0.0",
    lifespan=lifespan,
    openapi_tags=[
        {"name": "health", "description": "Health check"},
        {"name": "auth", "description": "Employee authentication"},
        {"name": "leads", "description": "Lead import and assignment"},
        {"name": "candidates", "description": "Candidate workbench and state machine"},
        {"name": "stations", "description": "Stations, quotas and slots"},
        {"name": "bookings", "description": "Bookings, reschedule, cancel, outcome"},
        {"name": "schedules", "description": "Interview schedule"},
        {"name": "webhooks", "description": "Outbox and webhook delivery"},
        {"name": "audit", "description": "Audit log"},
        {"name": "mocks", "description": "Task 1 agent and Task 5 vault mocks"},
    ],
)

register_error_handlers(app)

ERROR_RESPONSES = {
    400: {"model": ErrorResponse},
    401: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
    503: {"model": ErrorResponse},
}

for module in (health_auth, leads, candidates, stations, bookings, webhooks, mocks):
    app.include_router(module.router, prefix="/api/v1", responses=ERROR_RESPONSES)
