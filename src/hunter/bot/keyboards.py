from __future__ import annotations

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from hunter.domain import Marketplace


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
