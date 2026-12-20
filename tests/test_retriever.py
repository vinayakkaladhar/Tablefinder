"""Candidate retrieval: filters, relaxation, pre-scoring, cap. IDs refer to docs/edgecase.md."""

import json
import math

import pytest

from app.models import UserPreferences
from app.services.normalizer import InvalidPreferenceError
from app.services.retriever import Retriever, preference_signals
from tests.conftest import make_repo, restaurant


def retrieve(rows, max_candidates=25, **prefs):
    prefs.setdefault("location", "Indiranagar")
    return Retriever(make_repo(rows), max_candidates).retrieve(UserPreferences(**prefs))


def names(result):
    return [c["name"] for c in result.candidates]


# --- Hard filters, each alone and combined ---
def test_location_filter():
    rows = [restaurant(name="In"), restaurant(name="Out", locality="BTM")]
    assert names(retrieve(rows, top_k=1)) == ["In"]


def test_budget_filter():
    rows = [
        restaurant(name="Cheap", cost=200),
        restaurant(name="Mid", cost=500),
        restaurant(name="Dear", cost=900),
    ]
    assert names(retrieve(rows, budget="medium", top_k=1)) == ["Mid"]


def test_cuisine_filter_matches_any_requested():
    rows = [
        restaurant(name="It", cuisines=("italian",)),
        restaurant(name="Ch", cuisines=("chinese", "thai")),
        restaurant(name="In", cuisines=("north indian",)),
    ]
    assert set(names(retrieve(rows, cuisines=["italian", "thai"], top_k=2))) == {"It", "Ch"}


def test_rating_filter():
    rows = [restaurant(name="Hi", rating=4.5), restaurant(name="Lo", rating=3.5)]
    assert names(retrieve(rows, min_rating=4.0, top_k=1)) == ["Hi"]


def test_all_filters_combined():
    rows = [
        restaurant(name="Match", cuisines=("italian",), rating=4.4, cost=500),
        restaurant(name="WrongCuisine", cuisines=("chinese",), rating=4.4, cost=500),
        restaurant(name="TooCheap", cuisines=("italian",), rating=4.4, cost=200),
        restaurant(name="LowRated", cuisines=("italian",), rating=3.0, cost=500),
        restaurant(name="Elsewhere", locality="BTM", cuisines=("italian",), rating=4.4, cost=500),
    ]
    r = retrieve(rows, budget="medium", cuisines=["italian"], min_rating=4.0, top_k=1)
    assert names(r) == ["Match"] and r.relaxations == []


# --- Relaxation (R-41 … R-48) ---
def test_exactly_top_k_matches_no_relaxation():  # R-41
    rows = [restaurant(cost=500) for _ in range(5)] + [restaurant(cost=200)]
    r = retrieve(rows, budget="medium", top_k=5)
    assert len(r.candidates) == 5 and r.relaxations == []


def test_budget_relaxed_first_low_to_medium():  # R-42
    rows = [
        restaurant(name="Cheap", cost=200),
        restaurant(name="Mid", cost=500),
        restaurant(name="Dear", cost=900),
    ]
    r = retrieve(rows, budget="low", top_k=2)
    assert set(names(r)) == {"Cheap", "Mid"}
    assert r.relaxations == ["Only 1 low-budget match, so medium-budget places are included too."]


def test_high_budget_relaxes_to_medium():  # R-43
    rows = [
        restaurant(name="Dear", cost=900),
        restaurant(name="Mid", cost=500),
        restaurant(name="Cheap", cost=200),
    ]
    r = retrieve(rows, budget="high", top_k=2)
    assert set(names(r)) == {"Dear", "Mid"} and "medium-budget" in r.relaxations[0]


def test_medium_budget_relaxes_to_low_first():  # R-44
    rows = [
        restaurant(name="Mid", cost=500),
        restaurant(name="Cheap", cost=200),
        restaurant(name="Dear", cost=900),
    ]
    r = retrieve(rows, budget="medium", top_k=2)
    assert set(names(r)) == {"Mid", "Cheap"} and "low-budget" in r.relaxations[0]


def test_relaxation_order_budget_then_cuisine_then_rating():  # R-42
    rows = [
        restaurant(name="Exact", cuisines=("italian",), cost=200, rating=4.5),
        restaurant(name="MidItalian", cuisines=("italian",), cost=500, rating=4.5),
        restaurant(name="CheapChinese", cuisines=("chinese",), cost=200, rating=4.5),
        restaurant(name="Rated4.2", cuisines=("chinese",), cost=200, rating=4.2),
        restaurant(name="Rated3", cuisines=("chinese",), cost=200, rating=3.0),
    ]
    r = retrieve(rows, budget="low", cuisines=["italian"], min_rating=4.5, top_k=4)
    assert r.relaxations == [
        "Only 1 low-budget match, so medium-budget places are included too.",
        "Only 2 matches for italian, so other cuisines are included too.",
        "Only 3 matches rated 4.5+, so the minimum rating was lowered to 4.",
    ]
    assert set(names(r)) == {"Exact", "MidItalian", "CheapChinese", "Rated4.2"}


