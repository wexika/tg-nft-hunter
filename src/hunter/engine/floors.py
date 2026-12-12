from __future__ import annotations

import statistics
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from hunter.db.tables import FloorSnapshot, PriceSnapshot
from hunter.domain import FloorInfo, Listing


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    index = max(0, min(len(ordered) - 1, int(round((len(ordered) - 1) * fraction))))
    return ordered[index]


def _same_text(left: str | None, right: str | None) -> bool:
    return (left or "").strip().casefold() == (right or "").strip().casefold()


def info_for_listing(listing: Listing, listings: list[Listing]) -> FloorInfo | None:
    """Floor from the current market sample, excluding the listing itself."""
    collection_prices = [
        item.price_ton
        for item in listings
        if item.marketplace == listing.marketplace
        and _same_text(item.collection, listing.collection)
        and item.external_id != listing.external_id
        and item.price_ton > 0
    ]
    if not collection_prices:
        return None

    exact_prices: list[float] = []
    if listing.model or listing.backdrop or listing.symbol:
        exact_prices = [
            item.price_ton
            for item in listings
            if item.marketplace == listing.marketplace
            and _same_text(item.collection, listing.collection)
            and _same_text(item.model, listing.model)
            and _same_text(item.backdrop, listing.backdrop)
            and _same_text(item.symbol, listing.symbol)
            and item.external_id != listing.external_id
            and item.price_ton > 0
        ]

    model_prices: list[float] = []
    if listing.model:
        model_prices = [
            item.price_ton
            for item in listings
            if item.marketplace == listing.marketplace
            and _same_text(item.collection, listing.collection)
            and _same_text(item.model, listing.model)
            and item.external_id != listing.external_id
            and item.price_ton > 0
        ]

    if len(exact_prices) >= 3:
        prices = exact_prices
    elif len(model_prices) >= 3:
        prices = model_prices
    else:
        prices = collection_prices

    return FloorInfo(
        floor_ton=min(prices),
        robust_floor_ton=percentile(prices, 0.05),
        median_7d_ton=None,
        sample_size=len(prices),
    )


def floor_key(
    marketplace: str,
    collection: str,
    model: str | None = None,
    backdrop: str | None = None,
    symbol: str | None = None,
) -> str:
    return "|".join(
        [
            marketplace,
            collection.strip().lower(),
            (model or "").strip().lower(),
            (backdrop or "").strip().lower(),
            (symbol or "").strip().lower(),
        ]
    )


class FloorService:
    async def update_for_listings(self, session: AsyncSession, listings: list[Listing]) -> None:
        groups: dict[str, tuple[list[Listing], str | None, str | None, str | None]] = {}

        def add(
            key: str,
            listing: Listing,
            model: str | None = None,
            backdrop: str | None = None,
            symbol: str | None = None,
        ) -> None:
            if key not in groups:
                groups[key] = ([], model, backdrop, symbol)
            groups[key][0].append(listing)

        for listing in listings:
            add(floor_key(listing.marketplace, listing.collection), listing)
            if listing.model:
                add(
                    floor_key(listing.marketplace, listing.collection, listing.model),
                    listing,
                    model=listing.model,
                )
            if listing.model or listing.backdrop or listing.symbol:
                add(
                    floor_key(
                        listing.marketplace,
                        listing.collection,
                        listing.model,
                        listing.backdrop,
                        listing.symbol,
                    ),
                    listing,
                    model=listing.model,
                    backdrop=listing.backdrop,
                    symbol=listing.symbol,
                )

        now = datetime.now(UTC)
        since = now - timedelta(days=7)
        for key, (items, model, backdrop, symbol) in groups.items():
            prices = [item.price_ton for item in items if item.price_ton > 0]
            if not prices:
                continue

            # A model-only key is a useful middle ground between the collection
            # floor and the very sparse exact-traits floor.
            is_trait_group = bool(model or backdrop or symbol)
            if is_trait_group and len(prices) < 3:
                continue
            first = items[0]
            median_7d = await self._median_7d(
                session,
                first.marketplace,
                first.collection,
                since,
            )
            row = await session.scalar(select(FloorSnapshot).where(FloorSnapshot.floor_key == key))
            if row is None:
                row = FloorSnapshot(
                    floor_key=key,
                    marketplace=first.marketplace,
                    collection=first.collection,
                    model=model,
                    backdrop=backdrop,
                    symbol=symbol,
                    floor_ton=min(prices),
                    robust_floor_ton=percentile(prices, 0.05),
                    median_7d_ton=median_7d,
                    sample_size=len(prices),
                )
                session.add(row)
            else:
                row.floor_ton = min(prices)
                row.robust_floor_ton = percentile(prices, 0.05)
                row.median_7d_ton = median_7d
                row.sample_size = len(prices)
                row.updated_at = now

    async def _median_7d(
        self,
        session: AsyncSession,
        marketplace: str,
        collection: str,
        since: datetime,
    ) -> float | None:
        rows = (
            await session.scalars(
                select(PriceSnapshot.price_ton).where(
                    PriceSnapshot.marketplace == marketplace,
                    PriceSnapshot.collection == collection,
                    PriceSnapshot.seen_at >= since,
                )
            )
        ).all()
        if not rows:
            return None
        return float(statistics.median(list(rows)))

    async def get(
        self,
        session: AsyncSession,
        marketplace: str,
        collection: str,
        model: str | None = None,
        backdrop: str | None = None,
        symbol: str | None = None,
    ) -> FloorInfo | None:
        candidates = []
        if model or backdrop or symbol:
            candidates.append(floor_key(marketplace, collection, model, backdrop, symbol))
        if model:
            candidates.append(floor_key(marketplace, collection, model, None, None))
        candidates.append(floor_key(marketplace, collection))
        for key in candidates:
            row = await session.scalar(select(FloorSnapshot).where(FloorSnapshot.floor_key == key))
            if row is not None and (key == candidates[-1] or row.sample_size >= 3):
                return FloorInfo(
                    floor_ton=row.floor_ton,
                    robust_floor_ton=row.robust_floor_ton,
                    median_7d_ton=row.median_7d_ton,
                    sample_size=row.sample_size,
                    updated_at=row.updated_at,
                )
        return None
