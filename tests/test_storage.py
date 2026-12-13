from __future__ import annotations

import pytest
import pytest_asyncio

from hunter.db.engine import Database
from hunter.db.repo import (
    access_is_active,
    active_rules_and_users,
    admin_stats,
    create_rule,
    get_or_create_user,
    recent_alert_exists,
    record_alert,
    sync_admin_flags,
    upsert_listings,
)
from hunter.db.tables import User
from hunter.domain import Listing, Marketplace
from hunter.engine.floors import FloorService
from hunter.services.subscriptions import (
    activate_key,
    create_access_key,
    extend_user,
    revoke_key,
)


@pytest_asyncio.fixture
async def db(tmp_path):
    database = Database(f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    await database.init()
    yield database
    await database.close()


@pytest.mark.asyncio
async def test_key_activation_and_extension(db: Database) -> None:
    async with db.session() as session:
        user = await get_or_create_user(session, 101, "buyer", "Buyer")
        key, row = await create_access_key(session, "standard", 30, 1)
        assert row.duration_days == 30
        await activate_key(session, user, key)
    assert access_is_active(user)
    assert user.access_plan == "standard"

    async with db.session() as session:
        extended = await extend_user(session, 101, 10)
    assert extended.access_expires_at > user.access_expires_at

    async with db.session() as session:
        with pytest.raises(ValueError):
            await activate_key(session, extended, key)
        assert await revoke_key(session, row.id) is True


@pytest.mark.asyncio
async def test_admin_flags_sync_to_configured_ids(db: Database) -> None:
    async with db.session() as session:
        old_admin = await get_or_create_user(session, 501, None, "Old", is_admin=True)
        new_admin = await get_or_create_user(session, 502, None, "New")
        regular = await get_or_create_user(session, 503, None, "Regular")
        assert old_admin.is_admin is True
        assert new_admin.is_admin is False
        assert regular.is_admin is False

    async with db.session() as session:
        demoted, promoted = await sync_admin_flags(session, {502})
        assert demoted == 1
        assert promoted == 1

    async with db.session() as session:
        old = await session.get(User, 501)
        new = await session.get(User, 502)
        regular = await session.get(User, 503)
        assert old is not None and old.is_admin is False
        assert new is not None and new.is_admin is True
        assert regular is not None and regular.is_admin is False


@pytest.mark.asyncio
async def test_floor_and_alert_flow(db: Database) -> None:
    listings = [
        Listing(
            marketplace=Marketplace.FRAGMENT.value,
            external_id=f"plushpepe-{i}",
            collection="plushpepe",
            price_ton=price,
            model="Pumpkin",
            backdrop="Amber",
            symbol="Boat",
        )
        for i, price in enumerate([100, 90, 85, 80, 70], start=1)
    ]
    floors = FloorService()
    async with db.session() as session:
        results = await upsert_listings(session, listings)
        assert all(result.is_new for result in results)
        await floors.update_for_listings(session, listings)
        floor = await floors.get(
            session, Marketplace.FRAGMENT.value, "plushpepe", "Pumpkin", "Amber", "Boat"
        )
        assert floor is not None
        assert floor.floor_ton == 70
        assert floor.sample_size == 5
        model_floor = await floors.get(session, Marketplace.FRAGMENT.value, "plushpepe", "Pumpkin")
        assert model_floor is not None
        assert model_floor.floor_ton == 70

        user = await get_or_create_user(session, 202, None, "Buyer")
        user.is_active = True
        rule = await create_rule(
            session,
            user.id,
            "Test",
            Marketplace.FRAGMENT.value,
            ["plushpepe"],
            ["Pumpkin"],
            [],
            [],
            100,
            0.15,
            0,
        )
        listing_id = results[0].row.id
        assert not await recent_alert_exists(session, user.id, listing_id, 70, 6)
        await record_alert(session, user.id, rule.id, listing_id, 70, 0.3)
        assert await recent_alert_exists(session, user.id, listing_id, 70, 6)
        assert not await recent_alert_exists(session, user.id, listing_id, 50, 6)

    async with db.session() as session:
        pairs = await active_rules_and_users(session)
        assert len(pairs) == 1
        stats = await admin_stats(session)
        assert stats["alerts"] == 1
        assert stats["rules"] == 1
