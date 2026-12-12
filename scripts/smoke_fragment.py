"""Live Fragment smoke test: search, price parsing and trait enrichment."""

from __future__ import annotations

import asyncio

from hunter.domain import MarketQuery
from hunter.markets.fragment import FragmentClient


async def main() -> None:
    client = FragmentClient()
    try:
        collections = await client.collections()
        print(f"collections: {len(collections)}")
        if collections:
            print("first:", collections[:3])
        slug = "plushpepe"
        listings = await client.search(MarketQuery(collections=[slug], limit=5))
        print(f"listings: {len(listings)}")
        for item in listings[:5]:
            print(f"{item.external_id} | {item.price_ton} TON | {item.url}")
        await client.enrich_many(listings, limit=3)
        for item in listings[:3]:
            print(
                f"enriched {item.external_id}: model={item.model} ({item.model_rarity}%), "
                f"backdrop={item.backdrop} ({item.backdrop_rarity}%), "
                f"symbol={item.symbol} ({item.symbol_rarity}%)"
            )
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
