from __future__ import annotations

import html
import re
from typing import Any, cast

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State
from aiogram.types import CallbackQuery, Message

from hunter.bot.catalog import FALLBACK_COLLECTIONS, collection_label
from hunter.bot.keyboards import (
    collection_menu,
    confirm_filter_menu,
    main_menu,
    marketplace_menu,
    skip_menu,
)
from hunter.bot.states import FilterFlow
from hunter.db.engine import Database
from hunter.db.repo import create_rule, rules_for_user

router = Router(name="filters")

_STEP_ORDER = [
    FilterFlow.marketplace,
    FilterFlow.collections,
    FilterFlow.models,
    FilterFlow.backdrops,
    FilterFlow.symbols,
    FilterFlow.max_price,
    FilterFlow.min_discount,
    FilterFlow.min_rarity,
    FilterFlow.name,
]

_PROMPTS: dict[State, tuple[str, Any]] = {
    FilterFlow.collections: (
        "Коллекции через запятую.\n"
        "Например: <code>Plush Pepe, Durov's Cap</code>\n"
        "Или напишите <code>все</code>, чтобы искать по всем коллекциям.",
        skip_menu(),
    ),
    FilterFlow.models: (
        "Модели через запятую. Например: <code>Pumpkin, Spectrum</code>\nМожно пропустить.",
        skip_menu(),
    ),
    FilterFlow.backdrops: (
        "Фоны через запятую. Например: <code>Black, Amber</code>\nМожно пропустить.",
        skip_menu(),
    ),
    FilterFlow.symbols: (
        "Символы через запятую. Например: <code>Boat, Diamond</code>\nМожно пропустить.",
        skip_menu(),
    ),
    FilterFlow.max_price: (
        "Максимальная цена в TON. Например: <code>50</code>\nМожно пропустить.",
        skip_menu(),
    ),
    FilterFlow.min_discount: (
        "Минимальная скидка от флора в процентах. Например: <code>15</code>\nПо умолчанию 15%.",
        skip_menu(),
    ),
    FilterFlow.min_rarity: (
        "Минимальный рейтинг редкости (число, например <code>3</code>).\nМожно пропустить.",
        skip_menu(),
    ),
    FilterFlow.name: (
        "Название фильтра. Например: <code>Дешёвые Plush Pepe</code>\nМожно пропустить.",
        skip_menu(),
    ),
}


def _collection_items(raw: list[dict[str, str]]) -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    seen: set[str] = set()
    for item in raw:
        slug = str(item.get("slug") or "").strip()
        name = str(item.get("name") or slug).strip()
        if not slug or not name or slug in seen:
            continue
        seen.add(slug)
        items.append((slug, name))
    return items or list(FALLBACK_COLLECTIONS)


async def _load_collections(fragment: Any) -> list[tuple[str, str]]:
    if fragment is None:
        return list(FALLBACK_COLLECTIONS)
    try:
        raw = await fragment.collections()
    except Exception:
        raw = []
    return _collection_items(raw)


def _collection_prompt() -> str:
    return (
        "<b>Выберите NFT</b>\n"
        "Нажмите на коллекцию — она сразу попадёт в фильтр.\n"
        "Или выберите «Все коллекции» / «Ввести вручную»."
    )


async def _show_collections(
    message: Message,
    state: FSMContext,
    fragment: Any,
    page: int = 0,
) -> None:
    items = await _load_collections(fragment)
    await state.set_state(FilterFlow.collections)
    await message.answer(_collection_prompt(), reply_markup=collection_menu(items, page))


