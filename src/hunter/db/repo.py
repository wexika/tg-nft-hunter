from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from hunter.db.tables import (
    AccessKey,
    ListingRow,
    PriceSnapshot,
    SentAlert,
    User,
    WatchRule,
)
from hunter.domain import Listing


@dataclass(slots=True)
class UpsertResult:
    row: ListingRow
    is_new: bool
    price_changed: bool


async def get_or_create_user(
    session: AsyncSession,
    telegram_id: int,
    username: str | None,
    first_name: str | None,
    is_admin: bool = False,
) -> User:
    user = await session.get(User, telegram_id)
    if user is None:
        user = User(
            id=telegram_id,
            username=username,
            first_name=first_name,
            is_admin=is_admin,
        )
        session.add(user)
        await session.flush()
    else:
        user.username = username
        user.first_name = first_name
        user.is_admin = user.is_admin or is_admin
        user.last_seen_at = datetime.now(UTC)
    return user


def access_is_active(user: User) -> bool:
    if not user.is_active:
        return False
    if user.is_admin:
        return True
    expiry = user.access_expires_at
    if expiry is None:
        return False
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=UTC)
    return expiry > datetime.now(UTC)


def access_days_left(user: User) -> int:
    expiry = user.access_expires_at
    if expiry is None:
        return 0
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=UTC)
    return max(0, (expiry - datetime.now(UTC)).days)


async def upsert_listings(
    session: AsyncSession,
    listings: list[Listing],
) -> list[UpsertResult]:
    result: list[UpsertResult] = []
    for listing in listings:
        row = await session.scalar(
            select(ListingRow).where(
                ListingRow.marketplace == listing.marketplace,
                ListingRow.external_id == listing.external_id,
            )
        )
        now = datetime.now(UTC)
        if row is None:
            row = ListingRow(
                marketplace=listing.marketplace,
                external_id=listing.external_id,
                collection=listing.collection,
                number=listing.number,
                title=listing.display_name,
                price_ton=listing.price_ton,
                last_price_ton=listing.price_ton,
                model=listing.model,
                backdrop=listing.backdrop,
                symbol=listing.symbol,
                model_rarity=listing.model_rarity,
                backdrop_rarity=listing.backdrop_rarity,
                symbol_rarity=listing.symbol_rarity,
                mintable=listing.mintable,
                url=listing.url,
                image_url=listing.image_url,
                first_seen_at=now,
                last_seen_at=now,
            )
            session.add(row)
            await session.flush()
            session.add(
                PriceSnapshot(
                    listing_id=row.id,
                    marketplace=row.marketplace,
                    collection=row.collection,
                    price_ton=row.price_ton,
                )
            )
            result.append(UpsertResult(row=row, is_new=True, price_changed=True))
            continue

        old_price = row.price_ton
        price_changed = abs(old_price - listing.price_ton) / max(old_price, 0.0001) > 0.005
        row.collection = listing.collection
        row.number = listing.number
        row.title = listing.display_name or row.title
        row.price_ton = listing.price_ton
        row.model = listing.model or row.model
        row.backdrop = listing.backdrop or row.backdrop
        row.symbol = listing.symbol or row.symbol
        row.model_rarity = listing.model_rarity or row.model_rarity
        row.backdrop_rarity = listing.backdrop_rarity or row.backdrop_rarity
        row.symbol_rarity = listing.symbol_rarity or row.symbol_rarity
        row.mintable = listing.mintable if listing.mintable is not None else row.mintable
        row.url = listing.url or row.url
        row.image_url = listing.image_url or row.image_url
        row.last_price_ton = old_price
        row.last_seen_at = now
        if price_changed:
            session.add(
                PriceSnapshot(
                    listing_id=row.id,
                    marketplace=row.marketplace,
                    collection=row.collection,
                    price_ton=listing.price_ton,
                )
            )
        result.append(UpsertResult(row=row, is_new=False, price_changed=price_changed))
    return result


async def update_listing_price(
    session: AsyncSession,
    row: ListingRow,
    price_ton: float,
) -> bool:
    if price_ton <= 0:
        return False
    old_price = row.price_ton
    if abs(old_price - price_ton) / max(old_price, 0.0001) <= 0.005:
        return False
    now = datetime.now(UTC)
    row.last_price_ton = old_price
    row.price_ton = price_ton
    row.last_seen_at = now
    session.add(
        PriceSnapshot(
            listing_id=row.id,
            marketplace=row.marketplace,
            collection=row.collection,
            price_ton=price_ton,
            seen_at=now,
        )
    )
    return True


async def sync_admin_flags(
    session: AsyncSession,
    admin_ids: set[int],
) -> tuple[int, int]:
    if not admin_ids:
        return 0, 0
    demoted = await session.execute(
        update(User)
        .where(User.is_admin.is_(True), User.id.notin_(admin_ids))
        .values(is_admin=False)
    )
    promoted = await session.execute(
        update(User).where(User.id.in_(admin_ids)).values(is_admin=True)
    )
    return int(getattr(demoted, "rowcount", 0) or 0), int(
        getattr(promoted, "rowcount", 0) or 0
    )


