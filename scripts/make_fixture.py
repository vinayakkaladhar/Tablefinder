"""Build tests/fixtures/sample_restaurants.parquet from the processed dataset.

Picks a small, deterministic sample that covers what later tests need:
several localities, every budget tier, unrated and uncosted restaurants,
bars, quick-service places and multi-cuisine restaurants.

Run after scripts/ingest.py:
    python scripts/make_fixture.py
"""

from __future__ import annotations

import sys

import pandas as pd

from app.config import PROJECT_ROOT, get_settings

OUT = PROJECT_ROOT / "tests" / "fixtures" / "sample_restaurants.parquet"
LOCALITIES = ("BTM", "Indiranagar", "Koramangala 5th Block", "HSR")
PER_TIER = 3


def pick(df: pd.DataFrame) -> pd.DataFrame:
    by_votes = df.sort_values(["votes", "restaurant_id"], ascending=[False, True])
    local = by_votes[by_votes["locality"].isin(LOCALITIES)]
    parts = [
        local[(local["locality"] == loc) & (local["budget_tier"] == tier)].head(PER_TIER)
        for loc in LOCALITIES
        for tier in ("low", "medium", "high")
    ]
    parts += [
        local[local["rating"].isna()].head(2),  # unrated (D-12, L-43)
        by_votes[by_votes["cost_for_two"].isna()].head(2),  # no cost (D-18)
        local[local["tags"].map(lambda t: "bar" in t)].head(2),
        local[local["cuisines"].map(len) >= 4].head(1),
    ]
    sample = pd.concat(parts).drop_duplicates("restaurant_id")
    return sample.sort_values("restaurant_id").reset_index(drop=True)


def main() -> int:
    settings = get_settings()
    if not settings.DATA_PATH.is_file():
        print(f"{settings.DATA_PATH} not found. Run scripts/ingest.py first.", file=sys.stderr)
        return 1
    sample = pick(pd.read_parquet(settings.DATA_PATH))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    sample.to_parquet(OUT, index=False)
    print(f"Wrote {len(sample)} restaurants to {OUT}")
    print(sample.groupby(["locality", "budget_tier"], dropna=False).size().to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
