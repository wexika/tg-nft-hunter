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
        assert listing.price_ton == 8888
        assert listing.price_verified is True
        assert listing.sale_available is True
    finally:
        await client.close()


@pytest.mark.asyncio
@respx.mock
async def test_verify_uses_current_buy_price() -> None:
    client = FragmentClient()
    try:
        html = (FIXTURES / "fragment_item.html").read_text()
        html = html.replace('data-bid-amount="8888"', 'data-bid-amount="9000"')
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
        await client.verify(listing)
        assert listing.price_ton == 9000
        assert listing.price_verified is True
        assert listing.sale_available is True
    finally:
        await client.close()


@pytest.mark.asyncio
@respx.mock
async def test_verify_marks_unavailable_item() -> None:
    client = FragmentClient()
    try:
        html = "<html><body><p>This gift is not for sale</p></body></html>"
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
        await client.verify(listing)
        assert listing.price_verified is False
        assert listing.sale_available is False
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_ton_price_accepts_common_formats() -> None:
    client = FragmentClient()
    try:
        assert client._parse_item_details(
            '<html><body><button class="js-buy-now-btn" data-bid-amount="1,234.5">'
            "Buy</button></body></html>"
        ).price_ton == 1234.5
        assert client._parse_item_details(
            '<html><body><table><tr><td>Sell Price</td>'
            '<td><div class="table-cell-value">7,5 TON</div></td></tr></table></body></html>'
        ).price_ton == 7.5
        assert client._parse_item_details(
            '<html><body><button class="js-buy-now-btn" data-bid-amount="8,888,888">'
            "Buy</button></body></html>"
        ).price_ton == 8888888
    finally:
        await client.close()
