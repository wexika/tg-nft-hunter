from __future__ import annotations

from pathlib import Path

import httpx
import pytest
import respx

from hunter.domain import Listing
from hunter.markets.fragment import FragmentClient

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.asyncio
async def test_parse_listings() -> None:
    client = FragmentClient()
    try:
        html = (FIXTURES / "fragment_listing.html").read_text()
        items = client._parse_listings(html, "plushpepe")
        assert len(items) == 2
        assert items[0].external_id == "plushpepe-1715"
        assert items[0].price_ton == 8888
        assert items[0].url.endswith("/gift/plushpepe-1715")
        assert items[1].price_ton == 9999
    finally:
        await client.close()


@pytest.mark.asyncio
@respx.mock
async def test_enrich_item() -> None:
    client = FragmentClient()
    try:
        html = (FIXTURES / "fragment_item.html").read_text()
        respx.get("https://fragment.com/gift/plushpepe-1715").mock(
            return_value=httpx.Response(200, text=html)
        )
        listing = Listing(
            marketplace="fragment",
            external_id="plushpepe-1715",
            collection="plushpepe",
            price_ton=8888,
            url="https://fragment.com/gift/plushpepe-1715",
        )
        await client.enrich(listing)
        assert listing.model == "Pumpkin"
        assert listing.model_rarity == 3.0
        assert listing.backdrop == "Amber"
        assert listing.backdrop_rarity == 1.5
        assert listing.symbol == "Boat"
        assert listing.symbol_rarity == 0.5
    finally:
        await client.close()
