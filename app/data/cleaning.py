"""Pure parsing helpers for raw Zomato values.

Every function accepts messy input (None, NaN, numbers, padded strings) and
returns a clean value or None. Covered cases are listed in docs/edgecase.md
(D-10 … D-46).
"""

from __future__ import annotations

import ast
import hashlib
import math
import re
from collections.abc import Iterable
from typing import Literal

BudgetTier = Literal["low", "medium", "high"]

_WS = re.compile(r"\s+")
_HTML_TAG = re.compile(r"<[^>]+>")
_RATING = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*(?:/\s*5)?\s*$")

# rest_type value -> tags. See architecture.md §3.3.
_TAG_RULES: dict[str, tuple[str, ...]] = {
    "quick_service": ("Quick Bites", "Takeaway", "Food Court", "Kiosk", "Food Truck", "Delivery"),
    "family_friendly": ("Casual Dining", "Fine Dining", "Dhaba", "Bhojanalya", "Mess"),
    "fine_dining": ("Fine Dining",),
    "bar": ("Bar", "Pub", "Lounge", "Club", "Microbrewery"),
    "cafe": ("Cafe", "Irani Cafee"),
    "dessert": ("Dessert Parlor", "Bakery", "Sweet Shop", "Confectionery"),
}


def is_missing(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return isinstance(value, str) and value.strip().lower() in {"", "nan", "none", "null"}


def fix_mojibake(text: str) -> str:
    """Undo UTF-8 text that was wrongly decoded as Latin-1, possibly several times.

    "CafÃ\\x83Â\\x83…©" -> "Café". Correct text is returned unchanged.
    """
    for _ in range(10):
        try:
            fixed = text.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            break
        if fixed == text:
            break
        text = fixed
    return text


_MOJIBAKE_PAIR = re.compile(r"[\xc2\xc3][\x80-\xbf]")
# A run of mis-decoded characters: contains at least one 'Ã‹'/'Â‹' pair.
_MOJIBAKE_RUN = re.compile(r"[\xc2\xc3\x80-\xbf]*[\xc2\xc3][\x80-\xbf][\xc2\xc3\x80-\xbf]*")
_ORPHAN_CONT = re.compile(r"(?<![\xc2\xc3])([\x80-\xbf])")
_C1_CONTROL = re.compile(r"[\x80-\x9f]")


def _repair_run(match: re.Match[str]) -> str:
    run = match.group()
    fixed = fix_mojibake(_ORPHAN_CONT.sub(lambda m: "\xc2" + m.group(1), run))
    return "" if _MOJIBAKE_PAIR.search(fixed) else fixed


def _cp1252_char(match: re.Match[str]) -> str:
    try:
        return match.group().encode("latin-1").decode("cp1252")
    except UnicodeDecodeError:  # 0x81, 0x8D, 0x8F, 0x90, 0x9D are undefined
        return ""


def repair_review_text(text: str) -> str:
    """Fix the three kinds of encoding damage found in review text.

    1. Repeated UTF-8 → Latin-1 mis-decoding (as in names), where in addition
       the 'Â' (0xC2) before many continuation bytes was lost. Each damaged run
       gets the 0xC2 back and is decoded again; a run that still fails is removed.
    2. Stray Windows-1252 characters such as 0x92 (’) and 0x93/0x94 (“ ”).
    Clean text is returned unchanged.
    """
    text = _MOJIBAKE_RUN.sub(_repair_run, text)
    return _C1_CONTROL.sub(_cp1252_char, text)


def clean_text(value: object) -> str | None:
    """Fix encoding, collapse whitespace and trim. Empty -> None."""
    if is_missing(value):
        return None
    text = _WS.sub(" ", fix_mojibake(str(value))).strip()
    return text or None


def parse_rating(value: object) -> float | None:
    """'4.1/5', '4.1 /5', '4' -> 4.1 / 4.0. 'NEW', '-', empty, out of range -> None."""
    if is_missing(value):
        return None
    if isinstance(value, int | float):
        rating = float(value)
    else:
        match = _RATING.match(str(value))
        if not match:
            return None
        rating = float(match.group(1))
    return rating if 0.0 <= rating <= 5.0 else None


def parse_cost(value: object) -> int | None:
    """'1,200' -> 1200, 800 -> 800. Empty, '-', zero or negative -> None."""
    if is_missing(value):
        return None
    if isinstance(value, int | float):
        cost = float(value)
    else:
        try:
            cost = float(str(value).replace(",", "").strip())
        except ValueError:
            return None
    if math.isnan(cost) or cost <= 0:
        return None
    return int(round(cost))


def parse_votes(value: object) -> int:
    """Missing, negative or non-numeric -> 0."""
    if is_missing(value):
        return 0
    try:
        votes = int(float(str(value).replace(",", "")))
    except ValueError:
        return 0
    return max(votes, 0)


def split_list(value: object) -> list[str]:
    """'A, B,, A ,' -> ['A', 'B']: trimmed, empty items dropped, duplicates removed."""
    if is_missing(value):
        return []
    seen: dict[str, None] = {}
    for part in fix_mojibake(str(value)).split(","):
        item = _WS.sub(" ", part).strip()
        if item and item.lower() not in {k.lower() for k in seen}:
            seen[item] = None
    return list(seen)


def split_cuisines(value: object) -> list[str]:
    """'North Indian, Chinese' -> ['north indian', 'chinese'] (lowercased for matching)."""
    return [c.lower() for c in split_list(value)]


def yes_no_to_bool(value: object) -> bool | None:
    if is_missing(value):
        return None
    text = str(value).strip().lower()
    if text == "yes":
        return True
    if text == "no":
        return False
    return None


def normalize_key(text: str) -> str:
    """Lowercase, drop punctuation, collapse whitespace. Used for IDs and matching."""
    text = re.sub(r"[^\w\s]", " ", text.lower())
    return _WS.sub(" ", text).strip()


def make_restaurant_id(name: str, address: str | None) -> str:
    """Stable ID from name + address. Small punctuation/spacing differences give the same ID."""
    key = f"{normalize_key(name)}|{normalize_key(address or '')}"
    return "r_" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def budget_tier(cost: int | None, thresholds: tuple[int, int]) -> BudgetTier | None:
    """Cost for two -> tier. Boundaries are inclusive: cost == low_max is 'low'."""
    if cost is None:
        return None
    low_max, medium_max = thresholds
    if cost <= low_max:
        return "low"
    if cost <= medium_max:
        return "medium"
    return "high"


def derive_tags(rest_type: object) -> list[str]:
    """'Casual Dining, Bar' -> ['family_friendly', 'bar']."""
    types = {t.lower() for t in split_list(rest_type)}
    return [
        tag
        for tag, triggers in _TAG_RULES.items()
        if any(trigger.lower() in types for trigger in triggers)
    ]


def parse_reviews(value: object, max_reviews: int = 3, max_chars: int = 200) -> list[str]:
    """Turn the raw `reviews_list` string into up to `max_reviews` short, clean snippets.

    The raw value is a Python-literal list of ('Rated 4.0', 'RATED\\n  text') tuples.
    It is parsed with ast.literal_eval, which only accepts literals, never code.
    """
    if is_missing(value):
        return []
    try:
        parsed = ast.literal_eval(str(value))
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return []
    if not isinstance(parsed, list):
        return []
    snippets: list[str] = []
    for item in parsed:
        text = item[1] if isinstance(item, tuple | list) and len(item) > 1 else item
        if not isinstance(text, str):
            continue
        text = _HTML_TAG.sub(" ", repair_review_text(text))
        text = re.sub(r"^\s*RATED\s*", "", text)
        text = _WS.sub(" ", text).strip()
        if not text:
            continue
        snippets.append(truncate(text, max_chars))
        if len(snippets) >= max_reviews:
            break
    return snippets


def truncate(text: str, max_chars: int) -> str:
    """Cut at a word boundary and add an ellipsis if the text is too long."""
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars].rsplit(" ", 1)[0].rstrip(" ,.;:")
    return cut + "…"


def most_common_spelling(values: Iterable[str]) -> dict[str, str]:
    """Map each spelling to the most frequent spelling of the same normalized key.

    ['BTM', 'Btm', 'BTM'] -> {'BTM': 'BTM', 'Btm': 'BTM'}. Ties go to the
    alphabetically first spelling, so the result is deterministic.
    """
    counts: dict[str, dict[str, int]] = {}
    for value in values:
        group = counts.setdefault(normalize_key(value), {})
        group[value] = group.get(value, 0) + 1
    mapping: dict[str, str] = {}
    for group in counts.values():
        best = sorted(group.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        for spelling in group:
            mapping[spelling] = best
    return mapping
