"""Shared test helpers: build small, exact restaurant datasets in memory."""

from __future__ import annotations

import itertools
from pathlib import Path

import pandas as pd
import pytest

from app.data.cleaning import budget_tier, derive_tags, make_restaurant_id
from app.data.repository import RestaurantRepository
from app.models import Restaurant

FIXTURE = Path(__file__).parent / "fixtures" / "sample_restaurants.parquet"
THRESHOLDS = (300, 600)
_counter = itertools.count()


def restaurant(
    name: str | None = None,
    locality: str = "Indiranagar",
    cuisines: tuple[str, ...] = ("north indian",),
    rating: float | None = 4.0,
    votes: int = 100,
    cost: int | None = 400,
    rest_type: str | None = "Casual Dining",
    areas: tuple[str, ...] | None = None,
    online_order: bool | None = True,
    book_table: bool | None = False,
    listing_types: tuple[str, ...] = ("Dine-out",),
) -> dict:
    """One restaurant row, shaped exactly like a row of restaurants.parquet."""
    name = name or f"R{next(_counter)}"
    record = Restaurant(
        restaurant_id=make_restaurant_id(name, f"{name} address"),
        name=name,
        address=f"{name} address",
        locality=locality,
        areas=list(areas if areas is not None else (locality,)),
        cuisines=list(cuisines),
        cuisines_display=", ".join(c.title() for c in cuisines) or None,
        rating=rating,
        votes=votes,
        cost_for_two=cost,
        budget_tier=budget_tier(cost, THRESHOLDS),
        rest_type=rest_type,
        tags=derive_tags(rest_type),
        online_order=online_order,
        book_table=book_table,
        popular_dishes=["Dish A", "Dish B"],
        listing_types=list(listing_types),
        review_snippets=["Nice.", "Good.", "Okay."],
        url=None,
    )
    return record.model_dump()


def frame(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    df["cost_for_two"] = df["cost_for_two"].astype("Int64")
    return df


def make_repo(rows: list[dict]) -> RestaurantRepository:
    return RestaurantRepository(frame(rows))


@pytest.fixture(scope="session")
def fixture_repo() -> RestaurantRepository:
    return RestaurantRepository(pd.read_parquet(FIXTURE))