async def active_rules(session: AsyncSession) -> list[WatchRule]:
    return list(
        (
            await session.scalars(
                select(WatchRule)
                .join(User, User.id == WatchRule.user_id)
                .where(WatchRule.is_active.is_(True), User.is_active.is_(True))
            )
        ).all()
    )


async def active_rules_and_users(session: AsyncSession) -> list[tuple[WatchRule, User]]:
    rows = await session.execute(
        select(WatchRule, User)
        .join(User, User.id == WatchRule.user_id)
        .where(WatchRule.is_active.is_(True), User.is_active.is_(True))
    )
    return [(rule, user) for rule, user in rows.all()]


async def rules_for_user(session: AsyncSession, user_id: int) -> list[WatchRule]:
    return list(
        (
            await session.scalars(
                select(WatchRule).where(WatchRule.user_id == user_id).order_by(WatchRule.id.desc())
            )
        ).all()
    )


async def create_rule(
    session: AsyncSession,
    user_id: int,
    name: str,
    marketplace: str,
    collections: list[str],
    models: list[str],
    backdrops: list[str],
    symbols: list[str],
    max_price: float | None,
    min_discount: float,
    min_rarity_score: float,
) -> WatchRule:
    rule = WatchRule(
        user_id=user_id,
        name=name[:128],
        marketplace=marketplace,
        collections=collections,
        models=models,
        backdrops=backdrops,
        symbols=symbols,
        max_price=max_price,
        min_discount=min_discount,
        min_rarity_score=min_rarity_score,
    )
    session.add(rule)
    await session.flush()
    return rule


async def delete_rule(session: AsyncSession, user_id: int, rule_id: int) -> bool:
    result = await session.execute(
        delete(WatchRule).where(
            WatchRule.id == rule_id,
            WatchRule.user_id == user_id,
        )
    )
    return bool(getattr(result, "rowcount", 0))


async def set_rule_active(session: AsyncSession, user_id: int, rule_id: int, active: bool) -> bool:
    rule = await session.scalar(
        select(WatchRule).where(
            WatchRule.id == rule_id,
            WatchRule.user_id == user_id,
        )
    )
    if rule is None:
        return False
    rule.is_active = active
    return True


async def recent_alert_exists(
    session: AsyncSession,
    user_id: int,
    listing_id: int,
    price_ton: float,
    cooldown_hours: int,
) -> bool:
    since = datetime.now(UTC) - timedelta(hours=cooldown_hours)
    row = await session.scalar(
        select(SentAlert.id).where(
            SentAlert.user_id == user_id,
            SentAlert.listing_id == listing_id,
            SentAlert.sent_at >= since,
            SentAlert.price_ton <= price_ton * 1.02,
        )
    )
    return row is not None


async def record_alert(
    session: AsyncSession,
    user_id: int,
    rule_id: int | None,
    listing_id: int,
    price_ton: float,
    discount: float,
) -> None:
    session.add(
        SentAlert(
            user_id=user_id,
            rule_id=rule_id,
            listing_id=listing_id,
            price_ton=price_ton,
            discount=discount,
        )
    )


async def last_alerts(session: AsyncSession, user_id: int, limit: int = 10) -> list[SentAlert]:
    return list(
        (
            await session.scalars(
                select(SentAlert)
                .where(SentAlert.user_id == user_id)
                .order_by(SentAlert.id.desc())
                .limit(limit)
            )
        ).all()
    )


async def last_alerts_with_listings(
    session: AsyncSession, user_id: int, limit: int = 10
) -> list[tuple[SentAlert, ListingRow]]:
    rows = await session.execute(
        select(SentAlert, ListingRow)
        .join(ListingRow, ListingRow.id == SentAlert.listing_id)
        .where(SentAlert.user_id == user_id)
        .order_by(SentAlert.id.desc())
        .limit(limit)
    )
    return [(alert, listing) for alert, listing in rows.all()]


async def all_active_user_ids(session: AsyncSession) -> list[int]:
    rows = await session.scalars(
        select(User.id).where(
            User.is_active.is_(True),
            or_(
                User.is_admin.is_(True),
                User.access_expires_at > datetime.now(UTC),
            ),
        )
    )
    return [int(item) for item in rows.all()]


async def admin_stats(session: AsyncSession) -> dict[str, int]:
    users = await session.scalar(select(func.count()).select_from(User)) or 0
    active_users = (
        await session.scalar(
            select(func.count())
            .select_from(User)
            .where(
                User.is_active.is_(True),
                or_(
                    User.is_admin.is_(True),
                    User.access_expires_at > datetime.now(UTC),
                ),
            )
        )
        or 0
    )
    keys_total = await session.scalar(select(func.count()).select_from(AccessKey)) or 0
    keys_active = (
        await session.scalar(
            select(func.count())
            .select_from(AccessKey)
            .where(AccessKey.activated_at.is_(None), AccessKey.revoked.is_(False))
        )
        or 0
    )
    rules = (
        await session.scalar(
            select(func.count()).select_from(WatchRule).where(WatchRule.is_active.is_(True))
        )
        or 0
    )
    alerts = await session.scalar(select(func.count()).select_from(SentAlert)) or 0
    return {
        "users": int(users),
        "active_users": int(active_users),
        "keys_total": int(keys_total),
        "keys_active": int(keys_active),
        "rules": int(rules),
        "alerts": int(alerts),
    }
