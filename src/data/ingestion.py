"""
Fetch USD/ZAR and EUR/USD daily FX rates from FRED and save cleaned
series with provenance metadata.

Source: Federal Reserve Economic Data (FRED), St. Louis Fed.
Series: DEXSFUS (ZAR per USD), DEXUSEU (USD per EUR).
"""

import numpy as np
import io
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={code}"
SERIES = {"usdzar": "DEXSFUS", "eurusd": "DEXUSEU"}

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw"


def fetch_fred_series(code: str) -> pd.DataFrame:
    url = FRED_CSV.format(code=code)
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    df = pd.read_csv(io.StringIO(resp.text))
    df.columns = ["date", code]
    df["date"] = pd.to_datetime(df["date"])
    df[code] = pd.to_numeric(df[code], errors="coerce")
    return df


def build_clean_frame() -> pd.DataFrame:
    frames = {}
    for name, code in SERIES.items():
        raw = fetch_fred_series(code)
        # Drop NaNs: FRED records calendar dates with blank values on
        # non-trading days. We do NOT forward-fill the target.
        raw = raw.dropna(subset=[code])
        frames[name] = raw.set_index("date")[code]

    # Align on intersection of trading dates (both pairs must be present)
    df = pd.concat(frames, axis=1, join="inner").sort_index()
    df.index.name = "date"

    # Log returns. First row will be NaN by construction.
    df["usdzar_ret"] = np.log(df["usdzar"] / df["usdzar"].shift(1))
    df["eurusd_ret"] = np.log(df["eurusd"] / df["eurusd"].shift(1))

    return df


def save_with_provenance(df: pd.DataFrame) -> None:
    if RAW_DIR.exists() and not RAW_DIR.is_dir():
    raise RuntimeError(
        f"{RAW_DIR} exists but is not a directory. "
        "Inspect with `ls -la` and remove the file before re-running."
    )
RAW_DIR.mkdir(parents=True, exist_ok=True)

    out_path = RAW_DIR / "fx_prices_returns.parquet"
    df.to_parquet(out_path)

    provenance = {
        "source": "FRED (Federal Reserve Bank of St. Louis)",
        "series": SERIES,
        "url_template": FRED_CSV,
        "downloaded_utc": datetime.now(timezone.utc).isoformat(),
        "rows": int(len(df)),
        "date_min": str(df.index.min().date()),
        "date_max": str(df.index.max().date()),
        "columns": df.columns.tolist(),
        "missing_counts": df.isna().sum().astype(int).to_dict(),
        "notes": (
            "Rows with NaN target values dropped (non-trading days). "
            "Aligned on intersection of USD/ZAR and EUR/USD trading dates. "
            "Returns are log returns; first return is NaN by construction."
        ),
    }
    with open(RAW_DIR / "provenance.json", "w") as f:
        json.dump(provenance, f, indent=2)
    print(f"Saved {out_path}")
    print(json.dumps(provenance, indent=2))


if __name__ == "__main__":
    df = build_clean_frame()
    save_with_provenance(df)
