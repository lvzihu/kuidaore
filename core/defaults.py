from core.models import PriceMixTier


def default_price_mix() -> list[PriceMixTier]:
    return [
        PriceMixTier(label="cheap", count=1, max_price_level=1),
        PriceMixTier(label="splurge", count=1, min_price_level=4),
        PriceMixTier(label="flexible", count=3),
    ]
