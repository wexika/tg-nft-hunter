from __future__ import annotations

import asyncio
import html
import logging
import time

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from hunter.config import Settings
from hunter.domain import Deal

logger = logging.getLogger(__name__)


def fmt_ton(value: float | None) -> str:
    if value is None:
        return "—"
    if value >= 100:
        return f"{value:,.0f}".replace(",", " ")
    if value >= 1:
        return f"{value:,.2f}".replace(",", " ")
    return f"{value:.4f}"


def _usd(settings: Settings, value: float | None) -> str:
    if value is None or settings.ton_usd_rate <= 0:
        return ""
    return f" (~${value * settings.ton_usd_rate:,.0f})"


def format_deal(deal: Deal, settings: Settings, rule_name: str = "") -> str:
    listing = deal.listing
    floor = deal.floor
    use_robust = floor.sample_size >= 5 and floor.robust_floor_ton > 0
    shown_floor = floor.robust_floor_ton if use_robust else floor.floor_ton
    floor_label = "Робастный флор" if use_robust else "Флор"
    lines = [
        f"<b>{html.escape(listing.display_name)}</b>",
        f"Маркетплейс: <b>{html.escape(listing.marketplace.upper())}</b>",
        f"Цена: <b>{fmt_ton(listing.price_ton)} TON</b>{_usd(settings, listing.price_ton)}",
        f"{floor_label}: {fmt_ton(shown_floor)} TON · "
        f"скидка <b>{deal.discount_percent:.1f}%</b>",
    ]
    if deal.floor.median_7d_ton:
        lines.append(f"Медиана 7д: {fmt_ton(deal.floor.median_7d_ton)} TON")
    if listing.model or listing.backdrop or listing.symbol:
        traits = " / ".join(
            part
            for part in (
                f"Модель: {html.escape(listing.model)}" if listing.model else "",
                f"Фон: {html.escape(listing.backdrop)}" if listing.backdrop else "",
                f"Символ: {html.escape(listing.symbol)}" if listing.symbol else "",
            )
            if part
        )
        lines.append(traits)
        rarity = listing.rarity_summary()
        if rarity:
            lines.append(f"Редкость: {html.escape(rarity)}")
    if rule_name:
        lines.append(f"Фильтр: {html.escape(rule_name)}")
    return "\n".join(lines)


def deal_keyboard(deal: Deal, rule_id: int | None) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="Открыть лот", url=deal.listing.url)],
    ]
    if rule_id is not None:
        rows.append(
            [
                InlineKeyboardButton(
                    text="Отключить фильтр",
                    callback_data=f"rule:off:{rule_id}",
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


class AlertService:
    def __init__(self, bot: Bot, settings: Settings) -> None:
        self.bot = bot
        self.settings = settings
        self._lock = asyncio.Lock()
        self._last_sent = 0.0

    async def _throttle(self) -> None:
        interval = 60.0 / max(1, self.settings.max_alerts_per_minute)
        async with self._lock:
            elapsed = time.monotonic() - self._last_sent
            if elapsed < interval:
                await asyncio.sleep(interval - elapsed)
            self._last_sent = time.monotonic()

    async def send_deal(
        self,
        user_id: int,
        deal: Deal,
        rule_name: str = "",
        rule_id: int | None = None,
    ) -> bool:
        await self._throttle()
        caption = format_deal(deal, self.settings, rule_name)
        keyboard = deal_keyboard(deal, rule_id)
        try:
            if deal.listing.image_url:
                await self.bot.send_photo(
                    chat_id=user_id,
                    photo=deal.listing.image_url,
                    caption=caption,
                    reply_markup=keyboard,
                )
            else:
                await self.bot.send_message(
                    chat_id=user_id,
                    text=caption,
                    reply_markup=keyboard,
                    disable_web_page_preview=False,
                )
            return True
        except TelegramAPIError as exc:
            logger.warning("Cannot send alert to %s: %s", user_id, exc)
            try:
                await self.bot.send_message(
                    chat_id=user_id,
                    text=caption + f'\n\n<a href="{deal.listing.url}">Открыть лот</a>',
                )
                return True
            except TelegramAPIError:
                return False

    async def broadcast(self, user_ids: list[int], text: str) -> int:
        sent = 0
        for user_id in user_ids:
            await self._throttle()
            try:
                await self.bot.send_message(chat_id=user_id, text=text)
                sent += 1
            except TelegramAPIError as exc:
                logger.warning("Broadcast to %s failed: %s", user_id, exc)
        return sent
