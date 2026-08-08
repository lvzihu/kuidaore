from __future__ import annotations

from pydantic import BaseModel, Field

from core.models import Place, PriceMixTier


class TierAllocation(BaseModel):
    label: str
    required: int
    place_ids: list[str] = Field(default_factory=list)


class BudgetReport(BaseModel):
    passes: bool
    expected_count: int
    actual_count: int
    allocations: list[TierAllocation]
    violations: list[str] = Field(default_factory=list)


def _matches(place: Place, tier: PriceMixTier) -> bool:
    if tier.min_price_level is None and tier.max_price_level is None:
        return True
    if place.price_level is None:
        return False
    return (tier.min_price_level is None or place.price_level >= tier.min_price_level) and (
        tier.max_price_level is None or place.price_level <= tier.max_price_level
    )


def check_price_mix(places: list[Place], tiers: list[PriceMixTier]) -> BudgetReport:
    """Find a valid one-place-to-one-slot allocation across overlapping tiers."""
    slots = [i for i, tier in enumerate(tiers) for _ in range(tier.count)]
    expected = len(slots)
    violations: list[str] = []
    if len(places) != expected:
        violations.append(f"Price mix requires {expected} places; selection contains {len(places)}.")

    # Most constrained places first keeps the backtracking search small and deterministic.
    ordered = sorted(
        places,
        key=lambda p: (sum(_matches(p, tiers[i]) for i in slots), p.id),
    )
    assignment: list[int] | None = None

    def allocate(index: int, remaining: list[int], chosen: list[int]) -> bool:
        nonlocal assignment
        if index == len(ordered):
            if not remaining:
                assignment = chosen.copy()
                return True
            return False
        for slot_position, tier_index in enumerate(remaining):
            if _matches(ordered[index], tiers[tier_index]):
                if allocate(
                    index + 1,
                    remaining[:slot_position] + remaining[slot_position + 1 :],
                    chosen + [tier_index],
                ):
                    return True
        return False

    if len(places) == expected:
        allocate(0, slots, [])
    allocations = [TierAllocation(label=t.label, required=t.count) for t in tiers]
    if assignment is None:
        if len(places) == expected:
            violations.append("Selection cannot be allocated to the configured price tiers.")
    else:
        for place, tier_index in zip(ordered, assignment, strict=True):
            allocations[tier_index].place_ids.append(place.id)
    return BudgetReport(
        passes=not violations,
        expected_count=expected,
        actual_count=len(places),
        allocations=allocations,
        violations=violations,
    )
