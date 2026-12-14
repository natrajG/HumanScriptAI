from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings


def _make_engine(url: str | None = None, *, pooled: bool = True):
    kwargs: dict = {"pool_pre_ping": True}
    if pooled:
        kwargs.update(pool_size=settings.db_pool_size, max_overflow=settings.db_max_overflow)
    else:
        kwargs["poolclass"] = NullPool
    return create_async_engine(url or settings.database_url, **kwargs)


engine = _make_engine()
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


def worker_sessionmaker() -> async_sessionmaker[AsyncSession]:
    """Celery tasks run their own event loop per task; pooled connections must not cross loops."""
    return async_sessionmaker(_make_engine(pooled=False), expire_on_commit=False, class_=AsyncSession)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
