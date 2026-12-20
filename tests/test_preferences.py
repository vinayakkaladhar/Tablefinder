"""UserPreferences validation. IDs refer to docs/edgecase.md."""

import pytest
from pydantic import ValidationError

from app.models import UserPreferences


def test_minimal_preferences_defaults():
    p = UserPreferences(location="BTM")
    assert p.budget is None and p.cuisines == [] and p.min_rating == 0
    assert p.additional_preferences is None and p.top_k == 5


@pytest.mark.parametrize("location", ["", "   "])
def test_location_required(location):  # R-10
    with pytest.raises(ValidationError):
        UserPreferences(location=location)


def test_location_is_trimmed():  # R-14
    assert UserPreferences(location="  Indiranagar ").location == "Indiranagar"


@pytest.mark.parametrize(
    "raw, expected", [("LOW", "low"), (" Medium ", "medium"), ("", None), (None, None)]
)
def test_budget_normalized(raw, expected):  # R-15, R-16
    assert UserPreferences(location="BTM", budget=raw).budget == expected


def test_budget_invalid():  # R-16
    with pytest.raises(ValidationError):
        UserPreferences(location="BTM", budget="cheap")


def test_cuisines_cleaned_and_deduplicated():  # R-21
    p = UserPreferences(location="BTM", cuisines=["Italian", " italian ", "", "North  Indian"])
    assert p.cuisines == ["italian", "north indian"]


def test_cuisines_accepts_comma_string():
    assert UserPreferences(location="BTM", cuisines="Italian, Chinese").cuisines == [
        "italian",
        "chinese",
    ]


def test_too_many_cuisines():  # R-21
    with pytest.raises(ValidationError):
        UserPreferences(location="BTM", cuisines=[f"c{i}" for i in range(11)])


@pytest.mark.parametrize("rating", [-0.1, 5.1, "high"])
def test_min_rating_out_of_range(rating):  # R-22
    with pytest.raises(ValidationError):
        UserPreferences(location="BTM", min_rating=rating)


@pytest.mark.parametrize("rating", [0, 4.37, 5.0])
def test_min_rating_valid(rating):  # R-23, R-24, R-25
    assert UserPreferences(location="BTM", min_rating=rating).min_rating == rating


@pytest.mark.parametrize("notes", ["", "   "])
def test_blank_notes_become_none(notes):  # R-26
    assert (
        UserPreferences(location="BTM", additional_preferences=notes).additional_preferences is None
    )


def test_notes_too_long():  # R-27
    with pytest.raises(ValidationError):
        UserPreferences(location="BTM", additional_preferences="x" * 301)


def test_notes_with_emoji_and_other_scripts():  # R-28
    p = UserPreferences(location="BTM", additional_preferences="kids 👶, ಊಟ, खाना")
    assert p.additional_preferences == "kids 👶, ಊಟ, खाना"


@pytest.mark.parametrize("top_k", [0, 11])
def test_top_k_out_of_range(top_k):  # R-30
    with pytest.raises(ValidationError):
        UserPreferences(location="BTM", top_k=top_k)


def test_unknown_fields_rejected():  # R-31
    with pytest.raises(ValidationError, match="cuisine"):
        UserPreferences(location="BTM", cuisine=["italian"])


# --- Listing types ---
def test_listing_types_default_empty():
    assert UserPreferences(location="BTM").listing_types == []


def test_listing_types_cleaned_and_deduplicated():
    prefs = UserPreferences(
        location="BTM", listing_types=["  Delivery ", "Delivery", "", "Dine-out"]
    )
    assert prefs.listing_types == ["Delivery", "Dine-out"]


def test_listing_types_accepts_comma_string():
    assert UserPreferences(location="BTM", listing_types="Delivery, Buffet").listing_types == [
        "Delivery",
        "Buffet",
    ]


def test_too_many_listing_types():
    with pytest.raises(ValidationError):
        UserPreferences(location="BTM", listing_types=[f"t{i}" for i in range(11)])
