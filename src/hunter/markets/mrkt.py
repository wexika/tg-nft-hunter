from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import httpx

from hunter.domain import Listing, Marketplace, MarketQuery
from hunter.markets.base import MarketClient, MarketError
from hunter.markets.mrkt_auth import MrktAuth

logger = logging.getLogger(__name__)

_HEADERS = {
    "Accept": "*/*",
    "Accept-Language": "ru-RU,ru;q=0.8,en-US;q=0.7",
    "Origin": "https://cdn.tgmrkt.io",
    "Referer": "https://cdn.tgmrkt.io/",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/126.0.0.0 Safari/537.36"
    ),
}


def _nano_to_ton(value: Any) -> float:
    try:
        number = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    if number > 1_000_000:
        return number / 1_000_000_000
    return number


def _per_mille_to_percent(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value) / 10.0
    except (TypeError, ValueError):
        return None


def _collection_slug(name: str) -> str:
    return "".join(ch for ch in name.lower() if ch.isalnum())


class MrktClient(MarketClient):
    name = Marketplace.MRKT.value

    def __init__(
        self,
        api_base: str = "https://api.tgmrkt.io/api/v1",
        token: str = "",
        auth: MrktAuth | None = None,
        proxy_url: str = "",
    ) -> None:
        self.api_base = api_base.rstrip("/")
        self.token = token
        self.auth = auth
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0),
            follow_redirects=True,
            headers=_HEADERS,
            proxy=proxy_url or None,
        )
        self._token_lock = asyncio.Lock()
        self._last_request = 0.0
        self._throttle_lock = asyncio.Lock()
        self._collection_aliases_cache: dict[str, str] = {}
        self._collections_loaded_at = 0.0

    async def close(self) -> None:
        await self._client.aclose()

    async def _throttle(self) -> None:
        async with self._throttle_lock:
            elapsed = time.monotonic() - self._last_request
            if elapsed < 1.2:
                await asyncio.sleep(1.2 - elapsed)
            self._last_request = time.monotonic()

    async def _ensure_token(self, force: bool = False) -> str:
        async with self._token_lock:
            if self.token and not force:
                return self.token
            if self.auth is None:
                raise MarketError(
                    "MRKT_AUTH_TOKEN не задан. Укажите токен в .env или настройте обновление."
                )
            self.token = await self.auth.refresh()
            return self.token

    async def _request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
    ) -> Any:
        for attempt in range(2):
            token = await self._ensure_token(force=attempt > 0)
            headers = {**self._client.headers, "Authorization": token}
            await self._throttle()
            try:
                response = await self._client.request(
                    method,
                    f"{self.api_base}/{path.lstrip('/')}",
                    json=payload,
                    headers=headers,
                )
            except httpx.HTTPError as exc:
                raise MarketError(f"MRKT request failed: {exc}") from exc

            if response.status_code == 404:
                return None
            if response.status_code in {401, 403} and attempt == 0:
                logger.info("MRKT token rejected, refreshing")
                continue
            if response.status_code == 429:
                raise MarketError("MRKT rate limit: слишком много запросов, увеличьте интервал")
            if response.status_code >= 400:
                raise MarketError(f"MRKT HTTP {response.status_code}: {response.text[:200]}")
            try:
                return response.json()
            except ValueError as exc:
                raise MarketError("MRKT returned non-JSON response") from exc
        raise MarketError("MRKT request failed after token refresh")

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        data = await self._request("POST", path, payload)
        if data is None:
            raise MarketError(f"MRKT HTTP 404: {path}")
        return data

    async def _get(self, path: str) -> Any:
        return await self._request("GET", path)

    async def _collection_aliases(self) -> dict[str, str]:
        """Map bot/Fragment-style collection identifiers to MRKT names.

        The bot stores Fragment slugs such as ``plushpepe``. MRKT expects
        display names such as ``Plush Pepe`` in ``collectionNames``. Fetching
        the collection dictionary once avoids sending unknown names to the
        market search endpoint.
        """
        now = time.monotonic()
        if self._collection_aliases_cache and now - self._collections_loaded_at < 600:
            return self._collection_aliases_cache

        try:
            data = await self._get("/gifts/collections")
        except MarketError as exc:
            logger.warning("Cannot load MRKT collections: %s", exc)
            return self._collection_aliases_cache
        if data is None:
            return self._collection_aliases_cache

        items: Any = data
        if isinstance(data, dict):
            items = (
                data.get("collections")
                or data.get("items")
                or data.get("data")
                or []
            )
        if not isinstance(items, list):
            logger.warning("Unexpected MRKT collections response: %r", type(data))
            return self._collection_aliases_cache

        aliases: dict[str, str] = {}
        for item in items:
            if isinstance(item, str):
                name = item.strip()
            elif isinstance(item, dict):
                name = str(
                    item.get("name")
                    or item.get("collectionName")
                    or item.get("title")
                    or ""
                ).strip()
            else:
                continue
            if not name:
                continue
            key = _collection_slug(name)
            if not key:
                continue
            aliases[key] = name
            # Fragment slugs are often singular while MRKT names are plural
            # (plushpepe -> "Plush Pepes") or the other way round.
            if key.endswith("s") and len(key) > 1:
                aliases.setdefault(key[:-1], name)

        if aliases:
            self._collection_aliases_cache = aliases
            self._collections_loaded_at = now
        else:
            logger.warning("MRKT collections response is empty")
        return aliases

    async def _resolve_collections(self, values: list[str]) -> list[str]:
        if not values:
            return []
        aliases = await self._collection_aliases()
        resolved: list[str] = []
        for value in values:
            raw = str(value).strip()
            if not raw:
                continue
            key = _collection_slug(raw)
            name = aliases.get(key)
            if name is None and key.endswith("s"):
                name = aliases.get(key[:-1])
            if name is None:
                logger.warning(
                    "MRKT collection %r not found in /gifts/collections; sending as-is",
                    raw,
                )
                name = raw
            if name not in resolved:
                resolved.append(name)
        return resolved

    async def search(self, query: MarketQuery) -> list[Listing]:
        result: list[Listing] = []
        cursor = query.cursor or ""
        seen: set[str] = set()
        pages = 0
        collection_names = await self._resolve_collections(query.collections)
        while len(result) < query.limit and pages < 5:
            pages += 1
            payload = {
                "collectionNames": collection_names,
                "modelNames": query.models,
                "backdropNames": query.backdrops,
                "symbolNames": query.symbols,
                "ordering": "Price",
                "lowToHigh": True,
                "maxPrice": None,
                "minPrice": None,
                "number": None,
                "count": min(20, max(1, query.limit - len(result))),
                "cursor": cursor,
                "query": None,
                "removeSelfSales": None,
                "giftType": None,
                "isPremarket": None,
                "isNew": None,
                "luckyBuy": None,
                "luckybuyCashback": None,
                "craftable": None,
                "isCrafted": None,
                "receiveMethod": None,
                "tgCanBeCraftedFrom": None,
                "isTransferable": None,
                "availableForStaking": None,
                "forGame": None,
            }
            data = await self._post("/gifts/saling", payload)
            gifts = data.get("gifts") or []
            if not gifts:
                logger.info(
                    "MRKT search returned 0 gifts (collections=%s, cursor=%s)",
                    collection_names or "*",
                    cursor or "start",
                )
            for gift in gifts:
                listing = self._to_listing(gift)
                if listing is None or listing.external_id in seen:
                    continue
                if query.min_price is not None and listing.price_ton < query.min_price:
                    continue
                if query.max_price is not None and listing.price_ton > query.max_price:
                    continue
                seen.add(listing.external_id)
                result.append(listing)
                if len(result) >= query.limit:
                    break
            cursor = str(data.get("cursor") or "")
            if not cursor or not gifts:
                break
        return result

    async def verify(self, listing: Listing) -> Listing:
        try:
            data = await self._get(f"/gifts/gift/{listing.external_id}")
        except MarketError as exc:
            logger.warning("Cannot verify MRKT price for %s: %s", listing.external_id, exc)
            listing.price_verified = False
            return listing
        if data is None:
            listing.price_verified = False
            listing.sale_available = False
            return listing

        raw_gift = data.get("gift")
        gift: dict[str, Any] = raw_gift if isinstance(raw_gift, dict) else data
        price = _nano_to_ton(gift.get("salePrice") or gift.get("price"))
        if price <= 0:
            listing.price_verified = False
            listing.sale_available = False
            return listing

        listing.price_ton = price
        listing.price_verified = True
        listing.sale_available = True
        for attr, key in (
            ("model", "modelName"),
            ("backdrop", "backdropName"),
            ("symbol", "symbolName"),
        ):
            value = gift.get(key)
            if value:
                setattr(listing, attr, str(value))
        for attr, key in (
            ("model_rarity", "modelRarityPerMille"),
            ("backdrop_rarity", "backdropRarityPerMille"),
            ("symbol_rarity", "symbolRarityPerMille"),
        ):
            value = _per_mille_to_percent(gift.get(key))
            if value is not None:
                setattr(listing, attr, value)
        return listing

    def _to_listing(self, gift: dict[str, Any]) -> Listing | None:
        sale_price = _nano_to_ton(gift.get("salePrice"))
        if sale_price <= 0:
            return None
        collection = str(gift.get("collectionName") or gift.get("collection") or "Unknown")
        number_raw = gift.get("number") or gift.get("tgId")
        try:
            number = int(number_raw) if number_raw is not None else None
        except (TypeError, ValueError):
            number = None
        external_id = str(gift.get("id") or gift.get("giftId") or gift.get("name") or "")
        if not external_id:
            return None
        title = str(gift.get("title") or gift.get("name") or collection)
        if number and "#" not in title:
            title = f"{title} #{number}"
        slug = _collection_slug(collection)
        image_url = str(gift.get("imageUrl") or gift.get("image") or "")
        if not image_url and slug and number:
            image_url = f"https://nft.fragment.com/gift/{slug}-{number}.medium.jpg"
        return Listing(
            marketplace=self.name,
            external_id=external_id,
            collection=collection,
            number=number,
            title=title,
            price_ton=sale_price,
            model=gift.get("modelName"),
            backdrop=gift.get("backdropName"),
            symbol=gift.get("symbolName"),
            model_rarity=_per_mille_to_percent(gift.get("modelRarityPerMille")),
            backdrop_rarity=_per_mille_to_percent(gift.get("backdropRarityPerMille")),
            symbol_rarity=_per_mille_to_percent(gift.get("symbolRarityPerMille")),
            mintable=gift.get("mintable") if "mintable" in gift else gift.get("isMintable"),
            url=f"https://tgmrkt.io/gift/{external_id}",
            image_url=image_url,
        )