async def _begin(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.update_data(_chat_id=message.chat.id)
    await state.set_state(FilterFlow.marketplace)
    await message.answer(
        "<b>Новый фильтр</b>\nВыберите маркетплейс:",
        reply_markup=marketplace_menu(),
    )


@router.message(Command("filters"))
@router.message(F.text == "Фильтр")
async def start_filter(message: Message, state: FSMContext) -> None:
    await _begin(message, state)


@router.callback_query(F.data == "menu:filters")
async def callback_start_filter(callback: CallbackQuery, state: FSMContext) -> None:
    await _begin(cast(Message, callback.message), state)
    await callback.answer()


@router.callback_query(FilterFlow.marketplace, F.data.startswith("filter:mp:"))
async def choose_marketplace(
    callback: CallbackQuery,
    state: FSMContext,
    fragment: Any,
) -> None:
    value = (callback.data or "").split(":")[-1]
    if value not in {"any", "fragment", "mrkt"}:
        await callback.answer("Неизвестная площадка", show_alert=True)
        return
    await state.update_data(marketplace=value)
    await callback.answer()
    await _show_collections(cast(Message, callback.message), state, fragment)


@router.callback_query(FilterFlow.collections, F.data.startswith("filter:colpage:"))
async def paginate_collections(
    callback: CallbackQuery,
    state: FSMContext,
    fragment: Any,
) -> None:
    raw_page = (callback.data or "").rsplit(":", 1)[-1]
    try:
        page = max(0, int(raw_page))
    except ValueError:
        page = 0
    await callback.answer()
    items = await _load_collections(fragment)
    message = cast(Message, callback.message)
    try:
        await message.edit_text(
            _collection_prompt(),
            reply_markup=collection_menu(items, page),
        )
    except TelegramAPIError:
        await message.answer(
            _collection_prompt(),
            reply_markup=collection_menu(items, page),
        )


@router.callback_query(FilterFlow.collections, F.data.startswith("filter:col:"))
async def choose_collection(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    slug = (callback.data or "").removeprefix("filter:col:").strip()
    if not re.fullmatch(r"[a-z0-9-]+", slug):
        await callback.answer("Некорректная коллекция", show_alert=True)
        return
    await state.update_data(collections=[slug])
    await _advance(cast(Message, callback.message), state, FilterFlow.collections)
    await callback.answer("Коллекция выбрана")


@router.callback_query(FilterFlow.collections, F.data == "filter:colall")
async def choose_all_collections(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    await state.update_data(collections=[])
    await _advance(cast(Message, callback.message), state, FilterFlow.collections)
    await callback.answer("Выбраны все коллекции")


@router.callback_query(FilterFlow.collections, F.data == "filter:colmanual")
async def manual_collections(callback: CallbackQuery, state: FSMContext) -> None:
    prompt, keyboard = _PROMPTS[FilterFlow.collections]
    await cast(Message, callback.message).answer(prompt, reply_markup=keyboard)
    await callback.answer()


def _parse_list(text: str) -> list[str]:
    value = text.strip()
    if not value or value in {"-", "0", "нет", "skip", "пропустить"}:
        return []
    if value.casefold() in {"все", "all", "*"}:
        return []
    return [part.strip() for part in re.split(r"[,;\n]+", value) if part.strip()]


async def _advance(message: Message, state: FSMContext, current: State) -> None:
    index = _STEP_ORDER.index(current)
    if index + 1 >= len(_STEP_ORDER):
        await _show_summary(message, state)
        return
    next_step = _STEP_ORDER[index + 1]
    prompt, keyboard = _PROMPTS[next_step]
    await state.set_state(next_step)
    await message.answer(prompt, reply_markup=keyboard)


@router.message(Command("cancel"))
async def cancel_command(message: Message, state: FSMContext, is_admin: bool) -> None:
    await state.clear()
    await message.answer("Действие отменено.", reply_markup=main_menu(is_admin))


@router.message(FilterFlow.collections)
async def set_collections(message: Message, state: FSMContext) -> None:
    await state.update_data(collections=_parse_list(message.text or ""))
    await _advance(message, state, FilterFlow.collections)


@router.message(FilterFlow.models)
async def set_models(message: Message, state: FSMContext) -> None:
    await state.update_data(models=_parse_list(message.text or ""))
    await _advance(message, state, FilterFlow.models)


@router.message(FilterFlow.backdrops)
async def set_backdrops(message: Message, state: FSMContext) -> None:
    await state.update_data(backdrops=_parse_list(message.text or ""))
    await _advance(message, state, FilterFlow.backdrops)


@router.message(FilterFlow.symbols)
async def set_symbols(message: Message, state: FSMContext) -> None:
    await state.update_data(symbols=_parse_list(message.text or ""))
    await _advance(message, state, FilterFlow.symbols)


@router.message(FilterFlow.max_price)
async def set_max_price(message: Message, state: FSMContext) -> None:
    text = (message.text or "").lower().replace("ton", "").strip().replace(",", ".")
    value: float | None
    if text in {"-", "0", "", "нет", "skip", "пропустить"}:
        value = None
    else:
        try:
            value = float(text)
        except ValueError:
            await message.answer("Введите число или нажмите «Пропустить».")
            return
        if value <= 0:
            value = None
    await state.update_data(max_price=value)
    await _advance(message, state, FilterFlow.max_price)


def _parse_discount(text: str, default: float) -> float:
    text = re.sub(r"(?i)процент(ов|а)?", "", text).replace("%", "").strip().replace(",", ".")
    if text in {"-", "", "нет", "skip", "пропустить"}:
        return default
    value = float(text)
    if value > 1:
        value /= 100
    return max(0.01, min(0.95, value))


@router.message(FilterFlow.min_discount)
async def set_min_discount(message: Message, state: FSMContext, settings) -> None:
    try:
        value = _parse_discount(message.text or "", settings.default_min_discount)
    except ValueError:
        await message.answer("Введите процент, например 15, или нажмите «Пропустить».")
        return
    await state.update_data(min_discount=value)
    await _advance(message, state, FilterFlow.min_discount)


@router.message(FilterFlow.min_rarity)
async def set_min_rarity(message: Message, state: FSMContext) -> None:
    text = (message.text or "").lower().replace("ton", "").strip().replace(",", ".")
    value = 0.0
    if text not in {"-", "", "0", "нет", "skip", "пропустить"}:
        try:
            value = max(0.0, float(text))
        except ValueError:
            await message.answer("Введите число или нажмите «Пропустить».")
            return
    await state.update_data(min_rarity=value)
    await _advance(message, state, FilterFlow.min_rarity)


@router.message(FilterFlow.name)
async def set_name(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    if text in {"-", "", "skip", "пропустить"}:
        text = "Мой фильтр"
    await state.update_data(name=text[:128])
    await _show_summary(message, state)


def _summary(data: dict[str, Any]) -> str:
    marketplace = {
        "any": "Обе площадки",
        "fragment": "Fragment",
        "mrkt": "MRKT",
    }.get(str(data.get("marketplace")), "—")
    collections = (
        ", ".join(collection_label(str(item)) for item in (data.get("collections") or []))
        or "все"
    )
    models = ", ".join(data.get("models") or []) or "любые"
    backdrops = ", ".join(data.get("backdrops") or []) or "любые"
    symbols = ", ".join(data.get("symbols") or []) or "любые"
    max_price = data.get("max_price")
    max_price_text = f"{max_price:g} TON" if max_price else "без ограничения"
    discount = float(data.get("min_discount") or 0.15) * 100
    rarity = float(data.get("min_rarity") or 0)
    return (
        "<b>Проверьте фильтр</b>\n\n"
        f"Площадка: {html.escape(marketplace)}\n"
        f"Коллекции: {html.escape(collections)}\n"
        f"Модели: {html.escape(models)}\n"
        f"Фоны: {html.escape(backdrops)}\n"
        f"Символы: {html.escape(symbols)}\n"
        f"Макс. цена: {html.escape(max_price_text)}\n"
        f"Скидка от флора: <b>{discount:.0f}%</b>\n"
        f"Мин. редкость: {rarity:g}\n"
        f"Название: {html.escape(str(data.get('name') or 'Мой фильтр'))}"
    )


async def _show_summary(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    await state.set_state(FilterFlow.confirm)
    await message.answer(_summary(data), reply_markup=confirm_filter_menu())


@router.callback_query(FilterFlow.confirm, F.data == "filter:save")
async def save_filter(
    callback: CallbackQuery,
    state: FSMContext,
    db: Database,
    user,
    is_admin: bool,
) -> None:
    data = await state.get_data()
    async with db.session() as session:
        await create_rule(
            session,
            user_id=user.id,
            name=str(data.get("name") or "Мой фильтр"),
            marketplace=str(data.get("marketplace") or "any"),
            collections=list(data.get("collections") or []),
            models=list(data.get("models") or []),
            backdrops=list(data.get("backdrops") or []),
            symbols=list(data.get("symbols") or []),
            max_price=data.get("max_price"),
            min_discount=float(data.get("min_discount") or 0.15),
            min_rarity_score=float(data.get("min_rarity") or 0),
        )
        rules = await rules_for_user(session, user.id)
    await state.clear()
    await cast(Message, callback.message).answer(
        f"Фильтр сохранён. Всего фильтров: <b>{len(rules)}</b>.\n"
        "Бот начнёт присылать подходящие лоты после следующего опроса.",
        reply_markup=main_menu(is_admin),
    )
    await callback.answer("Сохранено")


@router.callback_query(F.data == "filter:cancel")
async def cancel_filter(callback: CallbackQuery, state: FSMContext, is_admin: bool) -> None:
    await state.clear()
    await cast(Message, callback.message).answer(
        "Создание фильтра отменено.", reply_markup=main_menu(is_admin)
    )
    await callback.answer()


@router.callback_query(F.data == "filter:skip")
async def skip_step(callback: CallbackQuery, state: FSMContext, settings) -> None:
    current = await state.get_state()
    if current is None:
        await callback.answer("Нет активного шага", show_alert=True)
        return
    step = current.split(":")[-1]
    data = await state.get_data()
    if step == "collections":
        data["collections"] = []
    elif step == "models":
        data["models"] = []
    elif step == "backdrops":
        data["backdrops"] = []
    elif step == "symbols":
        data["symbols"] = []
    elif step == "max_price":
        data["max_price"] = None
    elif step == "min_discount":
        data["min_discount"] = settings.default_min_discount
    elif step == "min_rarity":
        data["min_rarity"] = 0.0
    elif step == "name":
        data["name"] = "Мой фильтр"
    await state.update_data(**data)
    if step == "name":
        await _show_summary(cast(Message, callback.message), state)
    else:
        current_state = next(
            (item for item in _STEP_ORDER if item.state and item.state.split(":")[-1] == step),
            None,
        )
        if current_state is None:
            await callback.answer("Шаг не найден", show_alert=True)
            return
        await _advance(cast(Message, callback.message), state, current_state)
    await callback.answer()
