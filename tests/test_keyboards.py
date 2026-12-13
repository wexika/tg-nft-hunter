from __future__ import annotations

from hunter.bot.catalog import collection_label
from hunter.bot.keyboards import collection_menu


def _callbacks(markup) -> list[str]:
    return [
        str(button.callback_data)
        for row in markup.inline_keyboard
        for button in row
        if button.callback_data
    ]


def test_collection_menu_paginates_and_selects_nft() -> None:
    items = [(f"nft{i}", f"NFT {i}") for i in range(23)]
    first = collection_menu(items)
    callbacks = _callbacks(first)

    assert "filter:col:nft0" in callbacks
    assert "filter:col:nft9" in callbacks
    assert "filter:col:nft10" not in callbacks
    assert "filter:colpage:1" in callbacks
    assert "filter:colall" in callbacks
    assert "filter:colmanual" in callbacks

    last = collection_menu(items, 99)
    last_callbacks = _callbacks(last)
    assert "filter:col:nft22" in last_callbacks
    assert "filter:colpage:1" in last_callbacks


def test_collection_menu_handles_empty_catalog() -> None:
    callbacks = _callbacks(collection_menu([]))
    assert callbacks == ["filter:colall", "filter:colmanual", "filter:cancel"]


def test_collection_label_uses_human_name() -> None:
    assert collection_label("plushpepe") == "Plush Pepes"
    assert collection_label("unknown") == "unknown"
