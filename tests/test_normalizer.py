"""Location and cuisine matching. IDs refer to docs/edgecase.md."""

import pytest

from app.models import UserPreferences
from app.services.normalizer import InvalidPreferenceError, Normalizer
from tests.conftest import make_repo, restaurant

LOCALITIES = [
    "BTM",
    "Indiranagar",
    "HSR",
    "Koramangala",
    "Koramangala 1st Block",
    "Koramangala 5th Block",
    "Whitefield",
    "ITPL Main Road, Whitefield",
    "JP Nagar",
]


@pytest.fixture(scope="module")
def normalizer():
    rows = [
        restaurant(locality=loc, cuisines=("chinese", "italian", "north indian"))
        for loc in LOCALITIES
    ]
    rows += [restaurant(locality="BTM", cuisines=("south indian",)) for _ in range(3)]
    return Normalizer(make_repo(rows))


def norm(normalizer, **kwargs):
    return normalizer.normalize(UserPreferences(**kwargs))


@pytest.mark.parametrize("typed", ["Indiranagar", "  INDIRANAGAR ", "indiranagar"])
def test_exact_location_any_case_has_no_note(normalizer, typed):  # R-14
    q = norm(normalizer, location=typed)
    assert q.localities == ["Indiranagar"] and q.location_label == "Indiranagar" and q.notes == []


@pytest.mark.parametrize(
    "typed, expected",
    [("Indranagar", "Indiranagar"), ("Koramangla 5th Block", "Koramangala 5th Block")],
)
def test_location_typo_corrected_with_note(normalizer, typed, expected):  # R-11
    q = norm(normalizer, location=typed)
    assert q.localities == [expected]
    assert any(expected in n and typed in n for n in q.notes)


def test_neighbourhood_covers_its_blocks(normalizer):  # R-13
    q = norm(normalizer, location="Koramangala")
    assert q.localities == ["Koramangala", "Koramangala 1st Block", "Koramangala 5th Block"]
    assert any("Searching all of Koramangala" in n for n in q.notes)


def test_neighbourhood_with_comma_suffix(normalizer):  # R-13
    q = norm(normalizer, location="whitefield")
    assert q.localities == ["Whitefield", "ITPL Main Road, Whitefield"]


def test_specific_block_is_not_expanded(normalizer):
    assert norm(normalizer, location="Koramangala 5th Block").localities == [
        "Koramangala 5th Block"
    ]


def test_typo_of_neighbourhood_expands_too(normalizer):  # R-11 + R-13
    q = norm(normalizer, location="Koramangla")
    assert q.localities[0] == "Koramangala" and len(q.localities) == 3


def test_unknown_location_raises_with_popular_suggestions(normalizer):  # R-12
    with pytest.raises(InvalidPreferenceError) as exc:
        norm(normalizer, location="Delhi")
    err = exc.value
    assert err.field == "location" and "Bangalore" in err.message
    assert err.suggestions[0] == "BTM"  # most restaurants in this dataset
    assert len(err.suggestions) == 3


def test_unknown_but_similar_location_suggests_similar(normalizer):  # R-12
    with pytest.raises(InvalidPreferenceError) as exc:
        norm(normalizer, location="JP Nagar 9th Phase Extension")
    assert "JP Nagar" in exc.value.suggestions


def test_cuisines_exact_and_case(normalizer):
    assert norm(normalizer, location="BTM", cuisines=["Chinese", "ITALIAN"]).cuisines == [
        "chinese",
        "italian",
    ]


def test_cuisine_typo_corrected(normalizer):  # R-18
    q = norm(normalizer, location="BTM", cuisines=["chineese"])
    assert q.cuisines == ["chinese"] and any("chinese" in n for n in q.notes)


def test_unknown_cuisine_among_known_is_dropped_with_note(normalizer):  # R-19
    q = norm(normalizer, location="BTM", cuisines=["chinese", "martian"])
    assert q.cuisines == ["chinese"] and any("martian" in n for n in q.notes)


def test_all_unknown_cuisines_raise(normalizer):  # R-20
    with pytest.raises(InvalidPreferenceError) as exc:
        norm(normalizer, location="BTM", cuisines=["martian", "xyzzy"])
    assert exc.value.field == "cuisines" and exc.value.suggestions


def test_typo_and_correct_spelling_collapse(normalizer):
    assert norm(normalizer, location="BTM", cuisines=["chinese", "chineese"]).cuisines == [
        "chinese"
    ]


def test_no_cuisines_means_no_filter(normalizer):  # R-17
    assert norm(normalizer, location="BTM").cuisines == []


# --- Listing types ---
@pytest.fixture(scope="module")
def listing_normalizer():
    types = ("Delivery", "Dine-out", "Buffet", "Drinks & nightlife", "Pubs and bars")
    return Normalizer(make_repo([restaurant(locality="BTM", listing_types=(t,)) for t in types]))


def norm_listing(n, listing_types):
    return n.normalize(UserPreferences(location="BTM", listing_types=listing_types))


@pytest.mark.parametrize(
    "typed, expected",
    [
        ("delivery", "Delivery"),
        ("DINE OUT", "Dine-out"),
        ("Pubs and Bars", "Pubs and bars"),
        ("drinks and nightlife", "Drinks & nightlife"),  # "and" vs "&": typo-matched
    ],
)
def test_listing_type_any_case_or_punctuation(listing_normalizer, typed, expected):
    q = norm_listing(listing_normalizer, [typed])
    assert q.listing_types == [expected]


def test_listing_type_typo_corrected_with_note(listing_normalizer):
    q = norm_listing(listing_normalizer, ["dineout"])
    assert q.listing_types == ["Dine-out"] and any("dineout" in n for n in q.notes)


def test_unknown_listing_type_among_known_dropped_with_note(listing_normalizer):
    q = norm_listing(listing_normalizer, ["Delivery", "Takeaway counter"])
    assert q.listing_types == ["Delivery"] and any("Takeaway counter" in n for n in q.notes)


def test_all_unknown_listing_types_raise_with_every_choice(listing_normalizer):
    with pytest.raises(InvalidPreferenceError) as err:
        norm_listing(listing_normalizer, ["Rooftop"])
    assert err.value.field == "listing_types"
    assert set(err.value.suggestions) == {
        "Delivery",
        "Dine-out",
        "Buffet",
        "Drinks & nightlife",
        "Pubs and bars",
    }
    assert "Rooftop" in err.value.message


def test_no_listing_types_means_no_filter(listing_normalizer):
    assert norm_listing(listing_normalizer, []).listing_types == []
