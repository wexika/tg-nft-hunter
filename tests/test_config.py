from __future__ import annotations

import ssl

from hunter.config import Settings
from hunter.db.engine import database_engine_kwargs


def test_database_url_is_normalized_for_asyncpg() -> None:
    settings = Settings(database_url="postgresql://user:pass@example.com:5432/hunter")
    assert settings.database_url == "postgresql+asyncpg://user:pass@example.com:5432/hunter"


def test_sqlite_url_is_normalized_for_aiosqlite() -> None:
    settings = Settings(database_url="sqlite:///tmp/hunter.db")
    assert settings.database_url == "sqlite+aiosqlite:///tmp/hunter.db"


def test_supabase_pooler_enables_ssl_and_disables_statement_cache() -> None:
    kwargs = database_engine_kwargs(
        "postgresql+asyncpg://user:pass@aws-0-eu-west-1.pooler.supabase.com:5432/postgres"
    )
    connect_args = kwargs["connect_args"]
    assert isinstance(connect_args, dict)
    context = connect_args["ssl"]
    assert isinstance(context, ssl.SSLContext)
    assert context.check_hostname is False
    assert context.verify_mode == ssl.CERT_NONE
    assert connect_args["statement_cache_size"] == 0


def test_sqlite_engine_kwargs() -> None:
    kwargs = database_engine_kwargs("sqlite+aiosqlite:///tmp/hunter.db")
    assert kwargs["connect_args"] == {"check_same_thread": False}
