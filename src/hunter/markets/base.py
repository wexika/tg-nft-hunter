from __future__ import annotations

from abc import ABC, abstractmethod

from hunter.domain import Listing, MarketQuery


class MarketError(RuntimeError):
    pass


class MarketClient(ABC):
    name: str

    @abstractmethod
    async def search(self, query: MarketQuery) -> list[Listing]:
        raise NotImplementedError

    async def enrich(self, listing: Listing) -> Listing:
        return listing

    async def close(self) -> None:
        return None
