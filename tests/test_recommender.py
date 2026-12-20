"""Recommender orchestration with a fake LLM ranker. IDs refer to docs/edgecase.md."""

import pytest

from app.config import Settings
from app.models import LLMRecommendation, RankedPick, Restaurant, UserPreferences
from app.services.llm_ranker import RankerOutcome
from app.services.normalizer import InvalidPreferenceError
from app.services.recommender import (
    Recommender,
    grounding_problems,
    same_name,
    template_explanation,
)
from tests.conftest import make_repo, restaurant


class FakeRanker:
    def __init__(self, outcome=None, picks=None, summary="A summary."):
        if outcome is None:
            rec = LLMRecommendation(picks=picks or [], summary=summary)
            outcome = RankerOutcome(recommendation=rec)
        self.outcome = outcome
        self.messages = []

    def rank(self, message):
        self.messages.append(message)
        return self.outcome


def pick(row, text="Because it fits.", highlights=("Italian",), rank=1, name=None):
    """A pick for a row dict (its real id and name), or for a bare id string."""
    rid = row["restaurant_id"] if isinstance(row, dict) else row
    real_name = row["name"] if isinstance(row, dict) else "Unknown Place"
    return RankedPick(
        restaurant_id=rid,
        name=name or real_name,
        rank=rank,
        explanation=text,
        fit_highlights=list(highlights),
    )


@pytest.fixture
def rows():
    # Pre-score order: R0 (most votes) … R5 (fewest).
    return [restaurant(name=f"R{i}", votes=1000 - i * 100, rating=4.0) for i in range(6)]


def rec(rows, ranker, enable_llm=True, **prefs):
    prefs.setdefault("location", "Indiranagar")
    prefs.setdefault("top_k", 3)
    settings = Settings(_env_file=None, ENABLE_LLM=enable_llm)  # type: ignore[call-arg]
    return Recommender(make_repo(rows), settings, ranker).recommend(UserPreferences(**prefs))


def ids(rows, *idx):
    return [rows[i]["restaurant_id"] for i in idx]


def test_valid_llm_output_merged_with_data(rows):  # L-20
    ranker = FakeRanker(
        picks=[pick(rows[2], "Two."), pick(rows[0], "Zero."), pick(rows[4], "Four.")]
    )
    r = rec(rows, ranker)
    assert r.ai_generated and r.summary == "A summary."
    assert [i.name for i in r.items] == ["R2", "R0", "R4"]
    assert [i.rank for i in r.items] == [1, 2, 3]
    assert [i.explanation for i in r.items] == ["Two.", "Zero.", "Four."]
    assert all(i.ai_explanation for i in r.items)
    assert r.items[0].rating == 4.0 and r.items[0].cost_for_two == 400  # facts from data
    assert len(ranker.messages) == 1 and r.candidates_considered == 6


def test_invented_ids_dropped_and_gaps_filled(rows):  # L-21, L-24
    ranker = FakeRanker(
        picks=[pick("r_made_up_001"), pick(rows[3], "Three."), pick("Burger Palace Delhi")]
    )
    r = rec(rows, ranker)
    assert r.ai_generated
    assert [i.name for i in r.items] == ["R3", "R0", "R1"]
    assert [i.ai_explanation for i in r.items] == [True, False, False]
    assert r.items[1].explanation == template_explanation_for(rows[0])


def template_explanation_for(row):
    return template_explanation(Restaurant(**row))


def test_duplicates_dropped(rows):  # L-22
    r = rec(rows, FakeRanker(picks=[pick(rows[1], "First."), pick(rows[1], "Again.")]))
    assert [i.name for i in r.items] == ["R1", "R0", "R2"] and r.items[0].explanation == "First."


def test_extra_picks_ignored(rows):  # L-23
    picks = [pick(row) for row in rows]
    assert len(rec(rows, FakeRanker(picks=picks)).items) == 3


