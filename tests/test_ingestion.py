"""Tests for the ingestion pipeline on small, hand-made raw data. IDs refer to docs/edgecase.md."""

import json

import pandas as pd
import pytest

from app.data.ingestion import (
    IngestError,
    build_meta,
    build_restaurants,
    write_outputs,
)
from app.models import Restaurant

THRESHOLDS = (300, 600)


def raw_row(**overrides):
    row = {
        "url": "https://www.zomato.com/bangalore/place?context=abc",
        "address": "1 MG Road, Bangalore",
        "name": "Place",
        "online_order": "Yes",
        "book_table": "No",
        "rate": "4.1/5",
        "votes": "100",
        "phone": "080 1234",
        "location": "MG Road",
        "rest_type": "Casual Dining",
        "dish_liked": "Pasta, Pizza",
        "cuisines": "Italian, Pizza",
        "approx_cost(for two people)": "500",
        "reviews_list": "[('Rated 4.0', 'RATED\\n  Lovely.')]",
        "menu_item": "[]",
        "listed_in(type)": "Dine-out",
        "listed_in(city)": "MG Road",
    }
    row.update(overrides)
    return row


def build(rows):
    return build_restaurants(pd.DataFrame(rows), THRESHOLDS)


def test_single_row_becomes_valid_restaurant():
    out, report = build([raw_row()])
    assert len(out) == 1 and report.restaurants_out == 1
    r = out.iloc[0]
    assert r["name"] == "Place"
    assert r["cuisines"] == ["italian", "pizza"]
    assert r["cuisines_display"] == "Italian, Pizza"
    assert r["rating"] == 4.1 and r["cost_for_two"] == 500 and r["budget_tier"] == "medium"
    assert r["tags"] == ["family_friendly"]
    assert r["review_snippets"] == ["Lovely."]
    assert r["url"] == "https://www.zomato.com/bangalore/place"
    record = {k: (list(v) if isinstance(v, list) else v) for k, v in r.to_dict().items()}
    Restaurant(**record)


def test_duplicates_merged_keeping_most_votes():  # D-40, D-43
    rows = [
        raw_row(
            votes="10", rate="3.5/5", **{"listed_in(type)": "Delivery", "listed_in(city)": "BTM"}
        ),
        raw_row(
            votes="99",
            rate="4.0/5",
            **{"listed_in(type)": "Dine-out", "listed_in(city)": "MG Road"},
        ),
        raw_row(
            votes="50",
            rate="3.8/5",
            **{"listed_in(type)": "Delivery", "listed_in(city)": "MG Road"},
        ),
    ]
    out, report = build(rows)
    assert len(out) == 1
    r = out.iloc[0]
    assert r["votes"] == 99 and r["rating"] == 4.0
    assert r["listing_types"] == ["Delivery", "Dine-out"]
    assert r["areas"] == ["BTM", "MG Road"]
    assert report.duplicate_rows_merged == 2
    assert report.conflicting_duplicates["rating"] == 1


def test_branches_with_different_addresses_stay_separate():  # D-41
    out, _ = build([raw_row(address="1 MG Road"), raw_row(address="5 Indiranagar")])
    assert len(out) == 2 and out["restaurant_id"].nunique() == 2


def test_tiny_address_differences_are_merged():  # D-42
    out, _ = build(
        [raw_row(address="93/1, St. Marks Road"), raw_row(address="93/1 St Marks  Road")]
    )
    assert len(out) == 1


def test_missing_name_dropped():  # D-27
    out, report = build([raw_row(), raw_row(name="  ", address="other")])
    assert len(out) == 1 and report.dropped["missing_name"] == 1


def test_missing_location_falls_back_to_city():  # D-28
    out, _ = build(
        [raw_row(), raw_row(name="B", location=None, **{"listed_in(city)": "Indiranagar"})]
    )
    assert out.set_index("name").loc["B", "locality"] == "Indiranagar"


def test_missing_location_and_city_dropped():  # D-28
    out, report = build([raw_row(), raw_row(name="X", location=None, **{"listed_in(city)": None})])
    assert len(out) == 1 and report.dropped["missing_location"] == 1


def test_location_case_variants_merged():  # D-29
    rows = [raw_row(name=f"P{i}", location="Koramangala 5th Block") for i in range(2)]
    rows.append(raw_row(name="P9", location="Koramangala 5Th Block"))
    out, _ = build(rows)
    assert set(out["locality"]) == {"Koramangala 5th Block"}


def test_unrated_and_uncosted_rows_kept_with_nulls():  # D-12, D-18
    out, report = build(
        [raw_row(), raw_row(name="B", rate="NEW", **{"approx_cost(for two people)": ""})]
    )
    r = out.set_index("name").loc["B"]
    assert pd.isna(r["rating"]) and pd.isna(r["cost_for_two"]) and pd.isna(r["budget_tier"])
    assert report.missing_values == {"rating": 1, "cost_for_two": 1, "cuisines": 0}


