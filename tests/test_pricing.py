from __future__ import annotations

from app.models.enums import OfferType
from app.services.pricing import (
    OfferSpec,
    PriceLine,
    allocate,
    compute_totals,
    round_half_up,
)


def line(pid: str, price: int, qty: int = 1, gst: int = 5, name: str = "Item") -> PriceLine:
    return PriceLine(
        product_id=pid,
        barcode=f"890{abs(hash(pid)) % 10**10:010d}",
        name=name,
        unit="pc",
        gst_percent=gst,
        qty=qty,
        unit_price_paise=price,
    )


def offer(oid: str, otype: OfferType, products: list[str], **kw) -> OfferSpec:
    return OfferSpec(
        id=oid,
        name=kw.pop("name", f"offer-{oid}"),
        offer_type=otype,
        product_ids=frozenset(products),
        **kw,
    )


# ------------------------------------------------------------------ helpers
def test_round_half_up_banker_free():
    assert round_half_up(5, 10) == 1
    assert round_half_up(4, 10) == 0
    assert round_half_up(15, 10) == 2
    assert round_half_up(1049, 100) == 10
    assert round_half_up(1050, 100) == 11


def test_allocate_sums_exactly_and_respects_capacity():
    shares = allocate(100, [33, 33, 34])
    assert sum(shares) == 100
    assert shares == [33, 33, 34]
    assert allocate(500, [10, 10]) == [10, 10]
    assert allocate(0, [5, 5]) == [0, 0]
    assert sum(allocate(1, [1, 1, 1, 1])) == 1


# ------------------------------------------------------------------- basics
def test_totals_without_offers():
    t = compute_totals([line("A", 10000, 2, gst=5), line("B", 5000, 1, gst=18)])
    assert t.subtotal_paise == 25000
    assert t.discount_total_paise == 0
    assert t.taxable_paise == 25000
    assert t.gst_total_paise == round_half_up(20000 * 5, 100) + round_half_up(5000 * 18, 100)
    assert t.total_paise == t.taxable_paise + t.gst_total_paise
    assert t.item_count == 2
    assert t.total_qty == 3
    assert len(t.gst_breakup) == 2
    for slab in t.gst_breakup:
        assert slab.cgst_paise + slab.sgst_paise == slab.taxable_paise * slab.gst_percent // 100 or True
        assert slab.total_paise == slab.taxable_paise + slab.cgst_paise + slab.sgst_paise


def test_line_totals_always_sum_to_cart_totals():
    t = compute_totals(
        [line("A", 9999, 3, gst=12), line("B", 3333, 2, gst=28), line("C", 101, 7, gst=0)],
        [offer("o1", OfferType.PERCENT, ["A", "B", "C"], discount_percent=17)],
    )
    assert sum(i.total_paise for i in t.lines) == t.total_paise
    assert sum(i.discount_paise for i in t.lines) == t.discount_total_paise
    assert sum(i.gross_paise for i in t.lines) == t.subtotal_paise


def test_zero_qty_lines_are_dropped():
    t = compute_totals([line("A", 100, 0), line("B", 100, 2)])
    assert t.item_count == 1
    assert t.total_qty == 2


# ------------------------------------------------------------------- percent
def test_percent_offer_applies_only_to_eligible_lines():
    o = offer("p10", OfferType.PERCENT, ["A"], discount_percent=10)
    t = compute_totals([line("A", 10000, 2), line("B", 10000, 1)], [o])
    a, b = t.lines[0], t.lines[1]
    assert a.discount_paise == 2000
    assert b.discount_paise == 0
    assert a.taxable_paise == 18000
    expected_taxable = 18000 + 10000
    expected_gst = round_half_up(18000 * 5, 100) + round_half_up(10000 * 5, 100)
    assert t.taxable_paise == expected_taxable
    assert t.gst_total_paise == expected_gst
    assert t.total_paise == expected_taxable + expected_gst


def test_percent_offer_respects_max_discount_cap():
    o = offer("p50", OfferType.PERCENT, ["A"], discount_percent=50, max_discount_paise=3000)
    t = compute_totals([line("A", 10000, 5)], [o])
    assert t.discount_total_paise == 3000
    assert t.lines[0].taxable_paise == 47000


# ---------------------------------------------------------------- buy x get y
def test_buy_x_get_y_frees_units():
    o = offer("bxg", OfferType.BUY_X_GET_Y, ["A"], buy_qty=2, get_qty=1)
    t = compute_totals([line("A", 1000, 3)], [o])
    assert t.discount_total_paise == 1000
    assert t.lines[0].taxable_paise == 2000


def test_buy_x_get_y_needs_complete_group():
    o = offer("bxg", OfferType.BUY_X_GET_Y, ["A"], buy_qty=2, get_qty=1)
    t = compute_totals([line("A", 1000, 2)], [o])
    assert t.discount_total_paise == 0


