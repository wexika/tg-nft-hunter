from __future__ import annotations

import json

import httpx
import pytest
import respx

from hunter.domain import Listing, MarketQuery
from hunter.markets.mrkt import MrktClient, _nano_to_ton, _per_mille_to_percent


def test_price_helpers() -> None:
    assert _nano_to_ton(1_500_000_000) == 1.5
    assert _nano_to_ton("2000000000") == 2.0
    assert _nano_to_ton(2.5) == 2.5
    assert _nano_to_ton(None) == 0.0
    assert _per_mille_to_percent(30) == 3.0
    assert _per_mille_to_percent(None) is None


@pytest.mark.asyncio
async def test_map_gift() -> None:
    client = MrktClient(token="test")
    try:
        listing = client._to_listing(
            {
                "id": "abc123",
                "collectionName": "Plush Pepe",
                "number": 1715,
                "salePrice": 1_500_000_000,
                "modelName": "Pumpkin",
                "backdropName": "Amber",
                "symbolName": "Boat",
                "modelRarityPerMille": 30,
                "backdropRarityPerMille": 15,
                "symbolRarityPerMille": 5,
                "mintable": True,
            }
        )
        assert listing is not None
        assert listing.price_ton == 1.5
        assert listing.external_id == "abc123"
        assert listing.number == 1715
        assert listing.model_rarity == 3.0
        assert listing.collection == "Plush Pepe"
        assert client._to_listing({"salePrice": 0}) is None
    finally:
        await client.close()


@pytest.mark.asyncio
@respx.mock
async def test_verify_uses_detail_price() -> None:
    client = MrktClient(token="test")
    try:
        respx.get("https://api.tgmrkt.io/api/v1/gifts/gift/abc123").mock(
            return_value=httpx.Response(200, json={"salePrice": 2_000_000_000})
        )
        listing = Listing(
            marketplace="mrkt",
            external_id="abc123",
            collection="Plush Pepe",
            price_ton=1.5,
            url="https://tgmrkt.io/gift/abc123",
        )
        await client.verify(listing)
        assert listing.price_ton == 2.0
        assert listing.price_verified is True
        assert listing.sale_available is True
    finally:
        await client.close()


@pytest.mark.asyncio
@respx.mock
async def test_verify_marks_missing_gift_unavailable() -> None:
    client = MrktClient(token="test")
    try:
        respx.get("https://api.tgmrkt.io/api/v1/gifts/gift/abc123").mock(
            return_value=httpx.Response(404, json={"error": "not found"})
        )
        listing = Listing(
            marketplace="mrkt",
            external_id="abc123",
            collection="Plush Pepe",
            price_ton=1.5,
            url="https://tgmrkt.io/gift/abc123",
        )
        await client.verify(listing)
        assert listing.price_verified is False
        assert listing.sale_available is False
    finally:
        await client.close()


@pytest.mark.asyncio
@respx.mock
async def test_search_sends_current_mrkt_filters() -> None:
    client = MrktClient(token="test")
    try:
        respx.get("https://api.tgmrkt.io/api/v1/gifts/collections").mock(
            return_value=httpx.Response(200, json=[{"name": "Plush Pepe"}])
        )
        route = respx.post("https://api.tgmrkt.io/api/v1/gifts/saling").mock(
            return_value=httpx.Response(200, json={"gifts": [], "cursor": ""})
        )
        await client.search(MarketQuery(collections=["Plush Pepe"], limit=1))
        payload = json.loads(route.calls[0].request.content)
        assert payload["collectionNames"] == ["Plush Pepe"]
        assert payload["removeSelfSales"] is None
        assert payload["giftType"] is None
        assert payload["isPremarket"] is None
        assert payload["ordering"] == "Price"
        assert "promotedFirst" not in payload
        assert "mintable" not in payload
    finally:
        await client.close()


@pytest.mark.asyncio
@respx.mock
async def test_search_resolves_fragment_slugs_to_mrkt_collection_names() -> None:
    client = MrktClient(token="test")
    try:
        respx.get("https://api.tgmrkt.io/api/v1/gifts/collections").mock(
            return_value=httpx.Response(
                200,
                json=[
                    {"name": "Plush Pepes"},
                    {"name": "Money Pot"},
                    {"name": "Durov’s Glasses"},
                ],
            )
        )
        route = respx.post("https://api.tgmrkt.io/api/v1/gifts/saling").mock(
            return_value=httpx.Response(200, json={"gifts": [], "cursor": ""})
        )
        await client.search(
            MarketQuery(
                collections=["plushpepe", "moneypot", "durovsglasses"],
                limit=1,
            )
        )
        payload = json.loads(route.calls[0].request.content)
        assert payload["collectionNames"] == [
            "Plush Pepes",
            "Money Pot",
            "Durov’s Glasses",
        ]
    finally:
        await client.close()


@pytest.mark.asyncio
@respx.mock
async def test_search_without_collections_does_not_load_collection_map() -> None:
    client = MrktClient(token="test")
    try:
        collections_route = respx.get(
            "https://api.tgmrkt.io/api/v1/gifts/collections"
        ).mock(return_value=httpx.Response(200, json=[]))
        respx.post("https://api.tgmrkt.io/api/v1/gifts/saling").mock(
            return_value=httpx.Response(200, json={"gifts": [], "cursor": ""})
        )
        await client.search(MarketQuery(limit=1))
        assert not collections_route.called
    finally:
        await client.close()
