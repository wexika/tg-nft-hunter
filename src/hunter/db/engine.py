from __future__ import annotations

import ssl as ssl_module
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from hunter.db.tables import Base


def _supabase_ssl_context() -> ssl_module.SSLContext:
    context = ssl_module.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl_module.CERT_NONE
    return context


def database_engine_kwargs(url: str, *, ssl: bool = False) -> dict[str, object]:
    kwargs: dict[str, object] = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        return kwargs

    parsed = make_url(url)
    if not parsed.drivername.startswith("postgresql"):
        return kwargs

    connect_args: dict[str, object] = {}
    host = (parsed.host or "").casefold()
    if "supabase.com" in host or "supabase.co" in host:
        connect_args["ssl"] = _supabase_ssl_context()
    elif ssl:
        connect_args["ssl"] = True
    if "pooler.supabase.com" in host:
        connect_args["statement_cache_size"] = 0
    if connect_args:
        kwargs["connect_args"] = connect_args
    return kwargs


class Database:
    def __init__(self, url: str, *, ssl: bool = False) -> None:
        self.engine = create_async_engine(url, **database_engine_kwargs(url, ssl=ssl))
        self.session_factory = async_sessionmaker(
            self.engine, expire_on_commit=False, class_=AsyncSession
        )

    async def init(self) -> None:
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        async with self.session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    async def close(self) -> None:
        await self.engine.dispose()
