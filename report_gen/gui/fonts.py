"""Korean-font detection so Hangul never renders as tofu boxes.

Picks the first available system font per platform (Windows: 맑은 고딕,
macOS: 애플 SD 산돌고딕 Neo, Linux: 나눔고딕 등) and applies it to the app.
"""

from __future__ import annotations

import platform
from typing import Optional


# Preference order per platform.
_CANDIDATES = {
    "Windows": ["Malgun Gothic", "맑은 고딕", "Gulim", "Batang"],
    "Darwin": ["Apple SD Gothic Neo", "AppleGothic", "Noto Sans CJK KR"],
    "Linux": [
        "NanumGothic",
        "Noto Sans CJK KR",
        "Noto Sans KR",
        "UnDotum",
        "Baekmuk Gulim",
    ],
}


def pick_korean_font(available: Optional[set[str]] = None) -> Optional[str]:
    """Return the best available Korean font family name, or ``None``.

    Args:
        available: Set of installed font family names.  When ``None`` the set is
            queried from Qt (requires a ``QApplication``).

    Returns:
        A font family name that is both a Korean candidate and installed, the
        first installed candidate, or ``None`` if nothing matches.
    """
    if available is None:
        available = _installed_families()
    candidates = _CANDIDATES.get(platform.system(), _CANDIDATES["Linux"])
    for family in candidates:
        if family in available:
            return family
    # Fall back to any family whose name hints at Korean/CJK support.
    for family in sorted(available):
        low = family.lower()
        if any(k in low for k in ("gothic", "nanum", "cjk", "korea", "myeongjo")):
            return family
    return None


def apply_korean_font(app) -> Optional[str]:
    """Apply a detected Korean font to ``app`` and return the family used."""
    from PySide6.QtGui import QFont

    family = pick_korean_font()
    if family:
        font = QFont(family, 10)
        app.setFont(font)
    return family


def _installed_families() -> set[str]:
    """Return installed font families from Qt (empty set if unavailable)."""
    try:
        from PySide6.QtGui import QFontDatabase

        return set(QFontDatabase.families())
    except Exception:  # noqa: BLE001 - no QApplication / headless
        return set()