def test_relaxation_stops_as_soon_as_enough():  # R-42
    rows = [restaurant(cuisines=("italian",), cost=c) for c in (200, 500, 500)]
    r = retrieve(rows, budget="low", cuisines=["italian"], min_rating=4.0, top_k=3)
    assert len(r.relaxations) == 1 and len(r.candidates) == 3


def test_steps_with_nothing_to_relax_are_skipped():  # R-45
    rows = [restaurant(rating=4.6), restaurant(rating=4.0)]
    r = retrieve(rows, min_rating=4.5, top_k=2)
    assert len(r.relaxations) == 1 and "rating" in r.relaxations[0] and len(r.candidates) == 2


def test_rating_never_below_zero():  # R-46
    rows = [restaurant(rating=None), restaurant(rating=0.2)]
    r = retrieve(rows, min_rating=0.3, top_k=2)
    assert "lowered to 0." in r.relaxations[0]
    assert len(r.candidates) == 2  # min_rating 0 includes unrated places


def test_no_match_even_after_relaxation():  # R-47
    rows = [restaurant(rating=2.0)]
    r = retrieve(rows, min_rating=4.5, top_k=5)
    assert r.is_empty and r.matched_count == 0 and r.relaxations


def test_location_is_never_relaxed():  # R-48
    rows = [
        restaurant(name="Elsewhere", locality="BTM"),
        restaurant(name="Here", locality="Indiranagar", rating=2.0),
    ]
    r = retrieve(rows, location="Indiranagar", min_rating=4.5, top_k=5)
    assert "Elsewhere" not in names(r)


def test_unknown_location_raises():
    with pytest.raises(InvalidPreferenceError):
        retrieve([restaurant()], location="Delhi")


def test_relaxation_messages_singular_and_none():
    r = retrieve([restaurant(cost=500)], budget="low", top_k=2)
    assert r.relaxations[0].startswith("No low-budget matches")


# --- Pre-scoring, tie-breaks, cap (R-49, R-52 … R-56) ---
def test_cap_applied_after_relaxation():  # R-49
    rows = [restaurant(cost=500, votes=i + 1) for i in range(40)] + [restaurant(cost=200)]
    r = retrieve(rows, max_candidates=10, budget="low", top_k=5)
    assert len(r.candidates) == 10 and r.matched_count == 41


def test_score_uses_rating_and_votes():  # R-54
    rows = [
        restaurant(name="FewVotes", rating=4.9, votes=3),
        restaurant(name="Popular", rating=4.3, votes=3000),
        restaurant(name="Unrated", rating=None, votes=0),
    ]
    assert names(retrieve(rows, top_k=3)) == ["Popular", "FewVotes", "Unrated"]


def test_tie_break_is_stable():  # R-53
    rows = [restaurant(name=n, rating=4.0, votes=100) for n in ("Charlie", "Alpha", "Bravo")]
    assert names(retrieve(rows, top_k=3)) == ["Alpha", "Bravo", "Charlie"]
    assert names(retrieve(list(reversed(rows)), top_k=3)) == ["Alpha", "Bravo", "Charlie"]


def test_multi_cuisine_restaurant_listed_once_and_boosted():  # R-52
    rows = [
        restaurant(name="Both", cuisines=("italian", "chinese"), votes=100),
        restaurant(name="One", cuisines=("italian",), votes=110),
    ]
    r = retrieve(rows, cuisines=["italian", "chinese"], top_k=2)
    assert names(r) == ["Both", "One"]


def test_notes_keyword_boosts_matching_tag():
    rows = [
        restaurant(name="Bar", rest_type="Bar", votes=150),
        restaurant(name="Family", rest_type="Casual Dining", votes=100),
    ]
    assert names(retrieve(rows, top_k=2))[0] == "Bar"
    assert names(retrieve(rows, top_k=2, additional_preferences="family dinner"))[0] == "Family"


def test_notes_without_known_keywords_change_nothing():  # R-55
    rows = [restaurant(name="A", votes=200), restaurant(name="B", votes=100)]
    assert names(retrieve(rows, top_k=2, additional_preferences="something lovely")) == ["A", "B"]


@pytest.mark.parametrize(
    "notes, expected",
    [
        ("quick lunch", [("tag", "quick_service")]),
        ("family dinner, no bars", [("tag", "family_friendly")]),  # R-56
        ("not a bar please", []),
        ("without drinks", []),
        ("date night with cocktails", [("tag", "fine_dining"), ("tag", "bar")]),
        ("home delivery", [("field", "online_order")]),
        ("want to book a table", [("field", "book_table")]),
        (None, []),
        ("", []),
    ],
)
def test_preference_signals(notes, expected):
    assert preference_signals(notes) == expected


def test_field_signal_boosts_delivery():
    rows = [
        restaurant(name="NoDelivery", online_order=False, votes=150),
        restaurant(name="Delivers", online_order=True, votes=100),
    ]
    assert names(retrieve(rows, top_k=2, additional_preferences="delivery"))[0] == "Delivers"


