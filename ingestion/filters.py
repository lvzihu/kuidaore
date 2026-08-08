# Deterministic post-extraction filtering — not an LLM judgment pass. The
# ingestion agent mechanically scrapes raw entries (name + whatever detail
# text/aria-label is near each row); this module decides which of those
# raw entries plausibly represent food places. Kept as plain
# keyword matching (arithmetic/lookups are tools, not agent judgment — see
# PRP §6) so it's fast, free, and auditable/tunable without touching the
# agent prompt.
#
# This exists because "Starred places" (Google's built-in system list) is a
# global everything-list — restaurants alongside grocery stores, trailheads,
# post offices, consulates, places on other continents — confirmed on a
# live run against a real 200+ entry list.

FOOD_KEYWORDS = [
    "restaurant", "cafe", "café", "coffee", "bakery", "bar", "izakaya",
    "sushi", "ramen", "noodle", "diner", "eatery", "food", "dessert",
    "bistro", "grill", "pizzeria", "steakhouse", "tea house", "patisserie",
    "gastropub", "pub", "brewery", "sweets", "ice cream", "donut", "bagel",
    "yakitori", "tempura", "udon", "soba", "curry", "bbq", "shokudo",
    "cake", "pizza", "chinese", "thai", "hawaiian", "korean", "vietnamese",
    "french", "italian", "spanish", "indian", "mexican", "mediterranean",
]

def is_food_category(category: str | None) -> bool:
    """True if `category` (the clean "· Category" suffix text Google Maps
    shows per list row, e.g. "Sushi", "Unagi restaurant", "Grocery store")
    matches a food keyword. Confirmed via a live run that this per-row
    category text is clean and reliable — unlike address/location, which
    is not present anywhere in the list view at all (only on each place's
    individual detail page)."""
    if not category:
        return False
    text = category.lower()
    return any(k in text for k in FOOD_KEYWORDS)


def category_from_detail(detail: str | None) -> str | None:
    """Extract Maps' final ``· Category`` line from a saved-list row."""
    if not detail:
        return None
    lines = [line.strip() for line in detail.splitlines() if line.strip()]
    for line in reversed(lines):
        if line.startswith("·"):
            return line.removeprefix("·").strip() or None
    return lines[-1] if lines else None
