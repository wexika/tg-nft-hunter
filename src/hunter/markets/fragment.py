from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from hunter.domain import Listing, Marketplace, MarketQuery
from hunter.markets.base import MarketClient, MarketError

logger = logging.getLogger(__name__)

_AJ_INIT_RE = re.compile(r"ajInit\((\{.*?\})\);", re.DOTALL)
_SLUG_RE = re.compile(r"/gift/([a-z0-9-]+)-(\d+)")
_DETAILS_TTL_SECONDS = 15.0


@dataclass(slots=True)
class ItemDetails:
    price_ton: float | None = None
    sale_available: bool | None = None
    traits: dict[str, tuple[str, float]] = field(default_factory=dict)


def _ton_price(value: object) -> float | None:
    if value is None:
        return None
    text = str(value).replace("\xa0", "").replace(" ", "").replace("TON", "")
    text = re.sub(r"[^0-9,.-]", "", text)
    if not text:
        return None
    if "," in text and "." in text:
        text = text.replace(",", "")
    elif "," in text:
        groups = text.split(",")
        if all(group.isdigit() for group in groups) and all(
            len(group) == 3 for group in groups[1:]
        ):
            text = "".join(groups)
        else:
            text = text.replace(",", ".")
    try:
        price = float(text)
    except ValueError:
        return None
    return price if price > 0 else None


