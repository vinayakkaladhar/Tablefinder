"""Turn user preferences into a short, ranked list of candidates (architecture.md §5).

Steps:
1. Normalize the location and cuisines (typos, neighbourhoods).
2. Apply the hard filters inside the chosen location.
3. If fewer than `top_k` match, loosen one filter at a time in a fixed order:
   budget → cuisine → listing type → rating − 0.5. The location is never
   loosened (R-48). Listing type ("Delivery", "Dine-out") is held longer than
   cuisine because it is closer to a hard need: a dine-out-only place is no use
   to someone ordering in.
   Each step is recorded as a message the UI and the LLM can show.
4. Pre-score: rating × log(1 + votes), boosted when the restaurant matches
   keywords in the free-text notes or several requested cuisines.
5. Keep the best `max_candidates` and compact them for the prompt.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace
from typing import Any

import pandas as pd

from app.data.repository import FilterCriteria, RestaurantRepository, apply_filters
from app.models import UserPreferences
from app.services.normalizer import Normalizer

RATING_STEP = 0.5
MAX_DISHES_IN_PROMPT = 3
MAX_REVIEWS_IN_PROMPT = 1

# Loosening a budget adds the nearest tier(s); cheaper first for "medium" (R-43, R-44).
_BUDGET_WIDEN: dict[str, tuple[str, ...]] = {
    "low": ("low", "medium"),
    "medium": ("low", "medium"),
    "high": ("medium", "high"),
}

# Free-text keyword → what it rewards. Kept small and obvious on purpose:
# the LLM does the real reading of the notes; this only orders the shortlist.
_TAG_KEYWORDS: dict[str, tuple[str, ...]] = {
    "quick_service": ("quick", "fast", "takeaway", "take away", "on the go", "grab"),
    "family_friendly": ("family", "kids", "children", "parents", "group"),
    "fine_dining": ("fine dining", "fancy", "upscale", "romantic", "date", "anniversary"),
    "bar": ("bar", "pub", "drinks", "beer", "cocktail", "brewery", "nightlife"),
    "cafe": ("cafe", "café", "coffee", "work from", "laptop"),
    "dessert": ("dessert", "sweet", "cake", "ice cream", "bakery"),
}
_FIELD_KEYWORDS: dict[str, tuple[str, ...]] = {
    "online_order": ("delivery", "deliver", "order online", "home"),
    "book_table": ("book", "reserve", "reservation", "table booking"),
}
_NEGATION = r"(?:no|not|without|avoid|don't want|dont want|never)\s+(?:\w+\s+){0,2}?"
TAG_BONUS = 0.25  # +25% score per matched preference signal
EXTRA_CUISINE_BONUS = 0.10  # +10% per requested cuisine matched beyond the first


@dataclass
class RetrievalResult:
    candidates: list[dict[str, Any]]  # compact prompt-ready dicts, best first
    candidate_ids: list[str]  # same order as `candidates`
    location_label: str
    relaxations: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # input corrections
    matched_count: int = 0  # matches before the cap
    listing_types: list[str] = field(default_factory=list)  # resolved, as in the data

    @property
    def is_empty(self) -> bool:
        return not self.candidates


class Retriever:
    def __init__(self, repo: RestaurantRepository, max_candidates: int = 15) -> None:
        self._repo = repo
        self._normalizer = Normalizer(repo)
        self._max_candidates = max_candidates

    def retrieve(self, prefs: UserPreferences) -> RetrievalResult:
        query = self._normalizer.normalize(prefs)  # may raise InvalidPreferenceError
        in_location = self._repo.in_locations(query.localities)
        result = RetrievalResult(
            [], [], query.location_label, notes=query.notes, listing_types=query.listing_types
        )
        if in_location.empty:
            result.notes.append(f"There are no restaurants in {query.location_label} in our data.")
            return result

        criteria = FilterCriteria(
            localities=frozenset(query.localities),
            budget_tiers=frozenset({prefs.budget}) if prefs.budget else None,
            cuisines=frozenset(query.cuisines) if query.cuisines else None,
            listing_types=frozenset(query.listing_types) if query.listing_types else None,
            min_rating=prefs.min_rating,
        )
        matches, relaxations = self._match_with_relaxation(
            in_location, criteria, prefs, query.cuisines, query.listing_types
        )
        result.relaxations = relaxations
        result.matched_count = len(matches)
        if matches.empty:
            return result

        ranked = rank(matches, prefs.additional_preferences, query.cuisines)
        top = ranked.head(self._max_candidates)
        result.candidate_ids = list(top["restaurant_id"])
        result.candidates = [compact(row) for _, row in top.iterrows()]
        return result

    def _match_with_relaxation(
        self,
        in_location: pd.DataFrame,
        criteria: FilterCriteria,
        prefs: UserPreferences,
        cuisines: list[str],
        listing_types: list[str],
    ) -> tuple[pd.DataFrame, list[str]]:
        relaxations: list[str] = []
        matches = apply_filters(in_location, criteria)
        need = prefs.top_k

        if len(matches) < need and prefs.budget:
            widened = _BUDGET_WIDEN[prefs.budget]
            criteria = replace(criteria, budget_tiers=frozenset(widened))
            before = len(matches)
            matches = apply_filters(in_location, criteria)
            added = [t for t in widened if t != prefs.budget][0]
            relaxations.append(
                f"{_only(before)} {prefs.budget}-budget {_matches(before)}, "
                f"so {added}-budget places are included too."
            )

        if len(matches) < need and criteria.cuisines is not None:
            before = len(matches)
            criteria = replace(criteria, cuisines=None)
            matches = apply_filters(in_location, criteria)
            relaxations.append(
                f"{_only(before)} {_matches(before)} for {', '.join(cuisines)}, "
                "so other cuisines are included too."
            )

        if len(matches) < need and criteria.listing_types is not None:
            before = len(matches)
            criteria = replace(criteria, listing_types=None)
            matches = apply_filters(in_location, criteria)
            relaxations.append(
                f"{_only(before)} {_matches(before)} listed under {' or '.join(listing_types)}, "
                "so places with other listing types are included too."
            )

        if len(matches) < need and criteria.min_rating > 0:
            before = len(matches)
            old = criteria.min_rating
            new = max(0.0, old - RATING_STEP)
            criteria = replace(criteria, min_rating=new)
            matches = apply_filters(in_location, criteria)
            relaxations.append(
                f"{_only(before)} {_matches(before)} rated {old:g}+, "
                f"so the minimum rating was lowered to {new:g}."
            )

        return matches, relaxations


def rank(df: pd.DataFrame, notes: str | None, cuisines: list[str]) -> pd.DataFrame:
    """Sort by pre-score, best first, with a stable tie-break (R-53)."""
    multiplier = pd.Series(1.0, index=df.index)
    for kind, column in preference_signals(notes):
        if kind == "tag":
            hit = df["tags"].map(lambda tags, c=column: c in tags)
        else:
            hit = df[column].fillna(False).astype(bool)
        multiplier += hit.astype(float) * TAG_BONUS
    if len(cuisines) > 1:
        wanted = frozenset(cuisines)
        extra = df["_cuisine_set"].map(lambda s: max(len(s & wanted) - 1, 0))
        multiplier += extra.astype(float) * EXTRA_CUISINE_BONUS
    scored = df.assign(_score=df["_base_score"] * multiplier)
    return scored.sort_values(
        ["_score", "votes", "name", "restaurant_id"], ascending=[False, False, True, True]
    )


def preference_signals(notes: str | None) -> list[tuple[str, str]]:
    """Which tags/fields the free-text notes ask for, ignoring negated ones (R-55, R-56).

    "family dinner, no bars" -> [("tag", "family_friendly")]
    """
    if not notes:
        return []
    text = " " + notes.lower() + " "
    found: list[tuple[str, str]] = []
    for kind, table in (("tag", _TAG_KEYWORDS), ("field", _FIELD_KEYWORDS)):
        for target, words in table.items():
            for word in words:
                pattern = r"\b" + re.escape(word)
                if re.search(pattern, text) and not re.search(r"\b" + _NEGATION + pattern, text):
                    found.append((kind, target))
                    break
    return found


def compact(row: pd.Series) -> dict[str, Any]:
    """The candidate as the LLM sees it (architecture.md §5 step 4). JSON-safe."""
    rating = row["rating"]
    cost = row["cost_for_two"]
    return {
        "id": row["restaurant_id"],
        "name": row["name"],
        "locality": row["locality"],
        "cuisines": _as_list(row["cuisines"]),
        "rating": None if _is_null(rating) else float(rating),
        "votes": int(row["votes"]),
        "cost_for_two": None if _is_null(cost) else int(cost),
        "rest_type": None if _is_null(row["rest_type"]) else row["rest_type"],
        "online_order": None if _is_null(row["online_order"]) else bool(row["online_order"]),
        "book_table": None if _is_null(row["book_table"]) else bool(row["book_table"]),
        "listing_types": _as_list(row["listing_types"]),
        "popular_dishes": _as_list(row["popular_dishes"])[:MAX_DISHES_IN_PROMPT],
        "reviews": _as_list(row["review_snippets"])[:MAX_REVIEWS_IN_PROMPT],
    }


def _as_list(value: Any) -> list[str]:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return []
    return [str(v) for v in list(value)]


def _is_null(value: Any) -> bool:
    return value is None or value is pd.NA or (isinstance(value, float) and math.isnan(value))


def _only(n: int) -> str:
    """'No' / 'Only 1' / 'Only 4' — the start of a relaxation message."""
    return "No" if n == 0 else f"Only {n}"


def _matches(n: int) -> str:
    return "match" if n == 1 else "matches"
