"""Data access for the dashboard.

The loader is the only place that knows where rows come from. It raises
`DataUnavailable` on failure rather than returning an empty frame, so the
callback can tell "the query returned nothing" apart from "the query broke" —
those are different states for the user and must not collapse into one.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

LOGGER = logging.getLogger(__name__)

SOURCE = Path(__file__).parent / "data" / "sales.csv"
REQUIRED_COLUMNS = ("date", "revenue")

# Bounds on any future networked source. Kept here so there is one place to
# change them, and so no call site can quietly omit them.
REQUEST_TIMEOUT_SECONDS = 10.0
MAX_RETRIES = 2


class DataUnavailable(RuntimeError):
    """The source could not be read, or returned something unusable."""


def _validate(frame: pd.DataFrame) -> pd.DataFrame:
    missing = [c for c in REQUIRED_COLUMNS if c not in frame.columns]
    if missing:
        raise DataUnavailable(f"source is missing required columns: {', '.join(missing)}")

    frame = frame.copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame["revenue"] = pd.to_numeric(frame["revenue"], errors="coerce")

    unparseable = int(frame["date"].isna().sum())
    if unparseable:
        LOGGER.warning("dropping %d row(s) with an unparseable date", unparseable)
        frame = frame.loc[frame["date"].notna()]

    return frame.sort_values("date").reset_index(drop=True)


def empty_frame() -> pd.DataFrame:
    """A correctly-shaped frame with no rows, for error and empty states."""
    return pd.DataFrame(
        {"date": pd.Series(dtype="datetime64[ns]"), "revenue": pd.Series(dtype=float)}
    )


def sample_frame(days: int = 90) -> pd.DataFrame:
    """Deterministic stand-in data, used when no CSV is present.

    Fixed values rather than random ones so tests and screenshots are stable.
    """
    dates = pd.date_range("2026-01-01", periods=days, freq="D")
    revenue = [1000 + (i * 37) % 900 + (250 if i % 7 in (5, 6) else 0) for i in range(days)]
    return pd.DataFrame({"date": dates, "revenue": revenue})


def load_sales() -> pd.DataFrame:
    """Load the sales frame, or raise `DataUnavailable`."""
    if not SOURCE.exists():
        LOGGER.info("no CSV at %s — using sample data", SOURCE)
        return _validate(sample_frame())

    try:
        raw = pd.read_csv(SOURCE)
    except (OSError, pd.errors.ParserError) as exc:
        raise DataUnavailable(f"could not read {SOURCE.name}: {exc}") from exc

    return _validate(raw)
