"""Orchestrate one recommendation request (architecture.md §6.4, §6.5).

normalize → retrieve → (no candidates: stop) → build prompt → LLM rank
→ validate picks → merge with dataset facts → response.

Grounding rules:
- The LLM only chooses IDs and writes explanations. Every fact shown on a card
  (name, cuisine, rating, cost) is read from the dataset, never from the LLM.
- Picks with unknown or repeated IDs are dropped; gaps are filled from the
  pre-score order with template explanations.
- If the LLM fails in any way, the whole answer comes from the pre-score order
  with template explanations, and `ai_generated` is False.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass

from app.config import Settings
from app.data.cleaning import normalize_key, truncate
from app.data.repository import RestaurantRepository
from app.models import (
    LLMRecommendation,
    RecommendationItem,
    RecommendationResponse,
    Restaurant,
    UserPreferences,
)
from app.services.llm_ranker import LLMRanker, RankerOutcome
from app.services.prompt_builder import build_user_message
from app.services.retriever import MAX_REVIEWS_IN_PROMPT, RetrievalResult, Retriever
from app.utils.logging import get_request_id, new_request_id

log = logging.getLogger(__name__)

MAX_EXPLANATION_CHARS = 400
MAX_HIGHLIGHTS = 4
MAX_HIGHLIGHT_CHARS = 40
MAX_SUMMARY_CHARS = 600
MAX_DISHES_SHOWN = 5
MAX_REVIEWS_SHOWN = 2


@dataclass
class PickStats:
    kept: int = 0
    unknown_ids: int = 0
    duplicate_ids: int = 0
    name_mismatch: int = 0
    id_repaired: int = 0  # wrong or unknown ID, but the name named another candidate
    ungrounded: int = 0
    filled: int = 0
    reviews_cited: int = 0
    bad_review_refs: int = 0  # a review number the candidate does not have

    @property
    def dropped(self) -> int:
        return self.unknown_ids + self.duplicate_ids + self.name_mismatch


class Recommender:
    def __init__(
        self,
        repo: RestaurantRepository,
        settings: Settings,
        ranker: LLMRanker | None = None,
    ) -> None:
        self._repo = repo
        self._settings = settings
        self._retriever = Retriever(repo, settings.MAX_CANDIDATES)
        self._ranker = ranker if ranker is not None else LLMRanker(settings)

    def recommend(self, prefs: UserPreferences) -> RecommendationResponse:
        """Raises InvalidPreferenceError for unknown locations or cuisines (→ HTTP 422)."""
        request_id = get_request_id() or new_request_id()
        retrieval = self._retriever.retrieve(prefs)

        if retrieval.is_empty:  # nothing to rank: never call the LLM (L-40)
            return self._response([], _empty_summary(retrieval), retrieval, False, request_id)

        if not self._settings.ENABLE_LLM:  # L-41
            outcome = RankerOutcome(failure="llm_disabled")
        else:
            message = build_user_message(
                prefs,
                retrieval.location_label,
                retrieval.candidates,
                retrieval.relaxations,
                self._repo.budget_thresholds,
                retrieval.listing_types,
            )
            outcome = self._ranker.rank(message)

        want = min(prefs.top_k, len(retrieval.candidate_ids))
        if outcome.recommendation is not None:
            items, stats = self._merge(outcome.recommendation, retrieval, want)
            if stats.kept > 0:
                # A summary written about picks we dropped would describe the wrong list.
                summary = (
                    _clean_summary(outcome.recommendation.summary)
                    if stats.unknown_ids == 0 and stats.name_mismatch == 0
                    else None
                )
                self._log(request_id, retrieval, outcome, stats)
                return self._response(items, summary, retrieval, True, request_id)
            outcome.failure = "no_valid_picks"  # L-25

        items = [
            self._item(r, rank, None, None)
            for rank, r in enumerate(self._repo.get_by_ids(retrieval.candidate_ids[:want]), 1)
        ]
        self._log(request_id, retrieval, outcome, PickStats(filled=len(items)))
        summary = _fallback_summary(retrieval, len(items))
        return self._response(items, summary, retrieval, False, request_id)

    # --- Validation and merge (§6.4) ---
    def _merge(
        self, rec: LLMRecommendation, retrieval: RetrievalResult, want: int
    ) -> tuple[list[RecommendationItem], PickStats]:
        candidates = {r.restaurant_id: r for r in self._repo.get_by_ids(retrieval.candidate_ids)}
        by_name = _unique_names(candidates.values())
        stats = PickStats()
        chosen: list[tuple[str, str | None, list[str] | None, int | None]] = []
        seen: set[str] = set()
        # The list order is the ranking; the model's own `rank` numbers are ignored (L-26).
        for pick in rec.picks:
            rid = pick.restaurant_id.strip()
            restaurant = candidates.get(rid)
            if restaurant is None or not same_name(pick.name, restaurant.name):
                # The ID is unknown, or the text names a different restaurant than the ID.
                # If the name is exactly one other candidate's, the model copied the wrong
                # ID next to the right name and text: use that candidate's ID (L-21a).
                repaired = by_name.get(normalize_key(pick.name))
                if repaired is not None and repaired not in seen:
                    rid, restaurant = repaired, candidates[repaired]
                    stats.id_repaired += 1
                elif restaurant is None:
                    stats.unknown_ids += 1  # invented restaurant (L-21)
                    continue
                else:
                    # The text is about a different restaurant than the ID says, and we
                    # cannot tell which one, so neither can be trusted (L-29).
                    stats.name_mismatch += 1
                    continue
            if rid in seen:
                stats.duplicate_ids += 1  # L-22
                continue
            seen.add(rid)
            explanation: str | None = pick.explanation
            highlights: list[str] | None = pick.fit_highlights
            text = " ".join([pick.explanation, *pick.fit_highlights])
            cited = cited_review(pick.review, restaurant)
            if pick.review is not None and cited is None:
                stats.bad_review_refs += 1  # the text stays; only the citation is dropped
            if grounding_problems(restaurant, text):
                stats.ungrounded += 1  # wrong price/rating/votes: use the template (L-29)
                explanation, highlights, cited = None, None, None
            stats.reviews_cited += cited is not None
            chosen.append((rid, explanation, highlights, cited))
            if len(chosen) == want:  # extra picks are ignored (L-23)
                break
        stats.kept = len(chosen)

        for rid in retrieval.candidate_ids:  # fill gaps from the pre-score order (L-24)
            if len(chosen) >= want:
                break
            if rid not in seen:
                seen.add(rid)
                chosen.append((rid, None, None, None))
                stats.filled += 1

        items = [
            self._item(candidates[rid], rank, explanation, highlights, cited)
            for rank, (rid, explanation, highlights, cited) in enumerate(chosen, 1)
        ]
        return items, stats

    def _item(
        self,
        r: Restaurant,
        rank: int,
        explanation: str | None,
        highlights: list[str] | None,
        cited: int | None = None,
    ) -> RecommendationItem:
        text = (explanation or "").strip()
        ai = bool(text)
        reviews = list(r.review_snippets)
        if ai and cited is not None:  # the cited review first, so it sits by the explanation
            reviews.insert(0, reviews.pop(cited))
        chips = [h.strip()[:MAX_HIGHLIGHT_CHARS] for h in (highlights or []) if h and h.strip()]
        return RecommendationItem(
            rank=rank,
            restaurant_id=r.restaurant_id,
            name=r.name,
            locality=r.locality,
            cuisines=r.cuisines,
            cuisines_display=r.cuisines_display,
            rating=r.rating,
            votes=r.votes,
            cost_for_two=r.cost_for_two,
            rest_type=r.rest_type,
            listing_types=r.listing_types,
            explanation=truncate(text, MAX_EXPLANATION_CHARS) if ai else template_explanation(r),
            fit_highlights=(chips or template_highlights(r))[:MAX_HIGHLIGHTS],
            ai_explanation=ai,
            url=r.url,
            popular_dishes=list(r.popular_dishes)[:MAX_DISHES_SHOWN],
            review_snippets=reviews[:MAX_REVIEWS_SHOWN],
            review_cited=ai and cited is not None,
            online_order=r.online_order,
            book_table=r.book_table,
        )

    def _response(
        self,
        items: list[RecommendationItem],
        summary: str | None,
        retrieval: RetrievalResult,
        ai_generated: bool,
        request_id: str,
    ) -> RecommendationResponse:
        return RecommendationResponse(
            items=items,
            summary=summary,
            location=retrieval.location_label,
            relaxations=retrieval.relaxations,
            notes=retrieval.notes,
            ai_generated=ai_generated,
            candidates_considered=len(retrieval.candidates),
            request_id=request_id,
        )

    @staticmethod
    def _log(
        request_id: str, retrieval: RetrievalResult, outcome: RankerOutcome, stats: PickStats
    ) -> None:
        log.info(
            "recommendation served",
            extra={
                "fields": {
                    "request_id": request_id,
                    "location": retrieval.location_label,
                    "matched": retrieval.matched_count,
                    "candidates": len(retrieval.candidates),
                    "relaxations": len(retrieval.relaxations),
                    "fallback_reason": outcome.failure,
                    "picks_kept": stats.kept,
                    "picks_unknown_id": stats.unknown_ids,
                    "picks_duplicate_id": stats.duplicate_ids,
                    "picks_name_mismatch": stats.name_mismatch,
                    "picks_id_repaired": stats.id_repaired,
                    "picks_ungrounded": stats.ungrounded,
                    "picks_filled": stats.filled,
                    "reviews_cited": stats.reviews_cited,
                    "bad_review_refs": stats.bad_review_refs,
                }
            },
        )


# --- Grounding checks ---
_RUPEES = re.compile(r"₹\s?([\d,]+)")
_RATING = re.compile(r"\b([0-5](?:\.\d)?)\s?(?:★|/\s?5\b|stars?\b)", re.I)
_RATED = re.compile(r"\brated\s+([0-5](?:\.\d)?)\b", re.I)
_VOTES = re.compile(r"\b(\d[\d,]*)\s+votes\b", re.I)


def _unique_names(restaurants: Iterable[Restaurant]) -> dict[str, str]:
    """Normalized name → restaurant ID, for names only one candidate has.

    Branches of a chain can share a name; such names are left out, because the
    name alone cannot say which branch the model meant.
    """
    ids: dict[str, list[str]] = {}
    for r in restaurants:
        ids.setdefault(normalize_key(r.name), []).append(r.restaurant_id)
    return {name: found[0] for name, found in ids.items() if name and len(found) == 1}


def cited_review(number: int | None, r: Restaurant) -> int | None:
    """The model's 1-based review number → an index into r.review_snippets, if valid.

    Only reviews the model was shown count (the first MAX_REVIEWS_IN_PROMPT).
    """
    if number is None or isinstance(number, bool):
        return None
    shown = min(len(r.review_snippets), MAX_REVIEWS_IN_PROMPT)
    return number - 1 if 1 <= number <= shown else None


def same_name(claimed: str, actual: str) -> bool:
    """Loose name match: case/punctuation ignored, and a shortened name is accepted."""
    a, b = normalize_key(claimed), normalize_key(actual)
    return bool(a) and (a == b or a in b or b in a)


def grounding_problems(r: Restaurant, text: str) -> list[str]:
    """Numbers in LLM text that contradict the restaurant's data (₹ cost, rating, votes)."""
    problems: list[str] = []
    for raw in _RUPEES.findall(text):
        value = int(raw.replace(",", ""))
        if value != r.cost_for_two:
            problems.append(f"mentions ₹{value}, data says {r.cost_for_two}")
    for raw in set(_RATING.findall(text) + _RATED.findall(text)):
        if r.rating is None or abs(float(raw) - r.rating) > 1e-9:
            problems.append(f"mentions rating {raw}, data says {r.rating}")
    for raw in _VOTES.findall(text):
        if int(raw.replace(",", "")) != r.votes:
            problems.append(f"mentions {raw} votes, data says {r.votes}")
    return problems


