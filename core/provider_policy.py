from __future__ import annotations

from urllib.parse import urlparse


# Providers whose published terms explicitly prohibit proxy/on-behalf booking.
# Keep this list narrow and evidence-based; discovery can still inspect these
# sites, but Kuidaore must hand the actual reservation back to the user.
MANUAL_ONLY_HOSTS: dict[str, str] = {
    "reserve.pokemon-cafe.jp": (
        "Pokémon Cafe prohibits reservations made on behalf of another party; "
        "the user must complete this provider's reservation manually."
    ),
}


def manual_only_reason(url: str | None) -> str | None:
    if not url:
        return None
    hostname = (urlparse(url).hostname or "").lower()
    return MANUAL_ONLY_HOSTS.get(hostname)