def test_list_order_wins_over_rank_numbers(rows):  # L-26
    picks = [pick(rows[4], rank=9), pick(rows[1], rank=1)]
    r = rec(rows, FakeRanker(picks=picks), top_k=2)
    assert [i.name for i in r.items] == ["R4", "R1"] and [i.rank for i in r.items] == [1, 2]


def test_zero_valid_picks_is_full_fallback(rows):  # L-25
    r = rec(rows, FakeRanker(picks=[pick("r_nope")]))
    assert not r.ai_generated and [i.name for i in r.items] == ["R0", "R1", "R2"]
    assert "not available" in r.summary


def test_empty_explanation_gets_template(rows):  # L-27
    r = rec(rows, FakeRanker(picks=[pick(rows[0], "   ")]), top_k=1)
    assert not r.items[0].ai_explanation and "rated 4" in r.items[0].explanation


def test_long_explanation_and_highlights_trimmed(rows):  # L-28, L-33
    p = pick(rows[0], "word " * 200, highlights=["a", "", "b", "c", "d", "e", "x" * 100])
    item = rec(rows, FakeRanker(picks=[p]), top_k=1).items[0]
    assert len(item.explanation) <= 401 and item.explanation.endswith("…")
    assert item.fit_highlights == ["a", "b", "c", "d"]


def test_empty_highlights_get_template(rows):  # L-33
    item = rec(rows, FakeRanker(picks=[pick(rows[0], highlights=[])]), top_k=1).items[0]
    assert item.fit_highlights[0] == "North Indian" and "₹400 for two" in item.fit_highlights


def test_blank_summary_becomes_none(rows):  # L-31
    r = rec(rows, FakeRanker(picks=[pick(rows[0])], summary="  "), top_k=1)
    assert r.summary is None


@pytest.mark.parametrize(
    "reason", ["timeout", "rate_limited", "auth", "no_credentials", "invalid_output", "max_tokens"]
)
def test_llm_failure_uses_fallback(rows, reason):  # L-10 … L-17
    r = rec(rows, FakeRanker(outcome=RankerOutcome(failure=reason)))
    assert not r.ai_generated and [i.name for i in r.items] == ["R0", "R1", "R2"]
    assert all(not i.ai_explanation for i in r.items) and all(i.explanation for i in r.items)


def test_llm_disabled_skips_call(rows):  # L-41
    ranker = FakeRanker(picks=[pick(rows[5])])
    r = rec(rows, ranker, enable_llm=False)
    assert ranker.messages == [] and not r.ai_generated


def test_no_candidates_no_llm_call():  # L-40
    ranker = FakeRanker()
    r = rec([restaurant(rating=2.0)], ranker, min_rating=4.5)
    assert ranker.messages == [] and r.items == [] and not r.ai_generated
    assert "No restaurants" in r.summary and r.relaxations


def test_single_candidate_still_goes_to_llm():  # L-04 decision
    row = restaurant(name="Only")
    ranker = FakeRanker(picks=[pick(row, "The only one.")])
    r = rec([row], ranker, top_k=5)
    assert len(ranker.messages) == 1 and r.items[0].explanation == "The only one."


def test_unknown_location_propagates(rows):
    with pytest.raises(InvalidPreferenceError):
        rec(rows, FakeRanker(), location="Delhi")


def test_notes_and_relaxations_passed_through(rows):
    r = rec(
        rows,
        FakeRanker(outcome=RankerOutcome(failure="timeout")),
        location="indranagar",
        budget="low",
        top_k=3,
    )
    assert r.location == "Indiranagar" and r.notes and r.relaxations


def test_unrated_restaurant_template_does_not_invent_rating():  # L-43
    row = restaurant(name="New", rating=None, cost=None)
    item = rec([row], FakeRanker(outcome=RankerOutcome(failure="timeout")), top_k=1).items[0]
    assert "not rated yet" in item.explanation and "₹" not in item.explanation
    assert "Not rated yet" in item.fit_highlights


