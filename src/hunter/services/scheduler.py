from __future__ import annotations

import asyncio
import logging
import random
import re
import time

from hunter.config import Settings
from hunter.db.engine import Database
from hunter.db.repo import (
    access_is_active,
    active_rules_and_users,
    recent_alert_exists,
    record_alert,
    update_listing_price,
    upsert_listings,
)
from hunter.domain import Listing, Marketplace, MarketQuery
from hunter.engine.deals import DealEngine, criteria_from_rule
from hunter.engine.floors import FloorService, info_for_listing
from hunter.markets.base import MarketClient, MarketError
from hunter.services.alerts import AlertService

logger = logging.getLogger(__name__)


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.casefold())


class HunterScheduler:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        alerts: AlertService,
        fragment: MarketClient,
        mrkt: MarketClient,
    ) -> None:
        self.settings = settings
        self.db = db
        self.alerts = alerts
        self.fragment = fragment
        self.mrkt = mrkt
        self.floors = FloorService()
        self.engine = DealEngine()
        self._tasks: list[asyncio.Task[None]] = []
        self._mrkt_warned = False

    async def start(self) -> None:
        self._tasks = [
            asyncio.create_task(
                self._loop(
                    "fragment", self.poll_fragment_once, self.settings.fragment_poll_interval
                )
            ),
            asyncio.create_task(
                self._loop("mrkt", self.poll_mrkt_once, self.settings.mrkt_poll_interval)
            ),
        ]
        logger.info("Scheduler started")

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks = []

    async def _loop(self, name: str, func, interval: int) -> None:
        await asyncio.sleep(5 + random.random() * 3)
        while True:
            started = time.monotonic()
            try:
                await func()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Poll %s failed", name)
            elapsed = time.monotonic() - started
            delay = max(2.0, interval - elapsed) + random.random() * 3
            await asyncio.sleep(delay)

    async def poll_fragment_once(self) -> None:
        await self._poll(Marketplace.FRAGMENT.value, self.fragment)

    async def poll_mrkt_once(self) -> None:
        missing = [
            name
            for name, value in (
                ("MRKT_AUTH_TOKEN", self.settings.mrkt_auth_token),
                ("MRKT_INIT_DATA", self.settings.mrkt_init_data),
                ("TELEGRAM_SESSION", self.settings.telegram_session),
            )
            if not value
        ]
        if len(missing) == 3:
            if not self._mrkt_warned:
                logger.warning(
                    "MRKT отключён: нет ни одного способа авторизации. "
                    "Добавьте MRKT_AUTH_TOKEN, MRKT_INIT_DATA или "
                    "TELEGRAM_SESSION (+ TELEGRAM_API_ID/HASH)."
                )
                self._mrkt_warned = True
            return
        if self._mrkt_warned:
            logger.info("MRKT снова включён: авторизация найдена")
            self._mrkt_warned = False
        await self._poll(Marketplace.MRKT.value, self.mrkt)

    async def _verify_price(
        self,
        client: MarketClient,
        listing: Listing,
        cache: dict[tuple[str, str], Listing | None],
    ) -> Listing | None:
        key = (listing.marketplace, listing.external_id)
        if key in cache:
            return cache[key]
        verify = getattr(client, "verify", None)
        if not callable(verify):
            cache[key] = listing
            return listing
        try:
            verified = await verify(listing)
        except MarketError as exc:
            logger.warning("Price verification failed for %s: %s", listing.external_id, exc)
            cache[key] = None
            return None
        if verified.sale_available is False or not verified.price_verified:
            cache[key] = None
            return None
        cache[key] = verified
        return verified

    async def _poll(self, marketplace: str, client: MarketClient) -> None:
        async with self.db.session() as session:
            pairs = await active_rules_and_users(session)
        pairs = [(rule, user) for rule, user in pairs if access_is_active(user)]
        if not pairs:
            return

        rules = [rule for rule, _ in pairs]
        queries = self._build_queries(marketplace, rules)
        floor_queries = self._build_floor_queries(marketplace, rules)
        if not queries and not floor_queries:
            return

        listings: list[Listing] = []
        seen: set[str] = set()
        for query in [*queries, *floor_queries]:
            try:
                batch = await client.search(query)
            except MarketError as exc:
                logger.warning("%s search failed: %s", marketplace, exc)
                continue
            for listing in batch:
                listing_key = f"{listing.marketplace}:{listing.external_id}"
                if listing_key in seen:
                    continue
                seen.add(listing_key)
                listings.append(listing)

        if not listings:
            return

        enrich_many = getattr(client, "enrich_many", None)
        if marketplace == Marketplace.FRAGMENT.value and callable(enrich_many):
            await enrich_many(listings, limit=self.settings.fragment_enrich_limit)

        async with self.db.session() as session:
            upserts = await upsert_listings(session, listings)
            row_by_listing = {
                (item.row.marketplace, item.row.external_id): item.row for item in upserts
            }
            sent_this_poll: set[tuple[int, int]] = set()
            verified_prices: dict[tuple[str, str], Listing | None] = {}
            for rule, user in pairs:
                if rule.marketplace not in {Marketplace.ANY.value, marketplace}:
                    continue
                criteria = criteria_from_rule(rule)
                for listing in listings:
                    if listing.marketplace != marketplace:
                        continue
                    row = row_by_listing.get((listing.marketplace, listing.external_id))
                    if row is None:
                        continue
                    alert_key = (user.id, row.id)
                    if alert_key in sent_this_poll:
                        continue
                    stored_floor = await self.floors.get(
                        session,
                        listing.marketplace,
                        listing.collection,
                        listing.model,
                        listing.backdrop,
                        listing.symbol,
                    )
                    floor = info_for_listing(listing, listings) or stored_floor
                    if floor is None:
                        continue
                    if stored_floor is not None and floor is not stored_floor:
                        floor.median_7d_ton = stored_floor.median_7d_ton
                    deal = self.engine.evaluate(criteria, listing, floor)
                    if deal is None:
                        continue
                    verified = await self._verify_price(client, listing, verified_prices)
                    if verified is None:
                        continue
                    deal = self.engine.evaluate(criteria, verified, floor)
                    if deal is None:
                        continue
                    price_changed = await update_listing_price(
                        session,
                        row,
                        verified.price_ton,
                    )
                    if price_changed:
                        logger.info(
                            "Verified %s %s price: %.4f TON (search price was different)",
                            verified.marketplace,
                            verified.external_id,
                            verified.price_ton,
                        )
                    if await recent_alert_exists(
                        session,
                        user.id,
                        row.id,
                        verified.price_ton,
                        self.settings.alert_cooldown_hours,
                    ):
                        continue
                    sent = await self.alerts.send_deal(
                        user.id,
                        deal,
                        rule_name=rule.name,
                        rule_id=rule.id,
                    )
                    if sent:
                        sent_this_poll.add(alert_key)
                        await record_alert(
                            session,
                            user.id,
                            rule.id,
                            row.id,
                            verified.price_ton,
                            deal.discount,
                        )
            await self.floors.update_for_listings(session, listings)
            await session.flush()
            await session.commit()

    def _build_floor_queries(self, marketplace: str, rules) -> list[MarketQuery]:
        collections: list[str] = []
        seen: set[str] = set()
        for rule in rules:
            if rule.marketplace not in {Marketplace.ANY.value, marketplace}:
                continue
            for item in rule.collections or []:
                value = str(item).strip()
                if not value or value.casefold() in {"all", "все", "*"}:
                    continue
                if marketplace == Marketplace.FRAGMENT.value:
                    value = _slug(value)
                if not value or value in seen:
                    continue
                seen.add(value)
                collections.append(value)
        if not collections:
            return [MarketQuery(limit=50)]
        return [MarketQuery(collections=[item], limit=30) for item in collections]

    def _build_queries(self, marketplace: str, rules) -> list[MarketQuery]:
        unique: dict[tuple, MarketQuery] = {}
        for rule in rules:
            if rule.marketplace not in {Marketplace.ANY.value, marketplace}:
                continue
            collections = [
                str(item).strip() for item in (rule.collections or []) if str(item).strip()
            ]
            if len(collections) == 1 and collections[0].casefold() in {"all", "все", "*"}:
                collections = []
            if marketplace == Marketplace.FRAGMENT.value:
                collections = [_slug(item) for item in collections if _slug(item)]
            models = [str(item).strip() for item in (rule.models or []) if str(item).strip()]
            backdrops = [str(item).strip() for item in (rule.backdrops or []) if str(item).strip()]
            symbols = [str(item).strip() for item in (rule.symbols or []) if str(item).strip()]
            key = (
                tuple(collections),
                tuple(models),
                tuple(backdrops),
                tuple(symbols),
                rule.max_price,
            )
            if key in unique:
                continue
            unique[key] = MarketQuery(
                collections=collections,
                models=models,
                backdrops=backdrops,
                symbols=symbols,
                max_price=rule.max_price if rule.max_price else None,
                limit=20,
            )
        return list(unique.values())
