from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from hunter.db.tables import AccessKey, User

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def hash_key(key: str) -> str:
    return hashlib.sha256(key.strip().upper().encode("utf-8")).hexdigest()


def _random_block(length: int = 4) -> str:
    return "".join(secrets.choice(_ALPHABET) for _ in range(length))


def generate_key_text() -> str:
    return f"HUNT-{_random_block()}-{_random_block()}-{_random_block()}"


async def create_access_key(
    session: AsyncSession,
    plan: str,
    duration_days: int,
    created_by: int | None,
    note: str | None = None,
) -> tuple[str, AccessKey]:
    for _ in range(5):
        key = generate_key_text()
        exists = await session.scalar(
            select(AccessKey.id).where(AccessKey.key_hash == hash_key(key))
        )
        if exists is None:
            break
    else:
        raise RuntimeError("Не удалось сгенерировать уникальный ключ")

    row = AccessKey(
        key_hash=hash_key(key),
        key_hint=key[-4:],
        plan=plan[:32],
        duration_days=max(1, duration_days),
        created_by=created_by,
        note=(note or "")[:500] or None,
    )
    session.add(row)
    await session.flush()
    return key, row


async def activate_key(
    session: AsyncSession,
    user: User,
    key: str,
) -> AccessKey:
    row = await session.scalar(select(AccessKey).where(AccessKey.key_hash == hash_key(key)))
    if row is None:
        raise ValueError("Ключ не найден")
    if row.revoked:
        raise ValueError("Ключ отозван")
    if row.activated_at is not None:
        raise ValueError("Ключ уже использован")

    now = datetime.now(UTC)
    current = user.access_expires_at
    if current is not None and current.tzinfo is None:
        current = current.replace(tzinfo=UTC)
    base = current if current and current > now else now
    user.access_expires_at = base + timedelta(days=row.duration_days)
    user.access_plan = row.plan
    user.is_active = True
    row.activated_at = now
    row.activated_by = user.id
    await session.flush()
    return row


async def extend_user(
    session: AsyncSession,
    telegram_id: int,
    days: int,
    plan: str | None = None,
) -> User:
    user = await session.get(User, telegram_id)
    if user is None:
        raise ValueError("Пользователь не найден")
    now = datetime.now(UTC)
    current = user.access_expires_at
    if current is not None and current.tzinfo is None:
        current = current.replace(tzinfo=UTC)
    base = current if current and current > now else now
    user.access_expires_at = base + timedelta(days=max(1, days))
    if plan:
        user.access_plan = plan
    user.is_active = True
    return user


async def revoke_user(session: AsyncSession, telegram_id: int) -> bool:
    user = await session.get(User, telegram_id)
    if user is None:
        return False
    user.is_active = False
    user.access_expires_at = datetime.now(UTC)
    return True


async def revoke_key(session: AsyncSession, key_id: int) -> bool:
    row = await session.get(AccessKey, key_id)
    if row is None:
        return False
    row.revoked = True
    return True


async def list_keys(session: AsyncSession, limit: int = 20) -> list[AccessKey]:
    return list(
        (await session.scalars(select(AccessKey).order_by(AccessKey.id.desc()).limit(limit))).all()
    )


async def list_users(session: AsyncSession, limit: int = 20) -> list[User]:
    return list(
        (await session.scalars(select(User).order_by(User.last_seen_at.desc()).limit(limit))).all()
    )