def test_request_id_present(rows):
    assert rec(rows, FakeRanker(outcome=RankerOutcome(failure="timeout"))).request_id


# --- Grounding checks ---
def test_name_mismatch_pick_dropped_and_summary_withheld(rows):  # L-29
    # The model's ID says R2 but the text is about another restaurant.
    wrong = pick(rows[2], "Wanley offers Chinese food.", name="Wanley")
    r = rec(rows, FakeRanker(picks=[pick(rows[1], "One."), wrong]), top_k=2)
    assert [i.name for i in r.items] == ["R1", "R0"]
    assert [i.ai_explanation for i in r.items] == [True, False]
    assert r.summary is None


def test_wrong_id_repaired_from_exact_name(rows):  # L-21a
    # The model wrote R3's name and text but copied R2's ID (seen live: "Roots" on Hunan's ID).
    swapped = pick(rows[2], "R3 is lovely.", name="R3")
    r = rec(rows, FakeRanker(picks=[pick(rows[1], "One."), swapped]), top_k=2)
    assert [i.name for i in r.items] == ["R1", "R3"]
    assert [i.ai_explanation for i in r.items] == [True, True]
    assert r.items[1].explanation == "R3 is lovely."
    assert r.summary == "A summary."  # names were right, so the summary is kept


def test_unknown_id_repaired_from_exact_name(rows):  # L-21a
    r = rec(rows, FakeRanker(picks=[pick("r_made_up", "Nice.", name="r4")]), top_k=1)
    assert [i.name for i in r.items] == ["R4"] and r.items[0].ai_explanation


def test_repair_to_already_chosen_restaurant_is_a_duplicate(rows):
    picks = [pick(rows[3], "First."), pick(rows[2], "Again.", name="R3")]
    r = rec(rows, FakeRanker(picks=picks), top_k=2)
    assert [i.name for i in r.items] == ["R3", "R0"]
    assert [i.ai_explanation for i in r.items] == [True, False]


def test_no_repair_when_name_is_ambiguous(rows):
    # Two branches share a name, so the name alone cannot pick one.
    twin = dict(rows[4], name="R3", restaurant_id="r_0000000000aa")
    rows = [*rows, twin]
    r = rec(rows, FakeRanker(picks=[pick(rows[2], "Which one?", name="R3")]), top_k=1)
    assert [i.name for i in r.items] == ["R0"] and not r.items[0].ai_explanation
    assert r.summary is None or "not available" in r.summary


def test_repaired_pick_checked_against_its_own_data(rows):
    row3 = rows[3]
    wrong_cost = row3["cost_for_two"] + 111
    swapped = pick(rows[2], f"About ₹{wrong_cost} for two.", name="R3")
    item = rec(rows, FakeRanker(picks=[swapped]), top_k=1).items[0]
    assert item.name == "R3" and not item.ai_explanation  # template, not the wrong price


def test_shortened_name_accepted(rows):
    row = dict(rows[0], name="Asia Kitchen By Mainland China")
    r = rec([row], FakeRanker(picks=[pick(row, "Great.", name="Asia Kitchen")]), top_k=1)
    assert r.items[0].ai_explanation


def test_wrong_numbers_replace_explanation_with_template(rows):  # L-29
    p = pick(rows[0], "Only ₹999 for two and rated 4.9.", highlights=["4.9★"])
    item = rec(rows, FakeRanker(picks=[p]), top_k=1).items[0]
    assert not item.ai_explanation and "₹400" in item.explanation
    assert "4.9★" not in item.fit_highlights


def test_correct_numbers_kept(rows):
    p = pick(
        rows[0],
        "About ₹400 for two, rated 4.0 from 1,000 votes.",
        highlights=["4.0★ (1,000 votes)"],
    )
    assert rec(rows, FakeRanker(picks=[p]), top_k=1).items[0].ai_explanation


