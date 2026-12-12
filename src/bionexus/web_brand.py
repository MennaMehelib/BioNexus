"""Shared, self-contained BioNexus identity for the app and offline reports."""

from urllib.parse import quote

_SYMBOL = (
    '<rect width="48" height="48" rx="13" fill="__SURFACE__"/>'
    '<path d="M10 14h8l6 10 6-10h8M10 24h28M10 34h8l6-10 6 10h8" '
    'fill="none" stroke="__INK__" stroke-width="2.4" stroke-linejoin="round"/>'
    '<path d="M10 14h6m16 0h6M10 34h6m16 0h6" stroke="__ACCENT__" '
    'stroke-width="3.6" stroke-linecap="round"/>'
    '<circle cx="24" cy="24" r="4" fill="__ACCENT__"/>'
)


def symbol(*, dark_background: bool = False) -> str:
    """Render connected expression tracks with a shared compatibility node."""
    surface, ink, accent = (
        ("#E7F5F2", "#0F594F", "#2879A7") if dark_background
        else ("#12483F", "#F3FAF7", "#9FE5CD")
    )
    art = _SYMBOL.replace("__SURFACE__", surface).replace("__INK__", ink).replace("__ACCENT__", accent)
    return f'<svg viewBox="0 0 48 48" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">{art}</svg>'


FAVICON = '<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,' + quote(symbol(), safe="") + '">'
WORDMARK = '<span class="brand-symbol">' + symbol() + '</span><strong class="brand-title">BioNexus</strong>'
