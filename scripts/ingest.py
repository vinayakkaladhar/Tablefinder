"""Build data/processed/restaurants.parquet and meta.json from the Zomato dataset.

Usage:
    python scripts/ingest.py                      # use data/raw/zomato.csv, download if missing
    python scripts/ingest.py --source path.csv    # use a specific CSV
    python scripts/ingest.py --download           # always fetch a fresh copy first

On any failure the existing processed files are left untouched.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import pandas as pd

from app.config import PROJECT_ROOT, get_settings
from app.data.ingestion import IngestError, build_meta, build_restaurants, write_outputs

HF_REPO = "ManikaSaini/zomato-restaurant-recommendation"
HF_FILE = "zomato.csv"
RAW_DIR = PROJECT_ROOT / "data" / "raw"


def download_source() -> Path:
    from huggingface_hub import hf_hub_download

    print(f"Downloading {HF_FILE} from {HF_REPO} (~575 MB)…", flush=True)
    path = hf_hub_download(HF_REPO, HF_FILE, repo_type="dataset", local_dir=RAW_DIR)
    return Path(path)


def resolve_source(source: Path | None, force_download: bool) -> Path:
    if source is not None:
        if not source.is_file():
            raise IngestError(f"Source file not found: {source}")
        return source
    local = RAW_DIR / HF_FILE
    if local.is_file() and not force_download:
        return local
    try:
        return download_source()
    except Exception as exc:  # network, auth, dataset removed (edgecase D-01, D-02)
        hint = ""
        if local.is_file():
            hint = f" A local copy exists at {local}; run without --download."
        raise IngestError(f"Could not download {HF_REPO}: {exc}.{hint}") from exc


def print_summary(report: dict, meta: dict, seconds: float) -> None:
    print("\nIngestion summary")
    print("-----------------")
    print(f"Rows in:                    {report['rows_in']:>8,}")
    print(f"Rows after row checks:      {report['rows_after_row_checks']:>8,}")
    print(f"Duplicate rows merged:      {report['duplicate_rows_merged']:>8,}")
    print(f"Restaurants out:            {report['restaurants_out']:>8,}")
    dropped = report["dropped"] or {"none": 0}
    print("Dropped:                    " + ", ".join(f"{k}={v}" for k, v in dropped.items()))
    conflicts = report["conflicting_duplicates"]
    print("Duplicates that disagreed:  " + ", ".join(f"{k}={v}" for k, v in conflicts.items()))
    print(f"Names with fixed encoding:  {report['names_fixed_encoding']:>8,}")
    print(f"Location spellings merged:  {report['location_spellings_merged']:>8,}")
    missing = report["missing_values"]
    print("Missing values:             " + ", ".join(f"{k}={v}" for k, v in missing.items()))
    tiers = report["budget_tiers"]
    t = meta["budget_thresholds"]
    print(
        f"Budget tiers (≤₹{t['low_max']} / ≤₹{t['medium_max']} / more): "
        + ", ".join(f"{k}={v}" for k, v in sorted(tiers.items()))
    )
    print(f"Cost outliers (> p99):      {report['cost_outliers']:>8,}")
    print(
        f"Locations: {len(meta['locations'])}, areas: {len(meta['areas'])}, "
        f"cuisines: {len(meta['cuisines'])}"
    )
    print(f"Done in {seconds:.1f}s")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path, help="Path to a raw zomato.csv")
    parser.add_argument("--download", action="store_true", help="Fetch a fresh copy first")
    args = parser.parse_args(argv)

    settings = get_settings()
    started = time.monotonic()
    try:
        source = resolve_source(args.source, args.download)
        print(f"Reading {source}…", flush=True)
        raw = pd.read_csv(source, dtype=str, keep_default_na=False, na_values=[""])
        restaurants, report = build_restaurants(raw, settings.BUDGET_THRESHOLDS)
        meta = build_meta(restaurants, settings.BUDGET_THRESHOLDS)
        meta["ingestion"] = report.as_dict()
        write_outputs(restaurants, meta, settings.DATA_PATH, settings.META_PATH)
    except IngestError as exc:
        print(f"Ingestion failed: {exc}", file=sys.stderr)
        print("Existing processed data was not changed.", file=sys.stderr)
        return 1

    print_summary(report.as_dict(), meta, time.monotonic() - started)
    print(f"\nWrote {settings.DATA_PATH}\nWrote {settings.META_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