@pytest.mark.parametrize(
    "text, problems",
    [
        ("₹400 for two, 4.0★, 1,000 votes", 0),
        ("rated 4 overall", 0),
        ("₹500 for two", 1),
        ("4.3★ (1,000 votes)", 1),
        ("rated 3.9", 1),
        ("4.0/5 from 999 votes", 1),
        ("Italian food, great for kids", 0),
    ],
)
def test_grounding_problems(text, problems):
    r = Restaurant(**restaurant(name="X", rating=4.0, votes=1000, cost=400))
    assert len(grounding_problems(r, text)) == problems


def test_grounding_unrated_restaurant_with_rating_claim():
    r = Restaurant(**restaurant(name="X", rating=None))
    assert grounding_problems(r, "rated 4.5")


@pytest.mark.parametrize(
    "claimed, actual, ok",
    [
        ("Onesta", "Onesta", True),
        ("onesta!", "Onesta", True),
        ("Asia Kitchen", "Asia Kitchen By Mainland China", True),
        ("Wanley", "Corner House Ice Cream", False),
        ("", "Onesta", False),
    ],
)
def test_same_name(claimed, actual, ok):
    assert same_name(claimed, actual) is ok


# --- Listing types ---
def test_listing_types_reach_prompt_and_items():
    rows = [
        restaurant(name="Del", listing_types=("Delivery", "Dine-out")),
        restaurant(name="Dine", listing_types=("Dine-out",)),
    ]
    ranker = FakeRanker(outcome=RankerOutcome(failure="timeout"))
    r = rec(rows, ranker, top_k=1, listing_types=["delivery"])
    assert [i.name for i in r.items] == ["Del"]
    assert r.items[0].listing_types == ["Delivery", "Dine-out"]
    assert '"listing_types": [\n  "Delivery"\n ]' in ranker.messages[0]  # resolved spelling


# --- Evidence: dishes and diner reviews next to the explanation ---
def cite(row, review, text="Diners mention it is good."):
    p = pick(row, text)
    p.review = review
    return p


def test_cited_review_shown_first(rows):
    r = rec(rows, FakeRanker(picks=[cite(rows[0], 2)]), top_k=1)
    item = r.items[0]
    assert item.review_cited
    assert item.review_snippets == ["Good.", "Nice."]  # review 2 moved to the front
    assert item.popular_dishes == ["Dish A", "Dish B"]
    assert item.online_order is True and item.book_table is False


def test_no_citation_keeps_data_order(rows):
    item = rec(rows, FakeRanker(picks=[cite(rows[0], None)]), top_k=1).items[0]
    assert not item.review_cited and item.review_snippets == ["Nice.", "Good."]


@pytest.mark.parametrize("number", [0, 3, 9, -1, True])
def test_invalid_review_number_ignored(rows, number):
    # Review 3 exists in the data but was not in the prompt (2 per candidate).
    item = rec(rows, FakeRanker(picks=[cite(rows[0], number)]), top_k=1).items[0]
    assert item.ai_explanation and item.explanation == "Diners mention it is good."
    assert not item.review_cited and item.review_snippets == ["Nice.", "Good."]


def test_ungrounded_pick_drops_citation(rows):
    bad = cite(rows[0], 1, text="Only ₹99 for two, diners love it.")
    item = rec(rows, FakeRanker(picks=[bad]), top_k=1).items[0]
    assert not item.ai_explanation and not item.review_cited


def test_fallback_still_shows_evidence(rows):
    r = rec(rows, FakeRanker(outcome=RankerOutcome(failure="timeout")), top_k=1)
    item = r.items[0]
    assert not r.ai_generated and not item.review_cited
    assert item.review_snippets == ["Nice.", "Good."] and item.popular_dishes == ["Dish A", "Dish B"]


def test_prompt_asks_for_review_numbers(rows):
    ranker = FakeRanker(picks=[pick(rows[0])])
    rec(rows, ranker, top_k=1)
    assert '"Nice."' in ranker.messages[0] and '"Good."' in ranker.messages[0]
    assert '"Okay."' not in ranker.messages[0]  # only two reviews per candidate
