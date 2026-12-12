from __future__ import annotations

import re

from hunter.db.tables import WatchRule
from hunter.domain import Deal, DealCriteria, FloorInfo, Listing, Marketplace


def _norm(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"[^a-z0-9а-я]+", "", value.casefold())


def _matches_any(value: str | None, allowed: list[str]) -> bool:
    if not allowed:
        return True
    return _norm(value) in {_norm(item) for item in allowed}


def criteria_from_rule(rule: WatchRule) -> DealCriteria:
    return DealCriteria(
        marketplace=rule.marketplace,
        collections=list(rule.collections or []),
        models=list(rule.models or []),
        backdrops=list(rule.backdrops or []),
        symbols=list(rule.symbols or []),
        max_price=rule.max_price,
        min_discount=rule.min_discount,
        min_rarity_score=rule.min_rarity_score,
    )


class DealEngine:
    def matches(self, criteria: DealCriteria, listing: Listing) -> bool:
        if criteria.marketplace not in {Marketplace.ANY.value, listing.marketplace}:
            return False
        if criteria.collections and not _matches_any(listing.collection, criteria.collections):
            return False
        if not _matches_any(listing.model, criteria.models):
            return False
        if not _matches_any(listing.backdrop, criteria.backdrops):
            return False
        if not _matches_any(listing.symbol, criteria.symbols):
            return False
        if criteria.max_price is not None and listing.price_ton > criteria.max_price:
            return False
        if listing.price_ton <= 0:
            return False
        return not (
            criteria.min_rarity_score > 0 and listing.rarity_score < criteria.min_rarity_score
        )

    def evaluate(
        self,
        criteria: DealCriteria,
        listing: Listing,
        floor: FloorInfo | None,
    ) -> Deal | None:
        if floor is None or not self.matches(criteria, listing):
            return None
        denominator = (
            floor.robust_floor_ton
            if floor.sample_size >= 5 and floor.robust_floor_ton > 0
            else floor.floor_ton
        )
        if denominator <= 0:
            return None
        discount = (denominator - listing.price_ton) / denominator
        if discount < criteria.min_discount:
            return None
        score = discount * 100.0 + min(listing.rarity_score, 12.0)
        return Deal(listing=listing, floor=floor, discount=discount, score=score)

    def rank(self, deals: list[Deal]) -> list[Deal]:
        return sorted(
            deals,
            key=lambda deal: (deal.score, deal.discount, -deal.listing.price_ton),
            reverse=True,
        )
