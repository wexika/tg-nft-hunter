from __future__ import annotations

from hunter.domain import DealCriteria, FloorInfo, Listing, Marketplace
from hunter.engine.deals import DealEngine, _norm


def _listing(**kwargs) -> Listing:
    defaults = dict(
        marketplace=Marketplace.FRAGMENT.value,
        external_id="plushpepe-1",
        collection="plushpepe",
        price_ton=80.0,
        model="Pumpkin",
        backdrop="Amber",
        symbol="Boat",
        model_rarity=3.0,
        backdrop_rarity=1.5,
        symbol_rarity=0.5,
    )
    defaults.update(kwargs)
    return Listing(**defaults)


def test_norm_matches_human_names() -> None:
    assert _norm("Plush Pepe") == _norm("plushpepe")
    assert _norm("Durov's Cap") == _norm("Durovs Cap")


def test_discount_deal() -> None:
    engine = DealEngine()
    criteria = DealCriteria(
        collections=["Plush Pepe"],
        models=["pumpkin"],
        min_discount=0.15,
    )
    floor = FloorInfo(floor_ton=100, robust_floor_ton=100, median_7d_ton=None, sample_size=10)
    deal = engine.evaluate(criteria, _listing(), floor)
    assert deal is not None
    assert round(deal.discount, 4) == 0.2


def test_rejects_small_discount() -> None:
    engine = DealEngine()
    criteria = DealCriteria(min_discount=0.15)
    floor = FloorInfo(floor_ton=90, robust_floor_ton=90, median_7d_ton=None, sample_size=10)
    assert engine.evaluate(criteria, _listing(), floor) is None


def test_rejects_wrong_trait_and_price() -> None:
    engine = DealEngine()
    floor = FloorInfo(floor_ton=100, robust_floor_ton=100, median_7d_ton=None, sample_size=10)
    assert engine.evaluate(DealCriteria(models=["Midas"]), _listing(), floor) is None
    assert engine.evaluate(DealCriteria(max_price=50), _listing(), floor) is None
    assert engine.evaluate(DealCriteria(min_rarity_score=50), _listing(), floor) is None


def test_any_marketplace_and_missing_traits() -> None:
    engine = DealEngine()
    floor = FloorInfo(floor_ton=100, robust_floor_ton=100, median_7d_ton=None, sample_size=10)
    listing = _listing(marketplace=Marketplace.MRKT.value, model=None, backdrop=None, symbol=None)
    assert engine.evaluate(DealCriteria(), listing, floor) is not None
    assert engine.evaluate(DealCriteria(models=["Pumpkin"]), listing, floor) is None


def test_rank_prefers_bigger_score() -> None:
    engine = DealEngine()
    floor = FloorInfo(floor_ton=100, robust_floor_ton=100, median_7d_ton=None, sample_size=10)
    cheap = engine.evaluate(DealCriteria(), _listing(price_ton=50), floor)
    mid = engine.evaluate(DealCriteria(), _listing(price_ton=80, external_id="plushpepe-2"), floor)
    ranked = engine.rank([mid, cheap])
    assert ranked[0].listing.price_ton == 50
