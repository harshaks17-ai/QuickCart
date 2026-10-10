from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable, Sequence

from app.models.enums import OfferType


# ----------------------------------------------------------------- helpers
def round_half_up(num: int, den: int) -> int:
    """Integer round-half-up. den must be > 0."""
    if den <= 0:
        return 0
    if num < 0:
        return -round_half_up(-num, den)
    return (2 * num + den) // (2 * den)


def allocate(total: int, weights: Sequence[int]) -> list[int]:
    """Split `total` across `weights` (largest-remainder). Never exceeds a weight."""
    if total <= 0 or not weights:
        return [0] * len(weights)
    capacity = sum(weights)
    if total >= capacity:
        return list(weights)
    denominator = capacity
    shares: list[int] = []
    remainders: list[tuple[int, int]] = []
    for idx, w in enumerate(weights):
        if w <= 0:
            shares.append(0)
            remainders.append((0, idx))
            continue
        num = total * w
        shares.append(num // denominator)
        remainders.append((num % denominator, idx))
    assigned = sum(shares)
    leftover = total - assigned
    remainders.sort(key=lambda t: (-t[0], t[1]))
    for _, idx in remainders[:leftover]:
        if shares[idx] < weights[idx]:
            shares[idx] += 1
            assigned += 1
    cursor = 0
    while assigned < total and cursor < len(shares):
        for idx in range(len(shares)):
            if shares[idx] < weights[idx]:
                shares[idx] += 1
                assigned += 1
                break
        cursor += 1
    return shares


# ----------------------------------------------------------------- models
@dataclass(frozen=True)
class PriceLine:
    product_id: str
    barcode: str
    name: str
    unit: str
    gst_percent: int
    qty: int
    unit_price_paise: int


@dataclass(frozen=True)
class OfferSpec:
    id: str
    name: str
    offer_type: OfferType
    product_ids: frozenset[str]
    discount_percent: int = 0
    discount_paise: int = 0
    buy_qty: int = 0
    get_qty: int = 0
    combo_price_paise: int = 0
    priority: int = 100
    is_stackable: bool = False
    max_discount_paise: int | None = None
    is_active: bool = True
    valid_from: datetime | None = None
    valid_to: datetime | None = None

    def is_live(self, now: datetime) -> bool:
        if not self.is_active:
            return False
        if self.valid_from and now < self.valid_from:
            return False
        if self.valid_to and now > self.valid_to:
            return False
        return True


@dataclass
class PricedLine:
    line: PriceLine
    gross_paise: int = 0
    discount_paise: int = 0
    taxable_paise: int = 0
    gst_paise: int = 0
    total_paise: int = 0
    offer_tags: list[str] = field(default_factory=list)


@dataclass
class OfferApplication:
    offer_id: str
    name: str
    offer_type: str
    discount_paise: int


@dataclass
class GstSlab:
    gst_percent: int
    taxable_paise: int
    cgst_paise: int
    sgst_paise: int
    total_paise: int


@dataclass
class CartTotals:
    lines: list[PricedLine]
    applications: list[OfferApplication]
    item_count: int
    total_qty: int
    subtotal_paise: int
    discount_total_paise: int
    taxable_paise: int
    gst_total_paise: int
    total_paise: int
    saved_paise: int
    gst_breakup: list[GstSlab]

    @property
    def applied_offer_ids(self) -> list[str]:
        return [a.offer_id for a in self.applications]


# ----------------------------------------------------------------- engine
def _eligible_indexes(lines: Sequence[PriceLine], offer: OfferSpec) -> list[int]:
    return [i for i, ln in enumerate(lines) if ln.product_id in offer.product_ids and ln.qty > 0]


def _percent_charges(lines, offer, remaining) -> dict[int, int]:
    pct = max(0, min(100, offer.discount_percent))
    if pct == 0:
        return {}
    charges: dict[int, int] = {}
    for i in _eligible_indexes(lines, offer):
        charges[i] = min(remaining[i], round_half_up(remaining[i] * pct, 100))
    return charges


def _flat_charges(lines, offer, remaining) -> dict[int, int]:
    amount = max(0, offer.discount_paise)
    if amount == 0:
        return {}
    idxs = _eligible_indexes(lines, offer)
    shares = allocate(amount, [remaining[i] for i in idxs])
    return {i: s for i, s in zip(idxs, shares) if s > 0}


def _buy_x_get_y_charges(lines, offer, remaining) -> dict[int, int]:
    buy, get = max(1, offer.buy_qty), max(0, offer.get_qty)
    if get == 0:
        return {}
    charges: dict[int, int] = {}
    for i in _eligible_indexes(lines, offer):
        line = lines[i]
        free_units = (line.qty // (buy + get)) * get
        if free_units <= 0:
            continue
        raw = free_units * line.unit_price_paise
        charges[i] = min(remaining[i], raw)
    return charges


def _combo_charges(lines, offer, remaining) -> dict[int, int]:
    idxs = _eligible_indexes(lines, offer)
    if not idxs or len(idxs) < len(offer.product_ids):
        return {}
    sets = min(lines[i].qty for i in idxs)
    if sets <= 0:
        return {}
    full_value = sum(lines[i].unit_price_paise for i in idxs)
    per_set_discount = full_value - offer.combo_price_paise
    if per_set_discount <= 0:
        return {}
    total = per_set_discount * sets
    if offer.max_discount_paise:
        total = min(total, offer.max_discount_paise)
    shares = allocate(total, [remaining[i] for i in idxs])
    return {i: s for i, s in zip(idxs, shares) if s > 0}


_DISPATCH = {
    OfferType.PERCENT: _percent_charges,
    OfferType.FLAT: _flat_charges,
    OfferType.BUY_X_GET_Y: _buy_x_get_y_charges,
    OfferType.COMBO: _combo_charges,
}


def _evaluate(offer: OfferSpec, lines: Sequence[PriceLine], remaining: Sequence[int]) -> dict[int, int]:
    handler = _DISPATCH.get(offer.offer_type)
    if handler is None:
        return {}
    charges = handler(lines, offer, remaining)
    if offer.offer_type is OfferType.PERCENT and offer.max_discount_paise:
        total = sum(charges.values())
        if total > offer.max_discount_paise:
            charges = {
                i: min(remaining[i], round_half_up(v * offer.max_discount_paise, total))
                for i, v in charges.items()
            }
    return {i: v for i, v in charges.items() if v > 0}


def compute_totals(
    lines: Iterable[PriceLine],
    offers: Iterable[OfferSpec] = (),
    now: datetime | None = None,
) -> CartTotals:
    src = [ln for ln in lines if ln.qty > 0]
    now = now or datetime(2099, 1, 1)

    priced = [
        PricedLine(line=ln, gross_paise=ln.unit_price_paise * ln.qty)
        for ln in src
    ]
    remaining = [p.gross_paise for p in priced]
    tags: list[list[str]] = [[] for _ in priced]

    live = [o for o in offers if o.is_live(now)]
    exclusive = sorted(
        (o for o in live if not o.is_stackable),
        key=lambda o: (o.priority, o.name),
    )
    stackable = sorted((o for o in live if o.is_stackable), key=lambda o: (o.priority, o.name))

    best_exclusive: tuple[OfferSpec, dict[int, int]] | None = None
    for offer in exclusive:
        charges = _evaluate(offer, src, remaining)
        value = sum(charges.values())
        if value > 0 and (best_exclusive is None or value > sum(best_exclusive[1].values())):
            best_exclusive = (offer, charges)

    applications: list[OfferApplication] = []

    def _apply(offer: OfferSpec, charges: dict[int, int]) -> None:
        total = sum(charges.values())
        if total <= 0:
            return
        for i, amount in charges.items():
            remaining[i] -= amount
            priced[i].discount_paise += amount
            if offer.name not in tags[i]:
                tags[i].append(offer.name)
        applications.append(
            OfferApplication(
                offer_id=offer.id,
                name=offer.name,
                offer_type=offer.offer_type.value,
                discount_paise=total,
            )
        )

    if best_exclusive is not None:
        _apply(best_exclusive[0], best_exclusive[1])

    for offer in stackable:
        _apply(offer, _evaluate(offer, src, remaining))

    for idx, item in enumerate(priced):
        item.offer_tags = tags[idx]
        item.taxable_paise = max(0, remaining[idx])
        item.gst_paise = round_half_up(item.taxable_paise * item.line.gst_percent, 100)
        item.total_paise = item.taxable_paise + item.gst_paise

    slabs: dict[int, GstSlab] = {}
    for item in priced:
        slab = slabs.setdefault(item.line.gst_percent, GstSlab(item.line.gst_percent, 0, 0, 0, 0))
        slab.taxable_paise += item.taxable_paise
    for slab in slabs.values():
        slab.cgst_paise = round_half_up(slab.taxable_paise * slab.gst_percent, 200)
        slab.sgst_paise = slab.taxable_paise - slab.cgst_paise
        slab.total_paise = slab.taxable_paise + slab.cgst_paise + slab.sgst_paise

    subtotal = sum(i.gross_paise for i in priced)
    discount_total = sum(i.discount_paise for i in priced)
    gst_total = sum(i.gst_paise for i in priced)
    taxable = sum(i.taxable_paise for i in priced)

    return CartTotals(
        lines=priced,
        applications=applications,
        item_count=len(priced),
        total_qty=sum(i.line.qty for i in priced),
        subtotal_paise=subtotal,
        discount_total_paise=discount_total,
        taxable_paise=taxable,
        gst_total_paise=gst_total,
        total_paise=taxable + gst_total,
        saved_paise=discount_total,
        gst_breakup=sorted(slabs.values(), key=lambda s: s.gst_percent),
    )