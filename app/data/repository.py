"""Read access to the processed restaurant data (architecture.md §3.5).

The Parquet file is loaded once into memory. The rest of the app uses only this
class, so moving to a database later changes nothing else.
"""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from app.data.ingestion import build_meta
from app.models import Restaurant

log = logging.getLogger(__name__)

REQUIRED_COLUMNS = frozenset(Restaurant.model_fields)


class DataNotLoadedError(RuntimeError):
    """The processed data is missing or unreadable (edgecase R-01, R-02)."""


@dataclass(frozen=True)
class FilterCriteria:
    """Hard filters. `None` means "do not filter on this"."""

    localities: frozenset[str]
    budget_tiers: frozenset[str] | None = None
    cuisines: frozenset[str] | None = None
    listing_types: frozenset[str] | None = None
    min_rating: float = 0.0


class RestaurantRepository:
    def __init__(self, restaurants: pd.DataFrame, meta: dict[str, Any] | None = None) -> None:
        missing = REQUIRED_COLUMNS - set(restaurants.columns)
        if missing:
            raise DataNotLoadedError(
                f"Restaurant data has an old or wrong schema: {sorted(missing)}"
            )
        df = restaurants.reset_index(drop=True).copy()
        # Pre-computed helper columns, so filtering a request takes milliseconds.
        df["_cuisine_set"] = df["cuisines"].map(lambda xs: frozenset(xs))
        df["_base_score"] = df["rating"].fillna(0.0) * np.log1p(df["votes"].astype(float))
        df["_areas_set"] = df["areas"].map(lambda xs: frozenset(xs))
        df["_listing_set"] = df["listing_types"].map(lambda xs: frozenset(xs))
        self._df = df.set_index("restaurant_id", drop=False)
        self._df.index.name = None  # keep "restaurant_id" unambiguous as a column
        self._by_locality = {loc: frame for loc, frame in self._df.groupby("locality", sort=True)}

        stale = meta is not None and (
            meta.get("restaurant_count") != len(df) or "listing_types" not in meta
        )
        if meta is None or stale:
            if stale:
                log.warning("meta.json is out of sync with the restaurant data; rebuilding it")
            meta = build_meta(restaurants, self._thresholds_from(meta))
        self.meta = meta

        self._localities = sorted(self._by_locality)
        self._areas = sorted({a for areas in df["areas"] for a in areas})
        self._cuisines = sorted({c for cs in df["cuisines"] for c in cs})
        self._listing_types = sorted({t for ts in df["listing_types"] for t in ts})

    @classmethod
    def load(cls, data_path: Path, meta_path: Path | None = None) -> RestaurantRepository:
        if not data_path.is_file():
            raise DataNotLoadedError(
                f"Restaurant data not found at {data_path}. Run scripts/ingest.py."
            )
        try:
            df = pd.read_parquet(data_path)
        except Exception as exc:  # corrupt or unreadable file
            raise DataNotLoadedError(f"Could not read {data_path}: {exc}") from exc
        meta = None
        if meta_path is not None and meta_path.is_file():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                log.warning("meta.json is unreadable; rebuilding it")
        return cls(df, meta)

    # --- Metadata ---
    def __len__(self) -> int:
        return len(self._df)

    def locations(self) -> list[str]:
        return list(self._localities)

    def areas(self) -> list[str]:
        return list(self._areas)

    def cuisines(self) -> list[str]:
        return list(self._cuisines)

    def listing_types(self) -> list[str]:
        return list(self._listing_types)

    @property
    def budget_thresholds(self) -> tuple[int, int]:
        return self._thresholds_from(self.meta)

    # --- Queries ---
    def in_locations(self, localities: Collection[str]) -> pd.DataFrame:
        """All restaurants whose locality is one of `localities`.

        If none are found, fall back to restaurants *listed under* one of those
        names as an area (architecture.md §5).
        """
        frames = [self._by_locality[loc] for loc in localities if loc in self._by_locality]
        if frames:
            return pd.concat(frames) if len(frames) > 1 else frames[0]
        wanted = frozenset(localities)
        return self._df[self._df["_areas_set"].map(lambda s: not s.isdisjoint(wanted))]

    def filter(self, criteria: FilterCriteria) -> pd.DataFrame:
        return apply_filters(self.in_locations(criteria.localities), criteria)

    def get_by_ids(self, ids: Iterable[str]) -> list[Restaurant]:
        """Restaurants for `ids`, in that order. Unknown and repeated IDs are skipped."""
        seen: set[str] = set()
        out: list[Restaurant] = []
        for rid in ids:
            if rid in seen or rid not in self._df.index:
                continue
            seen.add(rid)
            out.append(to_restaurant(self._df.loc[rid]))
        return out

    @staticmethod
    def _thresholds_from(meta: dict[str, Any] | None) -> tuple[int, int]:
        if meta and "budget_thresholds" in meta:
            t = meta["budget_thresholds"]
            return int(t["low_max"]), int(t["medium_max"])
        from app.config import get_settings

        return get_settings().BUDGET_THRESHOLDS


def apply_filters(df: pd.DataFrame, criteria: FilterCriteria) -> pd.DataFrame:
    """Apply the non-location hard filters (architecture.md §5 step 1)."""
    mask = pd.Series(True, index=df.index)
    if criteria.min_rating > 0:  # unrated restaurants are excluded (R-50)
        mask &= df["rating"].fillna(-1.0) >= criteria.min_rating
    if criteria.budget_tiers is not None:  # restaurants with no cost are excluded (R-51)
        mask &= df["budget_tier"].isin(criteria.budget_tiers)
    if criteria.cuisines is not None:
        wanted = criteria.cuisines
        mask &= df["_cuisine_set"].map(lambda s: not s.isdisjoint(wanted))
    if criteria.listing_types is not None:
        listed = criteria.listing_types
        mask &= df["_listing_set"].map(lambda s: not s.isdisjoint(listed))
    return df[mask]


def to_restaurant(row: pd.Series) -> Restaurant:
    """Convert a DataFrame row back into a validated Restaurant."""
    data: dict[str, Any] = {}
    for name in Restaurant.model_fields:
        value = row[name]
        if isinstance(value, np.ndarray):
            value = value.tolist()
        elif value is pd.NA or (isinstance(value, float) and math.isnan(value)):
            value = None
        elif isinstance(value, np.generic):
            value = value.item()
        data[name] = value
    return Restaurant(**data)
