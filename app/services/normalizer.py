"""Match the user's location and cuisines to values that exist in the data (architecture.md §4.2).

Rules (edgecase R-10 … R-21):
- Case and spacing never matter ("  INDIRANAGAR " is an exact match; no note).
- A neighbourhood name covers all its parts: "Koramangala" also searches
  "Koramangala 1st Block" … "8th Block"; "Whitefield" also searches
  "ITPL Main Road, Whitefield". A note says so (R-13).
- Small typos are corrected with fuzzy matching, and a note says so (R-11, R-18).
- An unknown location, or cuisines that are all unknown, raise
  InvalidPreferenceError with suggestions (R-12, R-20). Unknown cuisines among
  known ones are dropped with a note (R-19).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from rapidfuzz import fuzz, process

from app.data.cleaning import normalize_key
from app.data.repository import RestaurantRepository
from app.models import UserPreferences

# fuzz.ratio score (0–100) needed to auto-correct a typo. "Koramangla" vs
# "Koramangala" scores ~95; unrelated names score far lower.
AUTO_CORRECT_SCORE = 85
# Below this WRatio score a "suggestion" is noise ("Delhi" -> "Sadashiv Nagar"),
# so the most common values are suggested instead.
SUGGESTION_MIN_SCORE = 70
SUGGESTION_COUNT = 3


class InvalidPreferenceError(ValueError):
    """A preference cannot be matched to the data. Maps to HTTP 422."""

    def __init__(self, field: str, message: str, suggestions: list[str]) -> None:
        super().__init__(message)
        self.field = field
        self.message = message
        self.suggestions = suggestions


@dataclass
class NormalizedQuery:
    localities: list[str]  # the localities to search
    location_label: str  # what to call the location in messages
    cuisines: list[str]  # cuisines that exist in the data (lowercase)
    listing_types: list[str] = field(default_factory=list)  # as spelled in the data
    notes: list[str] = field(default_factory=list)  # corrections to show the user


class Normalizer:
    def __init__(self, repo: RestaurantRepository) -> None:
        self._localities = repo.locations()
        self._loc_by_key = {normalize_key(loc): loc for loc in self._localities}
        self._groups = _neighbourhood_groups(self._localities)
        self._cuisines = repo.cuisines()
        self._cuisine_set = set(self._cuisines)
        self._popular_localities = _most_common(repo.meta.get("locations", []))
        self._popular_cuisines = _most_common(repo.meta.get("cuisines", []))
        self._listing_by_key = {normalize_key(t): t for t in repo.listing_types()}

    def normalize(self, prefs: UserPreferences) -> NormalizedQuery:
        notes: list[str] = []
        localities, label = self._resolve_location(prefs.location, notes)
        cuisines = self._resolve_cuisines(prefs.cuisines, notes)
        listing_types = self._resolve_listing_types(prefs.listing_types, notes)
        return NormalizedQuery(
            localities, label, cuisines, notes=notes, listing_types=listing_types
        )

    # --- Location ---
    def _resolve_location(self, raw: str, notes: list[str]) -> tuple[list[str], str]:
        key = normalize_key(raw)
        if not key:
            raise InvalidPreferenceError("location", "Please choose a location.", [])
        match = self._loc_by_key.get(key)
        if match is None:
            match = self._fuzzy(key, list(self._loc_by_key), AUTO_CORRECT_SCORE)
            if match is not None:
                match = self._loc_by_key[match]
                notes.append(f'Showing results for "{match}" (closest match to "{raw}").')
        if match is None:
            raise InvalidPreferenceError(
                "location",
                f'"{raw}" is not a location in our data. The data covers Bangalore only.',
                self._suggest(key, self._localities, self._popular_localities),
            )
        group = self._groups.get(match, [match])
        if len(group) > 1:
            others = [g for g in group if g != match]
            listed = _join(others) if len(others) <= 3 else f"{others[0]} … {others[-1]}"
            notes.append(f"Searching all of {match}, including {listed}.")
        return group, match

    # --- Cuisines ---
    def _resolve_cuisines(self, requested: list[str], notes: list[str]) -> list[str]:
        if not requested:
            return []
        resolved: dict[str, None] = {}
        unknown: list[str] = []
        for raw in requested:
            cuisine = raw.lower().strip()
            if cuisine in self._cuisine_set:
                resolved[cuisine] = None
                continue
            match = self._fuzzy(cuisine, self._cuisines, AUTO_CORRECT_SCORE)
            if match is not None:
                resolved[match] = None
                notes.append(f'Using cuisine "{match}" for "{raw}".')
            else:
                unknown.append(raw)
        if not resolved:
            suggestions = [
                s for u in unknown for s in self._suggest(u, self._cuisines, self._popular_cuisines)
            ]
            raise InvalidPreferenceError(
                "cuisines",
                f"None of these cuisines are in our data: {_join(unknown)}.",
                list(dict.fromkeys(suggestions))[:SUGGESTION_COUNT],
            )
        if unknown:
            notes.append(f"Ignored unknown cuisine(s): {_join(unknown)}.")
        return list(resolved)

    # --- Listing types ---
    def _resolve_listing_types(self, requested: list[str], notes: list[str]) -> list[str]:
        """Match against the few listing types in the data ("dine out" -> "Dine-out")."""
        if not requested:
            return []
        known = list(self._listing_by_key.values())
        resolved: dict[str, None] = {}
        unknown: list[str] = []
        for raw in requested:
            key = normalize_key(raw)
            match = self._listing_by_key.get(key)
            if match is None and key:
                fuzzy = self._fuzzy(key, list(self._listing_by_key), AUTO_CORRECT_SCORE)
                if fuzzy is not None:
                    match = self._listing_by_key[fuzzy]
                    notes.append(f'Using listing type "{match}" for "{raw}".')
            if match is None:
                unknown.append(raw)
            else:
                resolved[match] = None
        if not resolved:
            # There are only a handful, so the suggestions are all of them.
            raise InvalidPreferenceError(
                "listing_types",
                f"Unknown listing type(s): {_join(unknown)}. Choose from: {_join(known)}.",
                known,
            )
        if unknown:
            notes.append(f"Ignored unknown listing type(s): {_join(unknown)}.")
        return list(resolved)

    # --- Helpers ---
    @staticmethod
    def _fuzzy(query: str, choices: list[str], min_score: int) -> str | None:
        best = process.extractOne(
            query, choices, scorer=fuzz.ratio, processor=normalize_key, score_cutoff=min_score
        )
        return best[0] if best else None

    @staticmethod
    def _suggest(query: str, choices: list[str], popular: list[str]) -> list[str]:
        found = process.extract(
            query,
            choices,
            scorer=fuzz.WRatio,
            processor=normalize_key,
            limit=SUGGESTION_COUNT,
            score_cutoff=SUGGESTION_MIN_SCORE,
        )
        return [name for name, _score, _idx in found] or popular[:SUGGESTION_COUNT]


def _neighbourhood_groups(localities: list[str]) -> dict[str, list[str]]:
    """Map a locality to itself plus the localities that are parts of it.

    "Koramangala" -> [Koramangala, Koramangala 1st Block, …]: another locality
    belongs to X if its name starts with "X " or ends with ", X".
    """
    groups: dict[str, list[str]] = {}
    for parent in localities:
        pk = normalize_key(parent)
        members = [
            other
            for other in localities
            if other != parent
            and (normalize_key(other).startswith(pk + " ") or other.endswith(", " + parent))
        ]
        if members:
            groups[parent] = [parent, *sorted(members)]
    return groups


def _most_common(counts: list[dict[str, object]]) -> list[str]:
    """meta.json entries [{"name", "count"}] -> names, most common first."""
    ordered = sorted(counts, key=lambda e: (-int(str(e["count"])), str(e["name"])))
    return [str(e["name"]) for e in ordered]


def _join(items: list[str]) -> str:
    if len(items) <= 2:
        return " and ".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]