def test_cost_column_is_nullable_integer():
    out, _ = build([raw_row(), raw_row(name="B", **{"approx_cost(for two people)": "-"})])
    assert str(out["cost_for_two"].dtype) == "Int64"


def test_mojibake_name_fixed():  # D-26
    broken = "Caf" + "Ã\x83Â\x83Ã\x82Â\x83Ã\x83Â\x82Ã\x82Â\x83Ã\x83Â\x83Ã\x82Â\x82Ã\x83Â\x82Ã\x82Â©"
    out, report = build([raw_row(name=broken)])
    assert out.iloc[0]["name"] == "Café" and report.names_fixed_encoding == 1


def test_missing_required_column_raises():  # D-03
    df = pd.DataFrame([raw_row()]).drop(columns=["cuisines"])
    with pytest.raises(IngestError, match="cuisines"):
        build_restaurants(df, THRESHOLDS)


def test_optional_columns_may_be_missing():  # D-03
    df = pd.DataFrame([raw_row()]).drop(columns=["reviews_list", "dish_liked", "url"])
    out, _ = build_restaurants(df, THRESHOLDS)
    assert out.iloc[0]["review_snippets"] == [] and out.iloc[0]["url"] is None


def test_required_column_entirely_empty_raises():  # D-04
    with pytest.raises(IngestError, match="rate"):
        build([raw_row(rate=None), raw_row(name="B", rate="")])


def test_all_rows_dropped_raises():  # D-48
    with pytest.raises(IngestError):
        build([raw_row(name=None), raw_row(name="")])


def test_output_is_deterministic():  # D-07
    rows = [raw_row(name=n, votes=str(v)) for n, v in [("B", 5), ("A", 9), ("C", 1)]]
    out1, _ = build(rows)
    out2, _ = build(list(reversed(rows)))
    pd.testing.assert_frame_equal(out1, out2)
    assert list(out1["restaurant_id"]) == sorted(out1["restaurant_id"])


def test_meta_counts():
    out, _ = build([raw_row(name="A"), raw_row(name="B", cuisines="Chinese", location="BTM")])
    meta = build_meta(out, THRESHOLDS)
    assert meta["restaurant_count"] == 2
    assert {"name": "BTM", "count": 1} in meta["locations"]
    assert {"name": "italian", "count": 1} in meta["cuisines"]
    assert meta["budget_thresholds"] == {"low_max": 300, "medium_max": 600}


def test_write_outputs_round_trip(tmp_path):
    out, _ = build([raw_row()])
    meta = build_meta(out, THRESHOLDS)
    data_path, meta_path = tmp_path / "r.parquet", tmp_path / "m.json"
    write_outputs(out, meta, data_path, meta_path)
    back = pd.read_parquet(data_path)
    assert back.iloc[0]["restaurant_id"] == out.iloc[0]["restaurant_id"]
    assert json.loads(meta_path.read_text())["restaurant_count"] == 1
    assert sorted(p.name for p in tmp_path.iterdir()) == ["m.json", "r.parquet"]  # no temp files


def test_write_outputs_failure_keeps_old_file(tmp_path, monkeypatch):  # D-06
    data_path, meta_path = tmp_path / "r.parquet", tmp_path / "m.json"
    data_path.write_bytes(b"old")
    out, _ = build([raw_row()])

    def boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(pd.DataFrame, "to_parquet", boom)
    with pytest.raises(OSError):
        write_outputs(out, build_meta(out, THRESHOLDS), data_path, meta_path)
    assert data_path.read_bytes() == b"old"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["r.parquet"]


def test_fixture_rows_are_valid_restaurants():
    from pathlib import Path

    path = Path(__file__).parent / "fixtures" / "sample_restaurants.parquet"
    df = pd.read_parquet(path)
    assert 30 <= len(df) <= 50 and df["restaurant_id"].is_unique
    for rec in df.to_dict("records"):
        clean = {
            k: (list(v) if hasattr(v, "tolist") else (None if pd.isna(v) else v))
            if not isinstance(v, list | str)
            else v
            for k, v in rec.items()
        }
        Restaurant(**clean)


def test_meta_counts_listing_types():
    from app.data.ingestion import build_meta
    from tests.conftest import frame, restaurant

    rows = [
        restaurant(listing_types=("Delivery", "Dine-out")),
        restaurant(listing_types=("Delivery",)),
    ]
    meta = build_meta(frame(rows), (300, 600))
    assert meta["listing_types"] == [
        {"name": "Delivery", "count": 2},
        {"name": "Dine-out", "count": 1},
    ]
