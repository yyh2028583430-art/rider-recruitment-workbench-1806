from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from .config import settings


def _active_url() -> str:
    return settings.test_database_url if settings.testing else settings.database_url


if settings.testing:
    # pytest-asyncio uses a fresh event loop per test; NullPool avoids reusing
    # asyncpg connections created on a different loop.
    engine = create_async_engine(_active_url(), poolclass=NullPool, pool_pre_ping=True)
else:
    engine = create_async_engine(
        _active_url(), pool_size=50, max_overflow=50, pool_pre_ping=True
    )
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


async def get_db():
    async with SessionLocal() as session:
        yield session


async def ensure_database(url: str) -> None:
    """Create the target database if absent, connecting via the `postgres` maintenance DB."""
    parsed = make_url(url)
    admin = parsed.set(database="postgres")
    eng = create_async_engine(admin, isolation_level="AUTOCOMMIT", poolclass=None)
    try:
        async with eng.connect() as conn:
            row = (
                await conn.execute(
                    text("SELECT 1 FROM pg_database WHERE datname = :n"),
                    {"n": parsed.database},
                )
            ).first()
            if not row:
                await conn.execute(text(f'CREATE DATABASE "{parsed.database}"'))
    finally:
        await eng.dispose()
