from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum


class Marketplace(StrEnum):
    FRAGMENT = "fragment"
    MRKT = "mrkt"
    ANY = "any"


MARKET_LABELS = {
    Marketplace.FRAGMENT: "Fragment",
    Marketplace.MRKT: "MRKT",
    Marketplace.ANY: "Обе площадки",
}


@dataclass(slots=True)
class Listing:
    marketplace: str
    external_id: str
    collection: str
    price_ton: float
    title: str = ""
    number: int | None = None
    model: str | None = None
    backdrop: str | None = None
    symbol: str | None = None
    model_rarity: float | None = None
    backdrop_rarity: float | None = None
    symbol_rarity: float | None = None
    mintable: bool | None = None
    url: str = ""
    image_url: str = ""
    price_verified: bool = False
    sale_available: bool | None = None
    first_seen_at: datetime | None = None
    last_seen_at: datetime | None = None

    @property
    def display_name(self) -> str:
        if self.title:
            return self.title
        if self.number is not None:
            return f"{self.collection} #{self.number}"
        return self.collection

    @property
    def rarity_product(self) -> float | None:
        values = [
            value
            for value in (self.model_rarity, self.backdrop_rarity, self.symbol_rarity)
            if value is not None
        ]
        if not values:
            return None
        product = 1.0
        for percent in values:
            product *= max(percent, 0.01) / 100.0
        return product

    @property
    def rarity_score(self) -> float:
        product = self.rarity_product
        if not product:
            return 0.0
        return max(0.0, -math.log10(product))

    def rarity_summary(self) -> str:
        parts = []
        for label, value in (
            ("Модель", self.model_rarity),
            ("Фон", self.backdrop_rarity),
            ("Символ", self.symbol_rarity),
        ):
            if value is not None:
                parts.append(f"{label} {value:.2f}%")
        return " · ".join(parts)


@dataclass(slots=True)
class MarketQuery:
    collections: list[str] = field(default_factory=list)
    models: list[str] = field(default_factory=list)
    backdrops: list[str] = field(default_factory=list)
    symbols: list[str] = field(default_factory=list)
    min_price: float | None = None
    max_price: float | None = None
    limit: int = 20
    cursor: str | None = None
    sort: str = "price"


@dataclass(slots=True)
class DealCriteria:
    marketplace: str = Marketplace.ANY.value
    collections: list[str] = field(default_factory=list)
    models: list[str] = field(default_factory=list)
    backdrops: list[str] = field(default_factory=list)
    symbols: list[str] = field(default_factory=list)
    max_price: float | None = None
    min_discount: float = 0.15
    min_rarity_score: float = 0.0


@dataclass(slots=True)
class FloorInfo:
    floor_ton: float
    robust_floor_ton: float
    median_7d_ton: float | None
    sample_size: int
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(slots=True)
class Deal:
    listing: Listing
    floor: FloorInfo
    discount: float
    score: float

    @property
    def discount_percent(self) -> float:
        return self.discount * 100.0
