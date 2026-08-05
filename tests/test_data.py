"""Data-layer tests: validation, failure paths, and the empty/broken distinction."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

import data
from data import DataUnavailable, empty_frame, load_sales, sample_frame


def test_empty_frame_has_the_real_columns_and_no_rows() -> None:
    frame = empty_frame()
    assert frame.empty
    assert list(frame.columns) == ["date", "revenue"]


def test_sample_data_is_deterministic() -> None:
    # Random sample data would make every downstream test flaky.
    pd.testing.assert_frame_equal(sample_frame(10), sample_frame(10))


def test_missing_source_falls_back_to_sample_data(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(data, "SOURCE", tmp_path / "absent.csv")
    frame = load_sales()
    assert not frame.empty
    assert list(frame.columns) == ["date", "revenue"]


def test_missing_required_column_raises_rather_than_returning_empty(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Returning an empty frame here would render as "no data" and hide a broken
    # source from the user. It must raise.
    source = tmp_path / "sales.csv"
    source.write_text("date,total\n2026-01-01,100\n", encoding="utf-8")
    monkeypatch.setattr(data, "SOURCE", source)

    with pytest.raises(DataUnavailable, match="missing required columns"):
        load_sales()


def test_unparseable_dates_are_dropped_not_fatal(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source = tmp_path / "sales.csv"
    source.write_text(
        "date,revenue\n2026-01-01,100\nnot-a-date,200\n2026-01-03,300\n", encoding="utf-8"
    )
    monkeypatch.setattr(data, "SOURCE", source)

    frame = load_sales()
    assert len(frame) == 2
    assert list(frame["revenue"]) == [100, 300]


def test_rows_come_back_sorted_by_date(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    source = tmp_path / "sales.csv"
    source.write_text(
        "date,revenue\n2026-01-03,300\n2026-01-01,100\n2026-01-02,200\n", encoding="utf-8"
    )
    monkeypatch.setattr(data, "SOURCE", source)

    assert list(load_sales()["revenue"]) == [100, 200, 300]


def test_unreadable_source_raises_data_unavailable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source = tmp_path / "sales.csv"
    source.write_text("date,revenue\n2026-01-01,100\n", encoding="utf-8")
    monkeypatch.setattr(data, "SOURCE", source)

    def explode(*_args: object, **_kwargs: object) -> pd.DataFrame:
        raise OSError("disk went away")

    monkeypatch.setattr(data.pd, "read_csv", explode)

    with pytest.raises(DataUnavailable, match="could not read"):
        load_sales()
