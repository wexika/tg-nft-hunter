from aiogram.fsm.state import State, StatesGroup


class FilterFlow(StatesGroup):
    marketplace = State()
    collections = State()
    models = State()
    backdrops = State()
    symbols = State()
    max_price = State()
    min_discount = State()
    min_rarity = State()
    name = State()
    confirm = State()


class AdminFlow(StatesGroup):
    broadcast = State()
