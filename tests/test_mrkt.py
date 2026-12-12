from __future__ import annotations

import pytest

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
