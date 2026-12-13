from __future__ import annotations

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from hunter.domain import Marketplace

COLLECTION_PAGE_SIZE = 10


def collection_menu(items: list[tuple[str, str]], page: int = 0) -> InlineKeyboardMarkup:
    total_pages = max(1, (len(items) + COLLECTION_PAGE_SIZE - 1) // COLLECTION_PAGE_SIZE)
    page = max(0, min(page, total_pages - 1))
    start = page * COLLECTION_PAGE_SIZE
    page_items = items[start : start + COLLECTION_PAGE_SIZE]

    rows: list[list[InlineKeyboardButton]] = []
    pair: list[InlineKeyboardButton] = []
    for slug, name in page_items:
        label = name if len(name) <= 32 else f"{name[:31]}…"
        pair.append(
            InlineKeyboardButton(text=label, callback_data=f"filter:col:{slug}")
        )
        if len(pair) == 2:
            rows.append(pair)
            pair = []
    if pair:
        rows.append(pair)

    if total_pages > 1:
        navigation: list[InlineKeyboardButton] = []
        if page > 0:
            navigation.append(
                InlineKeyboardButton(text="Назад", callback_data=f"filter:colpage:{page - 1}")
            )
        navigation.append(
            InlineKeyboardButton(
                text=f"{page + 1}/{total_pages}",
                callback_data=f"filter:colpage:{page}",
            )
        )
        if page < total_pages - 1:
            navigation.append(
                InlineKeyboardButton(text="Далее", callback_data=f"filter:colpage:{page + 1}")
            )
        rows.append(navigation)

    rows.append(
        [
            InlineKeyboardButton(text="Все коллекции", callback_data="filter:colall"),
            InlineKeyboardButton(text="Ввести вручную", callback_data="filter:colmanual"),
        ]
    )
    rows.append([InlineKeyboardButton(text="Отмена", callback_data="filter:cancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def main_menu(is_admin: bool = False) -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton(text="Фильтр"), KeyboardButton(text="Мои фильтры")],
        [KeyboardButton(text="Находки"), KeyboardButton(text="Подписка")],
        [KeyboardButton(text="Помощь")],
    ]
    if is_admin:
        rows.append([KeyboardButton(text="Админ-панель")])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def marketplace_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Обе площадки", callback_data=f"filter:mp:{Marketplace.ANY.value}"
                )
            ],
            [
                InlineKeyboardButton(
                    text="Fragment", callback_data=f"filter:mp:{Marketplace.FRAGMENT.value}"
                ),
                InlineKeyboardButton(
                    text="MRKT", callback_data=f"filter:mp:{Marketplace.MRKT.value}"
                ),
            ],
            [InlineKeyboardButton(text="Отмена", callback_data="filter:cancel")],
        ]
    )


def skip_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Пропустить", callback_data="filter:skip")],
            [InlineKeyboardButton(text="Отмена", callback_data="filter:cancel")],
        ]
    )


def confirm_filter_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Сохранить фильтр", callback_data="filter:save")],
            [InlineKeyboardButton(text="Отмена", callback_data="filter:cancel")],
        ]
    )


def rule_actions(rule_id: int, active: bool) -> list[InlineKeyboardButton]:
    toggle_text = "Выключить" if active else "Включить"
    toggle_action = "off" if active else "on"
    return [
        InlineKeyboardButton(text=toggle_text, callback_data=f"rule:{toggle_action}:{rule_id}"),
        InlineKeyboardButton(text="Удалить", callback_data=f"rule:del:{rule_id}"),
    ]


def back_menu(callback: str = "menu:main") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="Назад", callback_data=callback)]]
    )


def admin_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Ключи", callback_data="admin:keys"),
                InlineKeyboardButton(text="Пользователи", callback_data="admin:users"),
            ],
            [
                InlineKeyboardButton(text="Статистика", callback_data="admin:stats"),
                InlineKeyboardButton(text="Рассылка", callback_data="admin:broadcast"),
            ],
        ]
    )


def admin_keys_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Ключ на 7 дней", callback_data="admin:key:gen:7"),
                InlineKeyboardButton(text="Ключ на 30 дней", callback_data="admin:key:gen:30"),
            ],
            [
                InlineKeyboardButton(text="Ключ на 90 дней", callback_data="admin:key:gen:90"),
                InlineKeyboardButton(text="Ключ на 365 дней", callback_data="admin:key:gen:365"),
            ],
            [InlineKeyboardButton(text="Назад", callback_data="admin:back")],
        ]
    )
