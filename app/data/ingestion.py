"""Turn the raw Zomato CSV into clean, deduplicated restaurant records.

This module holds the pipeline logic (docs/architecture.md §3.4) so it can be
tested without files or network. `scripts/ingest.py` is the command-line wrapper
that loads the source and writes the outputs.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import ValidationError

from app.data import cleaning as c
from app.models import Restaurant

COL_NAME = "name"
COL_ADDRESS = "address"
COL_LOCATION = "location"
COL_CITY = "listed_in(city)"
COL_TYPE = "listed_in(type)"
COL_RATE = "rate"
COL_VOTES = "votes"
COL_CUISINES = "cuisines"
COL_COST = "approx_cost(for two people)"
COL_REST_TYPE = "rest_type"
COL_ONLINE = "online_order"
COL_BOOK = "book_table"
COL_DISHES = "dish_liked"
COL_REVIEWS = "reviews_list"
COL_URL = "url"

# Without these the pipeline cannot produce useful records (edgecase D-03, D-04).
REQUIRED_COLUMNS = (
    COL_NAME,
    COL_ADDRESS,
    COL_LOCATION,
    COL_CITY,
    COL_RATE,
    COL_VOTES,
    COL_CUISINES,
    COL_COST,
    COL_REST_TYPE,
)
# Used when present; filled with empty values when missing.
OPTIONAL_COLUMNS = (COL_TYPE, COL_ONLINE, COL_BOOK, COL_DISHES, COL_REVIEWS, COL_URL)
# A required column that is entirely empty means the source is broken.
MUST_HAVE_VALUES = (COL_NAME, COL_LOCATION, COL_RATE, COL_CUISINES, COL_COST)


class IngestError(RuntimeError):
    """The source data cannot be turned into a usable dataset."""


@dataclass
class IngestReport:
    rows_in: int = 0
    rows_after_row_checks: int = 0
    duplicate_rows_merged: int = 0
    restaurants_out: int = 0
    dropped: Counter[str] = field(default_factory=Counter)
    conflicting_duplicates: dict[str, int] = field(default_factory=dict)
    names_fixed_encoding: int = 0
    location_spellings_merged: int = 0
    missing_values: dict[str, int] = field(default_factory=dict)
    budget_tiers: dict[str, int] = field(default_factory=dict)
    cost_outliers: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "rows_in": self.rows_in,
            "rows_after_row_checks": self.rows_after_row_checks,
            "duplicate_rows_merged": self.duplicate_rows_merged,
            "restaurants_out": self.restaurants_out,
            "dropped": dict(sorted(self.dropped.items())),
            "conflicting_duplicates": self.conflicting_duplicates,
            "names_fixed_encoding": self.names_fixed_encoding,
            "location_spellings_merged": self.location_spellings_merged,
            "missing_values": self.missing_values,
            "budget_tiers": self.budget_tiers,
            "cost_outliers": self.cost_outliers,
        }


def check_columns(raw: pd.DataFrame) -> None:
    missing = [col for col in REQUIRED_COLUMNS if col not in raw.columns]
    if missing:
        raise IngestError(f"Source is missing required columns: {missing}")
    empty = [col for col in MUST_HAVE_VALUES if raw[col].map(c.is_missing).all()]
    if empty:
        raise IngestError(f"Required columns have no values at all: {empty}")


def build_restaurants(
    raw: pd.DataFrame, thresholds: tuple[int, int]
) -> tuple[pd.DataFrame, IngestReport]:
    """Run select → clean → dedupe → derive → validate. Returns rows sorted by ID."""
    check_columns(raw)
    report = IngestReport(rows_in=len(raw))
    df = raw.copy()
    for col in OPTIONAL_COLUMNS:
        if col not in df.columns:
            df[col] = None

    # --- Row-level cleaning needed for identity (name, address, location) ---
    raw_names = df[COL_NAME]
    df["_name"] = raw_names.map(c.clean_text)
    report.names_fixed_encoding = int(
        sum(
            1
            for raw_name in raw_names.dropna().unique()
            if isinstance(raw_name, str) and c.fix_mojibake(raw_name) != raw_name
        )
    )
    df["_address"] = df[COL_ADDRESS].map(c.clean_text)
    df["_city"] = df[COL_CITY].map(c.clean_text)
    df["_locality"] = df[COL_LOCATION].map(c.clean_text).fillna(df["_city"])

    no_name = df["_name"].isna()
    report.dropped["missing_name"] += int(no_name.sum())
    no_location = ~no_name & df["_locality"].isna()
    report.dropped["missing_location"] += int(no_location.sum())
    df = df[~no_name & ~no_location].copy()
    report.rows_after_row_checks = len(df)

    # Same place, different capitalisation -> one spelling (edgecase D-29).
    spellings = c.most_common_spelling(list(df["_locality"].dropna()) + list(df["_city"].dropna()))
    report.location_spellings_merged = sum(1 for k, v in spellings.items() if k != v)
    df["_locality"] = df["_locality"].map(spellings)
    df["_city"] = df["_city"].map(lambda v: spellings.get(v, v) if isinstance(v, str) else v)

    df["_votes"] = df[COL_VOTES].map(c.parse_votes)
    df["restaurant_id"] = [
        c.make_restaurant_id(n, a) for n, a in zip(df["_name"], df["_address"], strict=True)
    ]

    # --- Dedupe: one row per restaurant, the one with the most votes (D-40, D-43) ---
    df["_rate"] = df[COL_RATE].map(c.parse_rating)
    df["_cost"] = df[COL_COST].map(c.parse_cost)
    grouped = df.groupby("restaurant_id")
    report.conflicting_duplicates = {
        "rating": int((grouped["_rate"].nunique() > 1).sum()),
        "cost": int((grouped["_cost"].nunique() > 1).sum()),
        "votes": int((grouped["_votes"].nunique() > 1).sum()),
    }
    areas = grouped["_city"].agg(_sorted_unique)
    listing_types = grouped[COL_TYPE].agg(lambda s: _sorted_unique(s.map(c.clean_text)))

    url_key = df[COL_URL].fillna("").astype(str)
    best = (
        df.assign(_url_key=url_key)
        .sort_values(["restaurant_id", "_votes", "_url_key"], ascending=[True, False, True])
        .drop_duplicates("restaurant_id", keep="first")
    )
    report.duplicate_rows_merged = len(df) - len(best)

    # --- Derive fields and validate each restaurant ---
    records: list[dict[str, Any]] = []
    for values in best.to_dict("records"):
        record = _to_record(values, thresholds, areas, listing_types)
        try:
            records.append(Restaurant(**record).model_dump())
        except ValidationError as exc:
            report.dropped[f"invalid:{exc.errors()[0]['loc'][0]}"] += 1

    if not records:
        raise IngestError("Every row was dropped; refusing to write an empty dataset.")

    out = pd.DataFrame.from_records(records).sort_values("restaurant_id").reset_index(drop=True)
    out["cost_for_two"] = out["cost_for_two"].astype("Int64")  # nullable int, not float
    report.restaurants_out = len(out)
    report.budget_tiers = {
        str(k): int(v) for k, v in out["budget_tier"].fillna("unknown").value_counts().items()
    }
    report.missing_values = {
        "rating": int(out["rating"].isna().sum()),
        "cost_for_two": int(out["cost_for_two"].isna().sum()),
        "cuisines": int((out["cuisines"].map(len) == 0).sum()),
    }
    costs = out["cost_for_two"].dropna()
    if len(costs):
        report.cost_outliers = int((costs > costs.quantile(0.99)).sum())
    return out, report


def _strip_query(url: str | None) -> str | None:
    """Zomato URLs carry a long tracking '?context=…' parameter; drop it."""
    return url.split("?", 1)[0] if url else url


def _sorted_unique(values: pd.Series) -> list[str]:
    return sorted({v for v in values if isinstance(v, str) and v})


def _to_record(
    values: dict[str, Any],
    thresholds: tuple[int, int],
    areas: pd.Series,
    listing_types: pd.Series,
) -> dict[str, Any]:
    rid = values["restaurant_id"]
    cost = values["_cost"]
    rating = values["_rate"]
    return {
        "restaurant_id": rid,
        "name": values["_name"],
        "address": values["_address"],
        "locality": values["_locality"],
        "areas": areas.get(rid, []),
        "cuisines": c.split_cuisines(values[COL_CUISINES]),
        "cuisines_display": ", ".join(c.split_list(values[COL_CUISINES])) or None,
        # pandas turns None into NaN in numeric columns; the model wants None.
        "rating": None if pd.isna(rating) else float(rating),
        "votes": values["_votes"],
        "cost_for_two": None if pd.isna(cost) else int(cost),
        "budget_tier": c.budget_tier(None if pd.isna(cost) else int(cost), thresholds),
        "rest_type": ", ".join(c.split_list(values[COL_REST_TYPE])) or None,
        "tags": c.derive_tags(values[COL_REST_TYPE]),
        "online_order": c.yes_no_to_bool(values[COL_ONLINE]),
        "book_table": c.yes_no_to_bool(values[COL_BOOK]),
        "popular_dishes": c.split_list(values[COL_DISHES]),
        "listing_types": listing_types.get(rid, []),
        "review_snippets": c.parse_reviews(values[COL_REVIEWS]),
        "url": _strip_query(c.clean_text(values[COL_URL])),
    }


def build_meta(restaurants: pd.DataFrame, thresholds: tuple[int, int]) -> dict[str, Any]:
    """Distinct locations, areas, cuisines, listing types and restaurant types, with counts."""

    def counts(values: Any) -> list[dict[str, Any]]:
        counter = Counter(values)
        return [{"name": k, "count": v} for k, v in sorted(counter.items())]

    return {
        "restaurant_count": int(len(restaurants)),
        "budget_thresholds": {"low_max": thresholds[0], "medium_max": thresholds[1]},
        "locations": counts(restaurants["locality"]),
        "areas": counts(a for areas in restaurants["areas"] for a in areas),
        "cuisines": counts(cu for cuisines in restaurants["cuisines"] for cu in cuisines),
        "listing_types": counts(t for types in restaurants["listing_types"] for t in types),
        "rest_types": counts(
            t.strip() for rt in restaurants["rest_type"].dropna() for t in rt.split(",")
        ),
        "tags": counts(t for tags in restaurants["tags"] for t in tags),
    }


def write_outputs(
    restaurants: pd.DataFrame, meta: dict[str, Any], data_path: Path, meta_path: Path
) -> None:
    """Write both files atomically, so an interrupted run never leaves half a file (D-06)."""
    data_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp_data = tempfile.mkstemp(dir=data_path.parent, suffix=".parquet.tmp")
    os.close(fd)
    fd, tmp_meta = tempfile.mkstemp(dir=meta_path.parent, suffix=".json.tmp")
    os.close(fd)
    try:
        restaurants.to_parquet(tmp_data, index=False)
        with open(tmp_meta, "w", encoding="utf-8") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp_data, data_path)
        os.replace(tmp_meta, meta_path)
    finally:
        for tmp in (tmp_data, tmp_meta):
            if os.path.exists(tmp):
                os.remove(tmp)