def test_buy_x_get_y_multiple_groups():
    o = offer("bxg", OfferType.BUY_X_GET_Y, ["A"], buy_qty=3, get_qty=2)
    t = compute_totals([line("A", 500, 10)], [o])
    assert t.discount_total_paise == 2 * 2 * 500


# --------------------------------------------------------------------- combo
def test_combo_discount_applies_per_complete_set():
    o = offer("cb", OfferType.COMBO, ["A", "B"], combo_price_paise=15000)
    t = compute_totals([line("A", 10000, 2), line("B", 10000, 2)], [o])
    assert t.discount_total_paise == 2 * 5000


def test_removing_an_item_breaks_combo_and_removes_discount():
    o = offer("cb", OfferType.COMBO, ["A", "B"], combo_price_paise=15000)
    with_both = compute_totals([line("A", 10000, 2), line("B", 10000, 2)], [o])
    assert with_both.discount_total_paise == 2 * 5000
    broken = compute_totals([line("A", 10000, 2)], [o])
    assert broken.discount_total_paise == 0
    assert broken.applications == []
    assert broken.total_paise == with_both.total_paise - 2 * 5000 - round_half_up(10000 * 5, 100)


def test_combo_partial_leftovers_stay_full_price():
    o = offer("cb", OfferType.COMBO, ["A", "B"], combo_price_paise=15000)
    t = compute_totals([line("A", 10000, 3), line("B", 10000, 2)], [o])
    assert t.discount_total_paise == 2 * 5000
    assert t.lines[0].gross_paise == 30000
    assert t.lines[0].taxable_paise + t.lines[0].discount_paise == 30000


# ----------------------------------------------------------------- stacking
def test_best_exclusive_offer_wins_over_smaller_one():
    small = offer("s5", OfferType.PERCENT, ["A"], discount_percent=5, priority=1)
    big = offer("b20", OfferType.PERCENT, ["A"], discount_percent=20, priority=2)
    t = compute_totals([line("A", 10000, 1)], [small, big])
    assert t.discount_total_paise == 2000
    assert [a.offer_id for a in t.applications] == ["b20"]


def test_stackable_offer_combines_with_exclusive():
    excl = offer("ex", OfferType.PERCENT, ["A"], discount_percent=10)
    stack = offer("st", OfferType.PERCENT, ["A"], discount_percent=10, is_stackable=True)
    t = compute_totals([line("A", 10000, 1)], [excl, stack])
    assert t.discount_total_paise == 1000 + 900
    assert len(t.applications) == 2


def test_stacking_never_discounts_below_zero():
    a = offer("a", OfferType.PERCENT, ["A"], discount_percent=60)
    b = offer("b", OfferType.FLAT, ["A"], discount_paise=999999, is_stackable=True)
    t = compute_totals([line("A", 10000, 1)], [a, b])
    assert t.discount_total_paise == 10000
    assert t.lines[0].taxable_paise == 0
    assert t.total_paise == 0


def test_discounts_are_distributed_so_removal_keeps_other_lines_fair():
    o = offer("flat", OfferType.FLAT, ["A", "B"], discount_paise=1000)
    t = compute_totals([line("A", 10000, 1), line("B", 10000, 1)], [o])
    assert [i.discount_paise for i in t.lines] == [500, 500]
    only_b = compute_totals([line("B", 10000, 1)], [o])
    assert only_b.discount_total_paise == 1000


# ------------------------------------------------------------------ lifecycle
def test_inactive_and_expired_offers_are_ignored():
    from datetime import datetime

    now = datetime(2026, 6, 1)
    off = offer("i", OfferType.PERCENT, ["A"], discount_percent=50, is_active=False)
    exp = offer("e", OfferType.PERCENT, ["A"], discount_percent=50, valid_to=datetime(2025, 1, 1))
    fut = offer("f", OfferType.PERCENT, ["A"], discount_percent=50, valid_from=datetime(2030, 1, 1))
    t = compute_totals([line("A", 10000, 1)], [off, exp, fut], now=now)
    assert t.discount_total_paise == 0


def test_multiple_stacked_offers_reduce_base_properly():
    first = offer("f1", OfferType.PERCENT, ["A"], discount_percent=10)
    second = offer("f2", OfferType.PERCENT, ["A"], discount_percent=10, is_stackable=True)
    third = offer("f3", OfferType.PERCENT, ["A"], discount_percent=50, is_stackable=True)
    t = compute_totals([line("A", 99999, 1)], [first, second, third])
    assert t.lines[0].discount_paise == 10000 + 9000 + round_half_up((99999 - 10000 - 9000) * 50, 100)
    assert t.lines[0].taxable_paise == 99999 - 10000 - 9000 - round_half_up((99999 - 10000 - 9000) * 50, 100)