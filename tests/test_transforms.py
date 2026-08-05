"""Pure-function tests. No server, no browser, no network — milliseconds each.

This is where the bulk of coverage belongs; the browser layer only covers what
genuinely needs a browser.
"""

from __future__ import annotations

import pandas as pd
import pytest

from data import empty_frame
from transforms import (
    build_revenue_figure,
    describe_figure,
    filter_by_days,
    summarize,
)


def frame(revenues: list[float], start: str = "2026-01-01") -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": pd.date_range(start, periods=len(revenues), freq="D"),
            "revenue": revenues,
        }
    )


class TestFilterByDays:
    def test_window_is_anchored_to_the_latest_date_not_today(self) -> None:
        # Anchoring to the data means this assertion holds regardless of when
        # the suite runs. Anchoring to today would make it rot.
        result = filter_by_days(frame([1, 2, 3, 4, 5]), days=2)
        assert list(result["revenue"]) == [4, 5]

    def test_window_larger_than_the_data_returns_everything(self) -> None:
        assert len(filter_by_days(frame([1, 2, 3]), days=90)) == 3

    def test_single_day_window(self) -> None:
        result = filter_by_days(frame([1, 2, 3]), days=1)
        assert list(result["revenue"]) == [3]

    def test_empty_input_returns_empty(self) -> None:
        assert filter_by_days(empty_frame(), days=30).empty

    @pytest.mark.parametrize("days", [0, -1, -30])
    def test_rejects_a_non_positive_window(self, days: int) -> None:
        with pytest.raises(ValueError, match="days must be >= 1"):
            filter_by_days(frame([1, 2]), days=days)

    def test_does_not_mutate_its_input(self) -> None:
        original = frame([1, 2, 3])
        before = original.copy()
        filter_by_days(original, days=1)
        pd.testing.assert_frame_equal(original, before)


class TestSummarize:
    def test_empty_yields_zeros_not_nan(self) -> None:
        # A NaN here reaches the user as "$nan".
        assert summarize(empty_frame()) == {"total": 0.0, "mean": 0.0, "days": 0}

    def test_totals_and_average(self) -> None:
        result = summarize(frame([100, 200, 300]))
        assert result["total"] == 600.0
        assert result["mean"] == 200.0
        assert result["days"] == 3

    def test_nulls_are_excluded_from_the_average(self) -> None:
        result = summarize(frame([100.0, float("nan"), 300.0]))
        assert result["total"] == 400.0
        assert result["mean"] == 200.0

    def test_all_null_revenue_still_reports_day_count(self) -> None:
        result = summarize(frame([float("nan"), float("nan")]))
        assert result["total"] == 0.0
        assert result["days"] == 2


class TestBuildRevenueFigure:
    def test_empty_frame_carries_an_explicit_message(self) -> None:
        figure = build_revenue_figure(empty_frame())
        assert figure.layout.annotations
        assert "No data" in figure.layout.annotations[0].text
        assert figure.data == ()

    def test_single_point_uses_markers_so_it_stays_visible(self) -> None:
        # A one-point series in "lines" mode renders as nothing at all.
        figure = build_revenue_figure(frame([500]))
        assert figure.data[0].mode == "markers"

    def test_multiple_points_draw_a_line(self) -> None:
        figure = build_revenue_figure(frame([1, 2, 3]))
        assert figure.data[0].mode == "lines+markers"

    def test_uses_the_shared_template_rather_than_styling_itself(self) -> None:
        figure = build_revenue_figure(frame([1, 2]))
        assert figure.layout.template is not None


class TestDescribeFigure:
    def test_empty_says_so(self) -> None:
        assert "No data" in describe_figure(empty_frame(), days=30)

    @pytest.mark.parametrize(
        ("revenues", "expected"),
        [([100, 200], "rose"), ([200, 100], "fell"), ([100, 100], "held flat")],
    )
    def test_states_the_direction_of_travel(self, revenues: list[float], expected: str) -> None:
        assert expected in describe_figure(frame(revenues), days=30)

    def test_includes_the_totals_a_screen_reader_cannot_see(self) -> None:
        text = describe_figure(frame([100, 300]), days=7)
        assert "$400" in text
        assert "2 days" in text