class FragmentClient(MarketClient):
    name = Marketplace.FRAGMENT.value

    def __init__(self, base_url: str = "https://fragment.com") -> None:
        self.base_url = base_url.rstrip("/")
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(30.0),
            follow_redirects=True,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/126.0.0.0 Safari/537.36"
                ),
                "Accept-Language": "en-US,en;q=0.9,ru;q=0.8",
            },
        )
        self._api_url: str | None = None
        self._session_at: datetime | None = None
        self._session_lock = asyncio.Lock()
        self._collections_cache: list[dict[str, str]] = []
        self._collections_at: datetime | None = None
        self._details_cache: dict[str, tuple[float, ItemDetails]] = {}
        self._last_request = 0.0
        self._throttle_lock = asyncio.Lock()

    async def close(self) -> None:
        await self._client.aclose()

    async def _throttle(self) -> None:
        async with self._throttle_lock:
            elapsed = time.monotonic() - self._last_request
            if elapsed < 0.25:
                await asyncio.sleep(0.25 - elapsed)
            self._last_request = time.monotonic()

    def _page_url(self, collection: str | None) -> str:
        path = f"/gifts/{collection}" if collection else "/gifts"
        return f"{self.base_url}{path}?filter=sale&sort=price"

    async def _ensure_session(self, force: bool = False) -> str:
        async with self._session_lock:
            if (
                not force
                and self._api_url
                and self._session_at
                and datetime.now(UTC) - self._session_at < timedelta(minutes=10)
            ):
                return self._api_url

            await self._throttle()
            try:
                response = await self._client.get(
                    "/gifts", params={"filter": "sale", "sort": "price"}
                )
                response.raise_for_status()
            except httpx.HTTPError as exc:
                raise MarketError(f"Fragment session request failed: {exc}") from exc

            match = _AJ_INIT_RE.search(response.text)
            if not match:
                raise MarketError("Fragment ajInit payload not found; markup may have changed")
            try:
                config = json.loads(match.group(1))
            except json.JSONDecodeError as exc:
                raise MarketError("Fragment ajInit payload is not valid JSON") from exc

            api_url = str(config.get("apiUrl") or "")
            if not api_url:
                raise MarketError("Fragment apiUrl is missing")
            self._api_url = urljoin(self.base_url + "/", api_url)
            self._session_at = datetime.now(UTC)
            logger.debug("Fragment session refreshed")
            return self._api_url

    async def _search_page(
        self,
        collection: str | None,
        query: MarketQuery,
        cursor: str | None,
    ) -> list[Listing]:
        api_url = await self._ensure_session()
        page_url = self._page_url(collection)
        data = {
            "type": "gifts",
            "collection": collection or "",
            "sort": query.sort if query.sort in {"price", "recent"} else "price",
            "filter": "sale",
            "view": "",
            "query": "",
            "method": "searchAuctions",
            "attr[Model]": json.dumps(query.models, ensure_ascii=False) if query.models else "",
            "attr[Backdrop]": (
                json.dumps(query.backdrops, ensure_ascii=False) if query.backdrops else ""
            ),
            "attr[Symbol]": json.dumps(query.symbols, ensure_ascii=False) if query.symbols else "",
        }
        if cursor:
            data["offset_id"] = cursor
        headers = {
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "X-Requested-With": "XMLHttpRequest",
            "X-Aj-Referer": page_url,
            "Referer": page_url,
            "Origin": self.base_url,
        }

        for attempt in range(2):
            await self._throttle()
            try:
                response = await self._client.post(api_url, data=data, headers=headers)
                response.raise_for_status()
                payload = response.json()
            except (httpx.HTTPError, ValueError) as exc:
                if attempt == 0:
                    await self._ensure_session(force=True)
                    continue
                raise MarketError(f"Fragment search failed: {exc}") from exc

            if not payload.get("ok"):
                if attempt == 0:
                    await self._ensure_session(force=True)
                    continue
                raise MarketError(f"Fragment search rejected: {payload.get('error') or payload}")

            return self._parse_listings(str(payload.get("html") or ""), collection)
        return []

    async def search(self, query: MarketQuery) -> list[Listing]:
        collections: list[str | None] = list(query.collections) or [None]
        result: list[Listing] = []
        seen: set[str] = set()
        for collection in collections:
            if len(result) >= query.limit:
                break
            listings = await self._search_page(
                collection,
                query,
                query.cursor,
            )
            for listing in listings:
                if listing.external_id in seen:
                    continue
                seen.add(listing.external_id)
                result.append(listing)
                if len(result) >= query.limit:
                    break
        return result

    def _parse_listings(self, html: str, collection: str | None) -> list[Listing]:
        if not html:
            return []
        soup = BeautifulSoup(html, "html.parser")
        result: list[Listing] = []
        for item in soup.select("a.tm-grid-item"):
            href = item.get("href")
            if not isinstance(href, str) or not href:
                continue
            match = _SLUG_RE.search(href)
            if not match:
                continue
            slug, raw_number = match.groups()
            price_el = item.select_one(".tm-grid-item-value")
            if price_el is None:
                continue
            price = _ton_price(price_el.get_text(strip=True))
            if price is None:
                continue
            name_el = item.select_one(".item-name")
            image_el = item.select_one("img.tm-grid-thumb") or item.select_one("img")
            image_url = ""
            if image_el and image_el.get("src"):
                image_url = urljoin(self.base_url + "/", str(image_el.get("src")))
            result.append(
                Listing(
                    marketplace=self.name,
                    external_id=f"{slug}-{raw_number}",
                    collection=collection or slug,
                    number=int(raw_number),
                    title=name_el.get_text(strip=True) if name_el else f"{slug} #{raw_number}",
                    price_ton=price,
                    url=f"{self.base_url}/gift/{slug}-{raw_number}",
                    image_url=image_url,
                )
            )
        return result

    async def collections(self) -> list[dict[str, str]]:
        if (
            self._collections_cache
            and self._collections_at
            and datetime.now(UTC) - self._collections_at < timedelta(hours=1)
        ):
            return self._collections_cache
        try:
            await self._throttle()
            response = await self._client.get("/gifts")
            response.raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning("Cannot load Fragment collections: %s", exc)
            return self._collections_cache

        soup = BeautifulSoup(response.text, "html.parser")
        seen: set[str] = set()
        items: list[dict[str, str]] = []
        for link in soup.select("a.js-choose-collection-item[data-value]"):
            slug = str(link.get("data-value") or "").strip()
            if not slug or slug in seen:
                continue
            name_el = link.select_one(".tm-main-filters-name")
            if not name_el:
                continue
            seen.add(slug)
            items.append({"slug": slug, "name": name_el.get_text(strip=True)})
        self._collections_cache = items
        self._collections_at = datetime.now(UTC)
        return items

    def _parse_item_details(self, html: str) -> ItemDetails:
        soup = BeautifulSoup(html, "html.parser")
        details = ItemDetails()

        buy_button = soup.select_one(".js-buy-now-btn[data-bid-amount]")
        if buy_button is not None:
            details.price_ton = _ton_price(buy_button.get("data-bid-amount"))
            if details.price_ton is not None:
                details.sale_available = True

        if details.price_ton is None:
            for row in soup.select("tr"):
                cells = row.select("td")
                if len(cells) < 2:
                    continue
                label = cells[0].get_text(" ", strip=True).casefold()
                if label not in {"sell price", "sale price", "price"}:
                    continue
                value_el = cells[1].select_one(
                    ".table-cell-value, .tm-value, .table-cell-value-link"
                )
                if value_el is None:
                    continue
                details.price_ton = _ton_price(value_el.get_text(" ", strip=True))
                if details.price_ton is not None:
                    details.sale_available = True
                    break

        page_text = soup.get_text(" ", strip=True).casefold()
        if details.price_ton is None and any(
            marker in page_text
            for marker in ("not for sale", "sale ended", "no longer for sale")
        ):
            details.sale_available = False

        for row in soup.select("tr"):
            cells = row.select("td")
            if len(cells) < 2:
                continue
            label = cells[0].get_text(" ", strip=True)
            if label not in {"Model", "Backdrop", "Symbol"}:
                continue
            value_el = cells[1].select_one(".table-cell-value-link")
            rarity_el = cells[1].select_one(".tm-rarity")
            if not value_el:
                continue
            rarity = 0.0
            if rarity_el:
                raw = rarity_el.get_text(strip=True).replace("%", "").replace(",", ".").strip()
                try:
                    rarity = float(raw)
                except ValueError:
                    rarity = 0.0
            details.traits[label] = (value_el.get_text(strip=True), rarity)
        return details

    async def _load_details(
        self,
        listing: Listing,
        force: bool = False,
    ) -> ItemDetails:
        cached = self._details_cache.get(listing.external_id)
        if (
            not force
            and cached is not None
            and time.monotonic() - cached[0] < _DETAILS_TTL_SECONDS
        ):
            return cached[1]
        await self._throttle()
        response = await self._client.get(listing.url)
        response.raise_for_status()
        details = self._parse_item_details(response.text)
        self._details_cache[listing.external_id] = (time.monotonic(), details)
        return details

    def _apply_details(self, listing: Listing, details: ItemDetails) -> None:
        if details.price_ton is not None:
            listing.price_ton = details.price_ton
            listing.price_verified = True
            listing.sale_available = True
        else:
            listing.price_verified = False
            listing.sale_available = details.sale_available

        if "Model" in details.traits:
            listing.model, listing.model_rarity = details.traits["Model"]
        if "Backdrop" in details.traits:
            listing.backdrop, listing.backdrop_rarity = details.traits["Backdrop"]
        if "Symbol" in details.traits:
            listing.symbol, listing.symbol_rarity = details.traits["Symbol"]

    async def enrich(self, listing: Listing) -> Listing:
        if not listing.url:
            return listing
        try:
            details = await self._load_details(listing)
        except (httpx.HTTPError, MarketError) as exc:
            logger.debug("Cannot enrich %s: %s", listing.external_id, exc)
            return listing
        self._apply_details(listing, details)
        return listing

    async def verify(self, listing: Listing) -> Listing:
        if not listing.url:
            listing.price_verified = False
            return listing
        try:
            details = await self._load_details(listing, force=True)
        except (httpx.HTTPError, MarketError) as exc:
            logger.warning("Cannot verify price for %s: %s", listing.external_id, exc)
            listing.price_verified = False
            return listing
        self._apply_details(listing, details)
        if not listing.price_verified:
            logger.warning(
                "Fragment did not expose a buy-now price for %s; skip alert",
                listing.external_id,
            )
        return listing

    async def enrich_many(self, listings: list[Listing], limit: int = 12) -> list[Listing]:
        targets = [item for item in listings if item.model is None][:limit]
        if not targets:
            return listings
        semaphore = asyncio.Semaphore(4)

        async def run(item: Listing) -> None:
            async with semaphore:
                await self.enrich(item)

        await asyncio.gather(*(run(item) for item in targets), return_exceptions=True)
        return listings
