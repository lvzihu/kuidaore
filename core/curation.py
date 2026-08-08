from __future__ import annotations

from core.budget import BudgetReport, check_price_mix
from core.models import CuratedPlan, Place, PriceMixTier


class InvalidCuratorPlan(ValueError):
    pass


_CATEGORY_FAMILIES = {
    "sushi": ("sushi",),
    "eel": ("unagi", "eel"),
    "noodles": ("ramen", "udon", "soba", "noodle"),
    "dessert": ("cake", "dessert", "sweet", "patisserie", "bakery"),
    "cafe": ("cafe", "coffee", "tea house"),
    "yakitori": ("yakitori", "chicken"),
    "yakiniku": ("yakiniku", "barbecue", "bbq"),
    "kaiseki": ("kaiseki", "kappo"),
    "seafood": ("seafood", "fugu", "crab"),
    "chinese": ("chinese", "mandarin", "cantonese", "dim sum"),
    "western": ("french", "italian", "spanish", "pizza"),
    "bar": ("bar", "izakaya"),
}


def category_family(category: str | None) -> str:
    normalized = (category or "unknown").strip().lower()
    for family, terms in _CATEGORY_FAMILIES.items():
        if any(term in normalized for term in terms):
            return family
    return normalized or "unknown"


def selection_variety(places: list[Place]) -> dict:
    families = [category_family(place.category) for place in places]
    counts = {family: families.count(family) for family in sorted(set(families))}
    return {
        "families": families,
        "distinct": len(counts),
        "duplicates": {family: count for family, count in counts.items() if count > 1},
    }


def validate_curated_plan(
    plan: CuratedPlan,
    available: list[Place],
    tiers: list[PriceMixTier],
) -> BudgetReport:
    by_id = {place.id: place for place in available}
    if len(plan.place_ids) != len(set(plan.place_ids)):
        raise InvalidCuratorPlan("Curator returned duplicate place IDs.")
    unknown = [place_id for place_id in plan.place_ids if place_id not in by_id]
    if unknown:
        raise InvalidCuratorPlan(f"Curator invented or returned unknown place IDs: {unknown}")
    pinned = {place.id for place in available if place.pinned}
    missing_pins = sorted(pinned - set(plan.place_ids))
    if missing_pins:
        raise InvalidCuratorPlan(f"Curator omitted pinned place IDs: {missing_pins}")
    report = check_price_mix([by_id[place_id] for place_id in plan.place_ids], tiers)
    if not report.passes:
        raise InvalidCuratorPlan(" ".join(report.violations))
    return report
