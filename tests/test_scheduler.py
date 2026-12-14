from __future__ import annotations

import pytest
import pytest_asyncio

from hunter.config import Settings
from hunter.db.engine import Database
from hunter.db.repo import create_rule, get_or_create_user
from hunter.domain import Listing, Marketplace, MarketQuery
from hunter.services.scheduler import HunterScheduler
from hunter.services.subscriptions import activate_key, create_access_key


class FakeClient:
    name = "fragment"

    def __init__(self) -> None:
        self.prices = [100.0, 110.0, 120.0, 130.0, 140.0]

    async def search(self, query: MarketQuery) -> list[Listing]:
        return [
            Listing(
                marketplace=Marketplace.FRAGMENT.value,
                external_id=f"plushpepe-{int(price)}",
                collection="plushpepe",
                price_ton=price,
                title=f"Plush Pepe {int(price)}",
                url=f"https://fragment.com/gift/plushpepe-{int(price)}",
            )
            for price in self.prices
        ]

    async def close(self) -> None:
        return None


class FakeVerifyClient(FakeClient):
    def __init__(self) -> None:
        super().__init__()
        self.verified_prices: dict[str, float] = {}

    async def verify(self, listing: Listing) -> Listing:
        listing.price_ton = self.verified_prices.get(listing.external_id, listing.price_ton)
        listing.price_verified = True
        listing.sale_available = True
        return listing


class FakeAlerts:
    def __init__(self) -> None:
        self.sent = []

    async def send_deal(self, user_id, deal, rule_name="", rule_id=None) -> bool:
        self.sent.append((user_id, deal.listing.external_id, deal.discount))
        return True


@pytest_asyncio.fixture
async def db(tmp_path):
    database = Database(f"sqlite+aiosqlite:///{tmp_path / 'scheduler.db'}")
    await database.init()
    yield database
    await database.close()


@pytest.mark.asyncio
async def test_two_polls_use_previous_floor(db: Database) -> None:
    async with db.session() as session:
        user = await get_or_create_user(session, 303, None, "Buyer")
        key, _ = await create_access_key(session, "standard", 30, 1)
        await activate_key(session, user, key)
        await create_rule(
            session,
            user.id,
            "Cheap",
            Marketplace.FRAGMENT.value,
            ["plushpepe"],
            [],
            [],
            [],
            None,
            0.15,
            0,
        )

    settings = Settings(bot_token="test", database_url="sqlite+aiosqlite://")
    client = FakeClient()
    alerts = FakeAlerts()
    scheduler = HunterScheduler(settings, db, alerts, client, client)  # type: ignore[arg-type]

    await scheduler.poll_fragment_once()
    assert alerts.sent == []

    client.prices = [80.0, 100.0, 110.0, 120.0, 130.0]
    await scheduler.poll_fragment_once()
    assert len(alerts.sent) == 1
    assert alerts.sent[0][1] == "plushpepe-80"
    assert alerts.sent[0][2] == pytest.approx(0.2)


@pytest.mark.asyncio
async def test_first_poll_alerts_against_market_sample(db: Database) -> None:
    async with db.session() as session:
        user = await get_or_create_user(session, 404, None, "Buyer")
        key, _ = await create_access_key(session, "standard", 30, 1)
        await activate_key(session, user, key)
        await create_rule(
            session,
            user.id,
            "Cheap",
            Marketplace.FRAGMENT.value,
            ["plushpepe"],
            [],
            [],
            [],
            None,
            0.15,
            0,
        )

    settings = Settings(bot_token="test", database_url="sqlite+aiosqlite://")
    client = FakeClient()
    client.prices = [50.0, 100.0, 110.0, 120.0, 130.0]
    alerts = FakeAlerts()
    scheduler = HunterScheduler(settings, db, alerts, client, client)  # type: ignore[arg-type]

    await scheduler.poll_fragment_once()
    assert len(alerts.sent) == 1
    assert alerts.sent[0][1] == "plushpepe-50"
    assert alerts.sent[0][2] == pytest.approx(0.5)


@pytest.mark.asyncio
async def test_scheduler_skips_when_verified_price_drops_deal(db: Database) -> None:
    async with db.session() as session:
        user = await get_or_create_user(session, 505, None, "Buyer")
        key, _ = await create_access_key(session, "standard", 30, 1)
        await activate_key(session, user, key)
        await create_rule(
            session,
            user.id,
            "Cheap",
            Marketplace.FRAGMENT.value,
            ["plushpepe"],
            [],
            [],
            [],
            None,
            0.15,
            0,
        )

    settings = Settings(bot_token="test", database_url="sqlite+aiosqlite://")
    client = FakeVerifyClient()
    alerts = FakeAlerts()
    scheduler = HunterScheduler(settings, db, alerts, client, client)  # type: ignore[arg-type]

    await scheduler.poll_fragment_once()
    assert alerts.sent == []

    client.prices = [80.0, 100.0, 110.0, 120.0, 130.0]
    client.verified_prices["plushpepe-80"] = 95.0
    await scheduler.poll_fragment_once()
    assert alerts.sent == []


@pytest.mark.asyncio
async def test_scheduler_alerts_with_verified_price(db: Database) -> None:
    async with db.session() as session:
        user = await get_or_create_user(session, 606, None, "Buyer")
        key, _ = await create_access_key(session, "standard", 30, 1)
        await activate_key(session, user, key)
        await create_rule(
            session,
            user.id,
            "Cheap",
            Marketplace.FRAGMENT.value,
            ["plushpepe"],
            [],
            [],
            [],
            None,
            0.15,
            0,
        )

    settings = Settings(bot_token="test", database_url="sqlite+aiosqlite://")
    client = FakeVerifyClient()
    alerts = FakeAlerts()
    scheduler = HunterScheduler(settings, db, alerts, client, client)  # type: ignore[arg-type]

    await scheduler.poll_fragment_once()
    assert alerts.sent == []

    client.prices = [80.0, 100.0, 110.0, 120.0, 130.0]
    client.verified_prices["plushpepe-80"] = 70.0
    await scheduler.poll_fragment_once()
    assert len(alerts.sent) == 1
    assert alerts.sent[0][1] == "plushpepe-80"
    assert alerts.sent[0][2] == pytest.approx(0.3)