# --- Templates used when the LLM is unavailable (§6.5) ---
def template_explanation(r: Restaurant) -> str:
    parts: list[str] = []
    kind = r.rest_type or "Restaurant"
    parts.append(f"{kind} in {r.locality}")
    if r.cuisines_display:
        parts[-1] += f" serving {r.cuisines_display}"
    if r.rating is not None:
        parts.append(f"rated {r.rating:g} from {r.votes:,} votes")
    else:
        parts.append("not rated yet")
    if r.cost_for_two is not None:
        parts.append(f"about ₹{r.cost_for_two:,} for two")
    return ", ".join(parts) + "."


def template_highlights(r: Restaurant) -> list[str]:
    chips: list[str] = []
    if r.cuisines_display:
        chips.append(r.cuisines_display.split(",")[0].strip())
    if r.cost_for_two is not None:
        chips.append(f"₹{r.cost_for_two:,} for two")
    if r.rating is not None:
        chips.append(f"{r.rating:g}★ ({r.votes:,} votes)")
    else:
        chips.append("Not rated yet")
    return chips


def _clean_summary(text: str | None) -> str | None:
    text = (text or "").strip()
    return truncate(text, MAX_SUMMARY_CHARS) if text else None  # L-31


def _fallback_summary(retrieval: RetrievalResult, count: int) -> str:
    return (
        f"Top {count} matches in {retrieval.location_label}, ordered by rating and "
        "popularity. AI explanations are not available right now."
    )


def _empty_summary(retrieval: RetrievalResult) -> str:
    return (
        f"No restaurants in {retrieval.location_label} match these preferences, even after "
        "loosening the filters. Try a different budget, fewer cuisines or a lower minimum rating."
    )
