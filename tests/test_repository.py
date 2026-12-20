"""RestaurantRepository. IDs refer to docs/edgecase.md."""

import json

import pandas as pd
import pytest

from app.data.repository import (
    DataNotLoadedError,
    FilterCriteria,
    RestaurantRepository,
)
from tests.conftest import FIXTURE, frame, make_repo, restaurant


def test_load_missing_file(tmp_path):  # R-01
    with pytest.raises(DataNotLoadedError, match="ingest"):
        RestaurantRepository.load(tmp_path / "nope.parquet")


def test_load_corrupt_file(tmp_path):  # R-02
    bad = tmp_path / "bad.parquet"
    bad.write_bytes(b"not parquet")
    with pytest.raises(DataNotLoadedError, match="Could not read"):
        RestaurantRepository.load(bad)


def test_old_schema_rejected():  # R-02
    with pytest.raises(DataNotLoadedError, match="schema"):
        RestaurantRepository(frame([restaurant()]).drop(columns=["tags"]))


def test_load_fixture_with_meta(tmp_path):
    df = pd.read_parquet(FIXTURE)
    meta_path = tmp_path / "meta.json"
    meta_path.write_text(
        json.dumps(
            {"restaurant_count": len(df), "budget_thresholds": {"low_max": 1, "medium_max": 2}}
        )
    )
    repo = RestaurantRepository.load(FIXTURE, meta_path)
    assert len(repo) == len(df) and repo.budget_thresholds == (1, 2)


def test_meta_out_of_sync_is_rebuilt(tmp_path, caplog):  # R-03
    meta_path = tmp_path / "meta.json"
    meta_path.write_text(json.dumps({"restaurant_count": 1}))
    repo = RestaurantRepository.load(FIXTURE, meta_path)
    assert repo.meta["restaurant_count"] == len(repo)
    assert "out of sync" in caplog.text


def test_missing_or_unreadable_meta_is_rebuilt(tmp_path):  # R-03
    meta_path = tmp_path / "meta.json"
    meta_path.write_text("{not json")
    repo = RestaurantRepository.load(FIXTURE, meta_path)
    assert repo.meta["restaurant_count"] == len(repo)
    assert RestaurantRepository.load(FIXTURE, tmp_path / "absent.json").meta["locations"]


def test_locations_and_cuisines_sorted_unique():
    repo = make_repo(
        [
            restaurant(locality="BTM", cuisines=("chinese", "thai")),
            restaurant(locality="Indiranagar", cuisines=("chinese",)),
            restaurant(locality="BTM", cuisines=("italian",)),
        ]
    )
    assert repo.locations() == ["BTM", "Indiranagar"]
    assert repo.cuisines() == ["chinese", "italian", "thai"]


def test_get_by_ids_order_unknown_and_duplicates():  # R-04, R-05
    a, b = restaurant(name="A"), restaurant(name="B")
    repo = make_repo([a, b])
    got = repo.get_by_ids(
        [b["restaurant_id"], "r_000000000000", a["restaurant_id"], b["restaurant_id"]]
    )
    assert [r.name for r in got] == ["B", "A"]
    assert repo.get_by_ids([]) == []


def test_get_by_ids_returns_valid_models_with_nulls():
    row = restaurant(name="NoRating", rating=None, cost=None)
    got = make_repo([row]).get_by_ids([row["restaurant_id"]])[0]
    assert got.rating is None and got.cost_for_two is None and got.budget_tier is None
    assert got.cuisines == ["north indian"]


def test_get_by_ids_on_real_fixture(fixture_repo):
    ids = list(pd.read_parquet(FIXTURE)["restaurant_id"])
    assert len(fixture_repo.get_by_ids(ids)) == len(ids)


def test_filter_rating_excludes_unrated():  # R-50
    repo = make_repo([restaurant(name="Good", rating=4.5), restaurant(name="New", rating=None)])
    loc = frozenset({"Indiranagar"})
    assert set(repo.filter(FilterCriteria(loc, min_rating=4.0))["name"]) == {"Good"}
    assert set(repo.filter(FilterCriteria(loc, min_rating=0))["name"]) == {"Good", "New"}


def test_filter_budget_excludes_unknown_cost():  # R-51
    repo = make_repo([restaurant(name="Cheap", cost=200), restaurant(name="Unknown", cost=None)])
    got = repo.filter(FilterCriteria(frozenset({"Indiranagar"}), budget_tiers=frozenset({"low"})))
    assert set(got["name"]) == {"Cheap"}


def test_area_fallback_when_no_locality_matches():
    repo = make_repo([restaurant(name="Listed", locality="Domlur", areas=("Indiranagar",))])
    assert set(repo.in_locations(["Indiranagar"])["name"]) == {"Listed"}
    assert repo.in_locations(["Nowhere"]).empty


# --- Listing types ---
def test_listing_types_sorted_unique():
    repo = make_repo(
        [restaurant(listing_types=("Dine-out", "Delivery")), restaurant(listing_types=("Buffet",))]
    )
    assert repo.listing_types() == ["Buffet", "Delivery", "Dine-out"]
    assert {e["name"] for e in repo.meta["listing_types"]} == {"Buffet", "Delivery", "Dine-out"}


def test_filter_listing_types_matches_any():
    rows = [
        restaurant(name="Both", listing_types=("Delivery", "Dine-out")),
        restaurant(name="Del", listing_types=("Delivery",)),
        restaurant(name="Buf", listing_types=("Buffet",)),
    ]
    repo = make_repo(rows)
    found = repo.filter(
        FilterCriteria(localities=frozenset({"Indiranagar"}), listing_types=frozenset({"Delivery"}))
    )
    assert sorted(found["name"]) == ["Both", "Del"]


def test_meta_without_listing_types_is_rebuilt(caplog):
    rows = [restaurant(listing_types=("Buffet",))]
    old_meta = {"restaurant_count": 1, "locations": [], "cuisines": []}
    repo = RestaurantRepository(frame(rows), old_meta)
    assert repo.meta["listing_types"] == [{"name": "Buffet", "count": 1}]
    assert "out of sync" in caplog.text