def test_delivery_signal_handles_unknown_online_order():
    rows = [
        restaurant(name="Unknown", online_order=None, votes=150),
        restaurant(name="Yes", online_order=True),
    ]
    assert names(retrieve(rows, top_k=2, additional_preferences="delivery")) == ["Yes", "Unknown"]


# --- Compact candidates ---
def test_compact_shape_is_json_safe():
    rows = [restaurant(name="X", rating=None, cost=None, rest_type=None, online_order=None)]
    c = retrieve(rows, top_k=1).candidates[0]
    assert set(c) == {
        "id",
        "name",
        "locality",
        "cuisines",
        "rating",
        "votes",
        "cost_for_two",
        "rest_type",
        "online_order",
        "book_table",
        "listing_types",
        "popular_dishes",
        "reviews",
    }
    assert c["rating"] is None and c["cost_for_two"] is None and c["rest_type"] is None
    assert len(c["reviews"]) == 1
    json.dumps(c)


def test_candidate_ids_match_candidates():
    r = retrieve([restaurant() for _ in range(3)], top_k=3)
    assert r.candidate_ids == [c["id"] for c in r.candidates]


# --- Real fixture data ---
def test_fixture_typo_corrected(fixture_repo):
    r = Retriever(fixture_repo).retrieve(UserPreferences(location="Koramangla 5th Block"))
    assert r.location_label == "Koramangala 5th Block" and r.notes and r.candidates
    assert {c["locality"] for c in r.candidates} == {"Koramangala 5th Block"}


def test_fixture_query_respects_filters(fixture_repo):
    r = Retriever(fixture_repo).retrieve(
        UserPreferences(location="BTM", budget="medium", min_rating=3.5, top_k=3)
    )
    assert len(r.candidates) >= 3 and not r.relaxations
    for c in r.candidates:
        assert c["locality"] == "BTM" and c["rating"] >= 3.5 and 300 < c["cost_for_two"] <= 600


def test_fixture_candidates_are_sorted_by_score(fixture_repo):
    r = Retriever(fixture_repo).retrieve(UserPreferences(location="HSR", top_k=10))
    scores = [c["rating"] * math.log1p(c["votes"]) if c["rating"] else 0 for c in r.candidates]
    assert scores == sorted(scores, reverse=True)


def test_fixture_frame_untouched_by_retrieval(fixture_repo):
    before = len(fixture_repo)
    Retriever(fixture_repo).retrieve(UserPreferences(location="BTM", budget="low"))
    assert len(fixture_repo) == before


# --- Listing types ---
def test_listing_type_filter():
    rows = [
        restaurant(name="DineOnly", listing_types=("Dine-out",), votes=500),
        restaurant(name="Delivers", listing_types=("Delivery", "Dine-out"), votes=100),
    ]
    result = retrieve(rows, top_k=1, listing_types=["delivery"])
    assert names(result) == ["Delivers"] and result.listing_types == ["Delivery"]
    assert result.relaxations == []


def test_listing_type_relaxed_with_message():
    rows = [
        restaurant(name="Buf", listing_types=("Buffet",)),
        restaurant(name="Other1", listing_types=("Dine-out",)),
        restaurant(name="Other2", listing_types=("Delivery",)),
    ]
    result = retrieve(rows, top_k=3, listing_types=["Buffet"])
    assert len(result.candidates) == 3
    assert result.relaxations == [
        "Only 1 match listed under Buffet, so places with other listing types are included too."
    ]


def test_relaxation_order_budget_cuisine_listing_rating():
    rows = [restaurant(name=f"X{i}", cost=500, rating=3.8) for i in range(3)]
    # Thai and Buffet exist in the data, just not in this location.
    rows.append(restaurant(locality="BTM", cuisines=("thai",), listing_types=("Buffet",)))
    result = retrieve(
        rows, top_k=5, budget="low", cuisines=["thai"], listing_types=["Buffet"], min_rating=4.0
    )
    expected = ["-budget", "other cuisines", "other listing types", "minimum rating"]
    assert len(result.relaxations) == 4
    for message, phrase in zip(result.relaxations, expected, strict=True):
        assert phrase in message
    assert len(result.candidates) == 3


def test_listing_type_kept_when_cuisine_relaxation_is_enough():
    rows = [
        restaurant(name="DelThai", cuisines=("thai",), listing_types=("Delivery",)),
        restaurant(name="DelIndian", listing_types=("Delivery",)),
        restaurant(name="DineIndian", listing_types=("Dine-out",), votes=900),
    ]
    result = retrieve(rows, top_k=2, cuisines=["thai"], listing_types=["Delivery"])
    assert set(names(result)) == {"DelThai", "DelIndian"}
    assert not any("listing" in r for r in result.relaxations)


def test_compact_includes_listing_types():
    rows = [restaurant(name="X", listing_types=("Delivery", "Buffet"))]
    assert retrieve(rows, top_k=1).candidates[0]["listing_types"] == ["Delivery", "Buffet"]
