"""Pure-function tests. No server, no browser, no network — milliseconds each.

This is where the bulk of coverage belongs; the browser layer only covers what
genuinely needs a browser.
"""

from __future__ import annotations

import math

import pandas as pd
import pytest

from data import empty_frame, sample_frame
from transforms import (
    build_revenue_figure,
    describe_figure,
    filter_by_days,
    summarize,
)

# The comparison transform is being implemented in parallel. Import it
# defensively so a missing function fails only its own tests loudly (see
# `ComparisonAPICase`) instead of taking the whole module down at collection.
try:
    from transforms import (
        compare_to_previous,
        describe_change,
        format_change,
        previous_window,
    )

    COMPARISON_API_ERROR: str | None = None
except ImportError as exc:  # pragma: no cover - transitional, while the build lands
    COMPARISON_API_ERROR = str(exc)
    compare_to_previous = describe_change = format_change = previous_window = None  # type: ignore[assignment]

# The spec's glyphs, written as codepoints so no glyph literal appears anywhere
# in this file. A literal that got mangled in transit would make every string
# assertion below compare the wrong bytes and pass for the wrong reason.
UP_GLYPH = chr(0x25B2)  # BLACK UP-POINTING TRIANGLE
DOWN_GLYPH = chr(0x25BC)  # BLACK DOWN-POINTING TRIANGLE
FLAT_GLYPH = chr(0x25AC)  # BLACK RECTANGLE
MINUS_SIGN = chr(0x2212)  # MINUS SIGN, deliberately not HYPHEN-MINUS U+002D
EM_DASH = chr(0x2014)  # the error state, which must stay distinct from either prose string
ASCII_HYPHEN = chr(0x002D)
LESS_THAN_OR_EQUAL = chr(0x2264)  # must NOT appear: the prose carries no math symbol

# The two prose strings, written out rather than imported from `transforms`.
# Importing the constants would move both sides of every assertion together, so a
# reworded string would pass; these are the spec's literals and nothing else.
NO_PRIOR_DATA_TEXT = "No prior data"
NONPOSITIVE_PRIOR_TEXT = "Prior total $0 or less"

# The five values `direction` may ever take. Two of them are undefined cases and
# they are separate values on purpose: they render different strings, and
# collapsing them back into one is how "No prior data" gets said about a window
# that has rows in it.
DIRECTIONS = {"up", "down", "flat", "none", "nonpositive"}


def frame(revenues: list[float], start: str = "2026-01-01") -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": pd.date_range(start, periods=len(revenues), freq="D"),
            "revenue": revenues,
        }
    )


def dated_frame(rows: list[tuple[str, float]]) -> pd.DataFrame:
    """A frame with explicit, possibly non-contiguous dates."""
    return pd.DataFrame(
        {
            "date": pd.to_datetime([date for date, _ in rows]),
            "revenue": [revenue for _, revenue in rows],
        }
    )


def two_windows(previous: list[float], current: list[float]) -> pd.DataFrame:
    """Contiguous days whose trailing `len(current)`-day window is `current`.

    Both lists must be the same length, which is then the `days` to pass in. The
    totals are chosen in each test so the expected percentage is arithmetic the
    test states rather than a value read back from the implementation.
    """
    assert len(previous) == len(current), "the two windows must be the same length"
    return frame([*previous, *current])


def comparison(
    *,
    current: float = 1124.0,
    previous: float = 1000.0,
    change_pct: float | None = 12.4,
    direction: str = "up",
) -> dict[str, object]:
    """A hand-built `Comparison`, so the formatters are tested without the maths."""
    return {
        "current": current,
        "previous": previous,
        "change_pct": change_pct,
        "direction": direction,
    }


class ComparisonAPICase:
    """Base for the comparison tests.

    Fails with the import error rather than skipping, so an unimplemented
    transform is visible in the run instead of quietly absent.
    """

    @pytest.fixture(autouse=True)
    def _require_comparison_api(self) -> None:
        if COMPARISON_API_ERROR is not None:
            pytest.fail(f"transforms is missing the comparison API: {COMPARISON_API_ERROR}")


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


class TestPreviousWindow(ComparisonAPICase):
    def test_prior_window_is_the_days_immediately_before_the_current_one(self) -> None:
        # 2026-01-01..2026-01-10, days=3: current is 08..10, prior is 05..07.
        prior = previous_window(frame([1, 2, 3, 4, 5, 6, 7, 8, 9, 10]), days=3)
        assert list(prior["date"].dt.strftime("%Y-%m-%d")) == [
            "2026-01-05",
            "2026-01-06",
            "2026-01-07",
        ]

    def test_prior_window_does_not_overlap_the_current_one(self) -> None:
        source = frame([1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
        prior = previous_window(source, days=3)
        current = filter_by_days(source, days=3)

        assert prior["date"].max() < current["date"].min()
        assert set(prior["date"]).isdisjoint(set(current["date"]))
        assert len(prior) == len(current) == 3

    def test_prior_window_ends_the_day_before_the_current_window_starts(self) -> None:
        # Catches the off-by-one in either direction: a one-day overlap, or a
        # dropped day between the windows.
        source = frame([1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
        prior = previous_window(source, days=3)
        current = filter_by_days(source, days=3)

        assert current["date"].min() - prior["date"].max() == pd.Timedelta(days=1)

    def test_window_is_anchored_to_the_latest_date_not_today(self) -> None:
        # Same anchoring convention as filter_by_days, so this holds whenever
        # the suite runs.
        prior = previous_window(frame([1, 2, 3, 4], start="1999-06-01"), days=2)
        assert list(prior["revenue"]) == [1, 2]

    def test_counts_calendar_days_not_rows(self) -> None:
        # Dates 01, 02, 05, 06 with days=2: the prior window is 03..04, which
        # holds no rows. Slicing by row position would wrongly return 01 and 02.
        source = dated_frame(
            [
                ("2026-01-01", 10.0),
                ("2026-01-02", 20.0),
                ("2026-01-05", 30.0),
                ("2026-01-06", 40.0),
            ]
        )
        assert previous_window(source, days=2).empty

    def test_window_larger_than_the_history_returns_nothing(self) -> None:
        assert previous_window(frame([1, 2, 3, 4, 5]), days=90).empty

    def test_partial_history_returns_only_the_rows_that_exist(self) -> None:
        # 01-01..01-05 with days=3: the prior window is 12-31..01-02, of which
        # only two days are present.
        prior = previous_window(frame([1, 2, 3, 4, 5]), days=3)
        assert list(prior["revenue"]) == [1, 2]

    def test_empty_input_returns_an_empty_but_correctly_shaped_frame(self) -> None:
        result = previous_window(empty_frame(), days=30)
        assert result.empty
        assert list(result.columns) == ["date", "revenue"]

    def test_single_day_window(self) -> None:
        prior = previous_window(frame([1, 2, 3]), days=1)
        assert list(prior["revenue"]) == [2]

    @pytest.mark.parametrize("days", [0, -1, -30])
    def test_rejects_a_non_positive_window(self, days: int) -> None:
        with pytest.raises(ValueError, match="days must be >= 1"):
            previous_window(frame([1, 2, 3, 4]), days=days)

    def test_does_not_mutate_its_input(self) -> None:
        original = frame([1, 2, 3, 4])
        before = original.copy()
        previous_window(original, days=2)
        pd.testing.assert_frame_equal(original, before)


class TestCompareToPrevious(ComparisonAPICase):
    def test_returns_exactly_the_pinned_keys(self) -> None:
        result = compare_to_previous(two_windows([500, 500], [562, 562]), days=2)
        assert set(result) == {"current", "previous", "change_pct", "direction"}

    def test_the_comparison_type_is_exported_for_callers_to_annotate(self) -> None:
        from transforms import Comparison

        assert set(Comparison.__annotations__) == {
            "current",
            "previous",
            "change_pct",
            "direction",
        }

    def test_reports_the_total_of_each_window(self) -> None:
        result = compare_to_previous(two_windows([500, 500], [562, 562]), days=2)
        assert result["previous"] == 1000.0
        assert result["current"] == 1124.0

    def test_a_known_increase(self) -> None:
        # 1000 -> 1124 is +12.4%: (1124 - 1000) / 1000 * 100.
        result = compare_to_previous(two_windows([500, 500], [562, 562]), days=2)
        assert result["change_pct"] == 12.4
        assert result["direction"] == "up"

    def test_a_known_decrease(self) -> None:
        # 1000 -> 876 is -12.4%, the mirror of the increase above.
        result = compare_to_previous(two_windows([500, 500], [438, 438]), days=2)
        assert result["change_pct"] == -12.4
        assert result["direction"] == "down"

    def test_change_is_relative_to_the_prior_total_not_to_both_windows(self) -> None:
        # 1000 -> 1240 is +24.0%. Dividing by the combined 2240 gives +10.7,
        # and dividing by the current total gives +19.4; both are wrong.
        result = compare_to_previous(two_windows([500, 500], [620, 620]), days=2)
        assert result["change_pct"] == 24.0

    def test_change_is_rounded_to_one_decimal_place(self) -> None:
        # 3000 -> 3128 is +4.2666...%, which must arrive already rounded.
        result = compare_to_previous(two_windows([1500, 1500], [1564, 1564]), days=2)
        assert result["change_pct"] == 4.3

    def test_identical_totals_are_flat(self) -> None:
        result = compare_to_previous(two_windows([500, 500], [250, 750]), days=2)
        assert result["change_pct"] == 0.0
        assert result["direction"] == "flat"

    def test_a_tiny_increase_that_rounds_to_zero_is_flat_not_up(self) -> None:
        # 10000 -> 10004 is +0.04%, which rounds to 0.0. Deciding direction on
        # the raw value renders the up glyph beside the number "0.0%", where
        # glyph and digits contradict each other.
        result = compare_to_previous(two_windows([5000, 5000], [5002, 5002]), days=2)
        assert result["change_pct"] == 0.0
        assert result["direction"] == "flat"

    def test_a_tiny_decrease_that_rounds_to_zero_is_flat_not_down(self) -> None:
        # 10000 -> 9996 is -0.04%, the mirror of the trap above.
        result = compare_to_previous(two_windows([5000, 5000], [4998, 4998]), days=2)
        assert result["change_pct"] == 0.0
        assert result["direction"] == "flat"

    def test_a_change_that_survives_rounding_is_not_flattened(self) -> None:
        # 10000 -> 10006 is +0.06%, which rounds to 0.1 and is a real movement.
        # Guards a "flat" branch built on an absolute-value threshold instead of
        # on the rounded number.
        result = compare_to_previous(two_windows([5000, 5000], [5003, 5003]), days=2)
        assert result["change_pct"] == 0.1
        assert result["direction"] == "up"

    def test_prior_total_of_exactly_zero_with_rows_is_nonpositive_not_no_prior_data(self) -> None:
        # Changed from round 1, where this asserted "none". A prior window whose
        # rows cancel to $0.00 *has* prior data, so "No prior data" would be a
        # false statement about it; the split between the two undefined cases is
        # whether the window has rows, never the sign or size of its total.
        result = compare_to_previous(two_windows([0.0, 0.0], [500, 500]), days=2)
        assert result["change_pct"] is None
        assert result["direction"] == "nonpositive"
        assert result["previous"] == 0.0
        assert result["current"] == 1000.0
        assert format_change(result) == NONPOSITIVE_PRIOR_TEXT

    def test_prior_window_with_no_rows_is_undefined(self) -> None:
        # Three days of data on a three-day range: nothing precedes it.
        result = compare_to_previous(frame([100, 200, 300]), days=3)
        assert result["change_pct"] is None
        assert result["direction"] == "none"
        assert result["previous"] == 0.0

    def test_ninety_days_of_sample_data_on_the_ninety_day_range_is_undefined(self) -> None:
        # The shipped sample data is 90 days, so this is the first-load state of
        # the "Last 90 days" range, not a corner case.
        result = compare_to_previous(sample_frame(90), days=90)
        assert result["direction"] == "none"
        assert result["change_pct"] is None
        assert format_change(result) == "No prior data"

    def test_prior_window_of_only_nulls_has_rows_so_it_is_nonpositive(self) -> None:
        # Changed from round 1, where this asserted "none". Two null days are two
        # rows: `summarize` totals them to 0.0, but the row count is what selects
        # the branch, so this is the nonpositive case read literally off the spec.
        nan = float("nan")
        result = compare_to_previous(frame([nan, nan, 500.0, 500.0]), days=2)
        assert result["change_pct"] is None
        assert result["direction"] == "nonpositive"
        assert format_change(result) == NONPOSITIVE_PRIOR_TEXT

    def test_a_negative_prior_total_is_nonpositive_and_never_an_inverted_decrease(self) -> None:
        # THE regression test for the guard that read `previous == 0`. Prior -100
        # against current +200 is the largest possible improvement; dividing by
        # the negative base computes -300.0 and rendered as a decrease of 300
        # percent, announced as "Down 300.0 percent" beside it. A user cannot tell that is wrong by
        # looking harder, so the branch has to make it unreachable.
        result = compare_to_previous(two_windows([-50.0, -50.0], [100.0, 100.0]), days=2)

        assert result["previous"] == -100.0
        assert result["current"] == 200.0
        assert result["direction"] == "nonpositive"
        assert result["change_pct"] is None
        # Spelled out separately from the equality above: if the guard ever goes
        # back to `!= 0`, this is the assertion that names the actual damage.
        assert result["direction"] != "down"
        assert result["direction"] not in {"up", "down", "flat"}
        assert result["change_pct"] != -300.0

    @pytest.mark.parametrize(
        ("previous_window_rows", "current_window_rows"),
        [
            ([-50.0, -50.0], [100.0, 100.0]),  # improvement across the sign change
            ([-50.0, -50.0], [-100.0, -100.0]),  # a worse loss than the prior one
            ([-500.0, 400.0], [50.0, 50.0]),  # mixed rows netting -100
            ([-0.5, -0.5], [2500.0, 2500.0]),  # a tiny negative base, huge ratio
            ([-1000.0, 999.0], [10.0, 10.0]),  # nets -1: the sharpest inversion
        ],
    )
    def test_no_negative_prior_total_ever_produces_a_percentage(
        self, previous_window_rows: list[float], current_window_rows: list[float]
    ) -> None:
        # A prior window dominated by refunds or chargebacks is a real period
        # that netted a loss, not a data-quality fault to repair upstream. Every
        # shape of it lands in the same branch, with no number attached.
        result = compare_to_previous(two_windows(previous_window_rows, current_window_rows), days=2)

        assert result["previous"] < 0
        assert result["direction"] == "nonpositive"
        assert result["change_pct"] is None

    @pytest.mark.parametrize(
        ("previous_total", "current_total"),
        [
            (-1000.0, 2000.0),
            (-1000.0, -2000.0),
            (-1.0, 0.0),
            (-0.1, 1000.0),
            (0.0, 1000.0),
            (0.0, 0.0),
            (0.0, -1000.0),
        ],
    )
    def test_a_non_positive_base_yields_no_number_whatever_the_current_total_is(
        self, previous_total: float, current_total: float
    ) -> None:
        # The state is selected by the base alone. Sweeping the current total
        # across it catches a guard that keys on the difference, or on the sign of
        # the computed ratio, instead of on the prior window.
        result = compare_to_previous(two_windows([previous_total], [current_total]), days=1)

        assert result["direction"] == "nonpositive"
        assert result["change_pct"] is None

    @pytest.mark.parametrize(
        ("previous_total", "current_total"),
        [
            (1000.0, 2000.0),
            (1000.0, 500.0),
            (1000.0, 0.0),
            (1000.0, -500.0),  # a current loss against a good prior: a real -150%
            (0.1, 1000.0),
        ],
    )
    def test_the_sign_of_the_percentage_always_matches_the_sign_of_the_movement(
        self, previous_total: float, current_total: float
    ) -> None:
        # The invariant the base guard buys: dividing by a positive number
        # preserves the sign of (current - previous), so the direction can never
        # contradict the movement. This is what a down glyph on a rise violated.
        result = compare_to_previous(two_windows([previous_total], [current_total]), days=1)
        change = result["change_pct"]

        assert change is not None
        movement = current_total - previous_total
        assert (change > 0) == (movement > 0)
        assert (change < 0) == (movement < 0)
        assert result["direction"] == ("up" if change > 0 else "down" if change < 0 else "flat")

    def test_a_prior_window_with_no_rows_stays_none_even_beside_the_new_branch(self) -> None:
        # Branch 1 must not be swallowed by branch 2 now that both are undefined.
        # Three days of data on a three-day range: nothing precedes it at all.
        result = compare_to_previous(frame([100.0, 200.0, 300.0]), days=3)

        assert result["direction"] == "none"
        assert result["change_pct"] is None
        assert format_change(result) == NO_PRIOR_DATA_TEXT
        assert result["direction"] != "nonpositive"

    @pytest.mark.parametrize(
        ("revenues", "days", "expected"),
        [
            # No rows in [12-30, 12-31]: nothing precedes the data at all.
            ([100.0, 200.0], 2, "none"),
            # Rows present, totalling exactly zero.
            ([5.0, -5.0, 200.0, 200.0], 2, "nonpositive"),
            # Rows present, totalling negative.
            ([-5.0, -5.0, 200.0, 200.0], 2, "nonpositive"),
            # Rows present, totalling positive: a number, not prose.
            ([5.0, 5.0, 200.0, 200.0], 2, "up"),
        ],
    )
    def test_the_undefined_cases_split_on_row_count_never_on_the_sign_of_the_total(
        self, revenues: list[float], days: int, expected: str
    ) -> None:
        assert compare_to_previous(frame(revenues), days=days)["direction"] == expected

    @pytest.mark.parametrize(
        ("prior_rows", "expected_total_check"),
        [
            ([float("inf"), 1.0], math.isinf),  # +inf: passes a bare `> 0` test
            ([float("-inf"), 1.0], math.isinf),  # -inf
            ([float("inf"), float("-inf")], math.isnan),  # inf + -inf sums to nan
        ],
    )
    def test_a_non_finite_prior_total_never_reaches_the_percentage_branch(
        self, prior_rows: list[float], expected_total_check: object
    ) -> None:
        # `pd.to_numeric` turns "inf" in a CSV cell into a float infinity, so this
        # is reachable from the source. +inf is strictly greater than zero and
        # would satisfy a bare `previous > 0`, then compute -100.0 or nan; a nan
        # total fails every comparison and would slip past `previous == 0`
        # entirely, reaching the page as "nan%".
        result = compare_to_previous(two_windows(prior_rows, [500.0, 500.0]), days=2)

        assert expected_total_check(result["previous"])  # type: ignore[operator]
        assert result["direction"] == "nonpositive"
        assert result["change_pct"] is None

    @pytest.mark.parametrize(
        ("revenues", "days"),
        [
            ([0.0, 0.0, 500.0, 500.0], 2),  # prior total zero
            ([100.0, 200.0, 300.0], 3),  # prior window empty
            ([float("nan"), float("nan"), 5.0, 5.0], 2),  # prior all null
            ([0.5, 0.5, 2500.0, 2500.0], 2),  # a tiny prior, a huge ratio
            ([0.0, 0.0, 0.0, 0.0], 2),  # everything zero
            ([-100.0, -100.0, 500.0, 500.0], 2),  # negative prior base
            ([float("inf"), 1.0, 500.0, 500.0], 2),  # infinite prior total
            ([float("inf"), float("-inf"), 500.0, 500.0], 2),  # prior total is nan
        ],
    )
    def test_change_pct_is_never_inf_or_nan(self, revenues: list[float], days: int) -> None:
        # An inf or nan here reaches the user as "inf%" or "nan%".
        change = compare_to_previous(frame(revenues), days=days)["change_pct"]
        assert change is None or (not math.isinf(change) and not math.isnan(change))

    def test_empty_frame_yields_zeros_and_no_comparison(self) -> None:
        assert compare_to_previous(empty_frame(), days=30) == {
            "current": 0.0,
            "previous": 0.0,
            "change_pct": None,
            "direction": "none",
        }

    def test_null_revenue_is_excluded_from_both_totals(self) -> None:
        # Mirrors summarize: a null day must not poison the window total.
        nan = float("nan")
        result = compare_to_previous(frame([500.0, nan, 500.0, 400.0, 400.0, 324.0]), days=3)
        assert result["previous"] == 1000.0
        assert result["current"] == 1124.0
        assert result["change_pct"] == 12.4

    def test_a_partly_covered_prior_window_still_produces_a_number(self) -> None:
        # Five days on a three-day range: the prior window is 12-31..01-02 and
        # only two of its three days exist. The spec keys the undefined case on
        # "no rows, or a zero total", so this still computes: 1000 -> 1124.
        # Flagged rather than assumed: a short prior total overstates the rise.
        result = compare_to_previous(frame([500.0, 500.0, 400.0, 400.0, 324.0]), days=3)
        assert result["previous"] == 1000.0
        assert result["current"] == 1124.0
        assert result["change_pct"] == 12.4
        assert result["direction"] == "up"

    def test_a_current_total_of_zero_against_a_real_prior_is_minus_one_hundred(self) -> None:
        # The undefined case keys on the prior total, not the current one.
        result = compare_to_previous(two_windows([500, 500], [0.0, 0.0]), days=2)
        assert result["change_pct"] == -100.0
        assert result["direction"] == "down"

    def test_a_tiny_prior_total_is_not_capped(self) -> None:
        # 1 -> 5000 is +499900.0%. Absurd, but true; clamping it would lie.
        result = compare_to_previous(two_windows([0.5, 0.5], [2500, 2500]), days=2)
        assert result["change_pct"] == 499900.0
        assert result["direction"] == "up"

    def test_current_total_matches_the_total_stat_card(self) -> None:
        # "Total $142,300, up 12.4%" is read as one sentence; the two numbers
        # must not be computed from different windows.
        source = sample_frame(90)
        expected = summarize(filter_by_days(source, days=30))["total"]
        assert compare_to_previous(source, days=30)["current"] == expected

    def test_previous_total_matches_summarizing_the_prior_window(self) -> None:
        source = sample_frame(90)
        expected = summarize(previous_window(source, days=30))["total"]
        assert compare_to_previous(source, days=30)["previous"] == expected

    @pytest.mark.parametrize(
        ("revenues", "days", "expected"),
        [
            ([500.0, 500.0, 562.0, 562.0], 2, "up"),
            ([500.0, 500.0, 438.0, 438.0], 2, "down"),
            ([500.0, 500.0, 500.0, 500.0], 2, "flat"),
            ([0.0, 0.0, 500.0, 500.0], 2, "nonpositive"),  # rows, total exactly 0
            ([-50.0, -50.0, 500.0, 500.0], 2, "nonpositive"),  # rows, total negative
            ([100.0, 200.0, 300.0], 3, "none"),  # no prior rows at all
        ],
    )
    def test_each_case_maps_to_exactly_one_pinned_direction(
        self, revenues: list[float], days: int, expected: str
    ) -> None:
        # Changed from round 1, where the assertion was membership in a
        # four-value set and a "nonpositive" result failed it. Pinned to the exact
        # expected value rather than widened to a five-value set: `direction in
        # DIRECTIONS` would accept "down" for the negative-prior row, which is
        # precisely the inversion this branch exists to prevent.
        direction = compare_to_previous(frame(revenues), days=days)["direction"]
        assert direction == expected
        assert direction in DIRECTIONS

    @pytest.mark.parametrize("days", [0, -1, -30])
    def test_rejects_a_non_positive_window(self, days: int) -> None:
        with pytest.raises(ValueError, match="days must be >= 1"):
            compare_to_previous(frame([1, 2, 3, 4]), days=days)

    def test_does_not_mutate_its_input(self) -> None:
        original = frame([1, 2, 3, 4])
        before = original.copy()
        compare_to_previous(original, days=2)
        pd.testing.assert_frame_equal(original, before)


class TestFormatChange(ComparisonAPICase):
    def test_increase_renders_the_up_glyph_a_plus_and_one_decimal(self) -> None:
        assert format_change(comparison(change_pct=12.4, direction="up")) == f"{UP_GLYPH} +12.4%"

    def test_decrease_uses_a_true_minus_sign_not_an_ascii_hyphen(self) -> None:
        # U+2212 has a digit's advance width; a hyphen breaks the tabular
        # alignment the stat row depends on.
        rendered = format_change(comparison(change_pct=-12.4, direction="down"))
        assert rendered == f"{DOWN_GLYPH} {MINUS_SIGN}12.4%"
        assert ord(rendered[2]) == 0x2212
        assert ASCII_HYPHEN not in rendered

    def test_flat_renders_the_bar_glyph_and_an_unsigned_zero(self) -> None:
        rendered = format_change(comparison(change_pct=0.0, direction="flat"))
        assert rendered == f"{FLAT_GLYPH} 0.0%"
        assert "+" not in rendered
        assert ASCII_HYPHEN not in rendered
        assert MINUS_SIGN not in rendered

    def test_negative_zero_still_renders_unsigned(self) -> None:
        # round(-0.04, 1) is -0.0, and "%.1f" % -0.0 is "-0.0". The flat form
        # must not leak that sign.
        rendered = format_change(comparison(change_pct=-0.0, direction="flat"))
        assert rendered == f"{FLAT_GLYPH} 0.0%"

    def test_exactly_one_space_separates_the_glyph_from_the_number(self) -> None:
        rendered = format_change(comparison(change_pct=12.4, direction="up"))
        assert ord(rendered[1]) == 0x0020
        assert rendered[2] != " "

    def test_thousands_are_comma_grouped_like_the_currency_values(self) -> None:
        rendered = format_change(comparison(change_pct=1204.0, direction="up"))
        assert rendered == f"{UP_GLYPH} +1,204.0%"

    def test_an_absurd_percentage_is_not_capped(self) -> None:
        rendered = format_change(comparison(change_pct=499900.0, direction="up"))
        assert rendered == f"{UP_GLYPH} +499,900.0%"

    def test_a_total_collapse_renders_minus_one_hundred(self) -> None:
        rendered = format_change(comparison(change_pct=-100.0, direction="down", current=0.0))
        assert rendered == f"{DOWN_GLYPH} {MINUS_SIGN}100.0%"

    def test_undefined_comparison_renders_the_verbatim_prose(self) -> None:
        rendered = format_change(
            comparison(change_pct=None, direction="none", current=1000.0, previous=0.0)
        )
        assert rendered == NO_PRIOR_DATA_TEXT

    def test_a_nonpositive_prior_renders_its_own_verbatim_prose(self) -> None:
        rendered = format_change(
            comparison(change_pct=None, direction="nonpositive", current=200.0, previous=-100.0)
        )
        assert rendered == NONPOSITIVE_PRIOR_TEXT

    def test_the_two_prose_strings_are_never_swapped_for_each_other(self) -> None:
        # "No prior data" claims the window held no rows. Using it for a window
        # that netted a loss asserts something false about the data, which is the
        # failure the two-string split exists to prevent.
        no_rows = format_change(comparison(change_pct=None, direction="none", previous=0.0))
        nonpositive = format_change(
            comparison(change_pct=None, direction="nonpositive", previous=-100.0)
        )
        assert no_rows == NO_PRIOR_DATA_TEXT
        assert nonpositive == NONPOSITIVE_PRIOR_TEXT
        assert no_rows != nonpositive

    @pytest.mark.parametrize("direction", ["none", "nonpositive"])
    def test_undefined_comparison_is_never_a_zero_a_dash_or_empty(self, direction: str) -> None:
        # The four non-numeric renderings must stay distinct: the two prose
        # strings (undefined, for two different reasons), the em dash (load
        # failed), and the dimmed previous value (still loading). None is 0.0%.
        rendered = format_change(comparison(change_pct=None, direction=direction, previous=0.0))
        assert rendered not in {"", "0%", "0.0%", "n/a", "N/A", "-", "--", EM_DASH}
        assert EM_DASH not in rendered
        assert FLAT_GLYPH not in rendered
        assert "0.0%" not in rendered
        assert "%" not in rendered

    def test_the_nonpositive_prose_carries_no_math_symbol_that_could_render_as_tofu(self) -> None:
        # Verbatim "$0 or less", with no comparison operator in it: there is no glyph
        # to a tofu box, and the currency symbol is what tells this string apart
        # at a glance from the one with no digits in it.
        rendered = format_change(
            comparison(change_pct=None, direction="nonpositive", previous=-100.0)
        )
        assert LESS_THAN_OR_EQUAL not in rendered
        assert "<=" not in rendered
        assert "<" not in rendered
        assert "$" in rendered
        assert "$" not in format_change(comparison(change_pct=None, direction="none", previous=0.0))

    def test_a_negative_prior_total_never_renders_a_percentage_end_to_end(self) -> None:
        # The full path from frame to visible string, on the exact data that
        # rendered as a 300 percent decrease under the old guard.
        rendered = format_change(
            compare_to_previous(two_windows([-50.0, -50.0], [100.0, 100.0]), 2)
        )

        assert rendered == NONPOSITIVE_PRIOR_TEXT
        assert "300" not in rendered
        assert "%" not in rendered
        assert DOWN_GLYPH not in rendered
        assert MINUS_SIGN not in rendered
        assert ASCII_HYPHEN not in rendered

    def test_a_stale_percentage_cannot_leak_a_number_into_a_prose_state(self) -> None:
        # Malformed input: `direction` is authoritative for the prose branches, so
        # a change_pct left over from a previous computation must not be rendered.
        rendered = format_change(comparison(change_pct=-300.0, direction="nonpositive"))
        assert rendered == NONPOSITIVE_PRIOR_TEXT
        assert "300" not in rendered

    def test_a_change_rounding_to_zero_renders_flat_end_to_end(self) -> None:
        # The highest-value case in the set: glyph and digits are derived from
        # the same rounded value, so +0.04% cannot render as "up 0.0%".
        rendered = format_change(compare_to_previous(two_windows([5000, 5000], [5002, 5002]), 2))
        assert rendered == f"{FLAT_GLYPH} 0.0%"
        assert UP_GLYPH not in rendered
        assert "+" not in rendered

    def test_a_negative_change_rounding_to_zero_renders_flat_end_to_end(self) -> None:
        rendered = format_change(compare_to_previous(two_windows([5000, 5000], [4998, 4998]), 2))
        assert rendered == f"{FLAT_GLYPH} 0.0%"
        assert DOWN_GLYPH not in rendered
        assert MINUS_SIGN not in rendered
        assert ASCII_HYPHEN not in rendered

    def test_empty_frame_renders_the_undefined_prose(self) -> None:
        # An empty frame has no prior rows, so it is the no-rows string, not the
        # nonpositive one — even though its prior total is also 0.0.
        rendered = format_change(compare_to_previous(empty_frame(), days=30))
        assert rendered == NO_PRIOR_DATA_TEXT
        assert rendered != NONPOSITIVE_PRIOR_TEXT


class TestDescribeChange(ComparisonAPICase):
    def test_increase(self) -> None:
        announced = describe_change(comparison(change_pct=12.4, direction="up"), days=30)
        assert announced == "Up 12.4 percent versus the previous 30 days."

    def test_decrease(self) -> None:
        announced = describe_change(comparison(change_pct=-12.4, direction="down"), days=30)
        assert announced == "Down 12.4 percent versus the previous 30 days."

    def test_flat_states_no_number_at_all(self) -> None:
        announced = describe_change(comparison(change_pct=0.0, direction="flat"), days=30)
        assert announced == "Unchanged versus the previous 30 days."

    def test_undefined_comparison(self) -> None:
        announced = describe_change(
            comparison(change_pct=None, direction="none", previous=0.0), days=30
        )
        assert announced == "No data for the previous 30 days, so no comparison is available."

    def test_nonpositive_prior_says_what_the_prior_total_was_and_why_that_ends_it(self) -> None:
        # Not shortened to "no comparison is available": that would leave a screen
        # reader user unable to tell this apart from the no-rows case, which is
        # the whole reason the two sentences are separate.
        announced = describe_change(
            comparison(change_pct=None, direction="nonpositive", previous=-100.0), days=30
        )
        assert announced == (
            "Total revenue for the previous 30 days was $0 or less, so no comparison is available."
        )

    def test_the_two_undefined_sentences_are_distinguishable_by_ear(self) -> None:
        no_rows = describe_change(comparison(change_pct=None, direction="none"), days=30)
        nonpositive = describe_change(
            comparison(change_pct=None, direction="nonpositive", previous=-100.0), days=30
        )
        assert no_rows != nonpositive
        assert no_rows.startswith("No data for the previous")
        assert nonpositive.startswith("Total revenue for the previous")

    def test_a_negative_prior_never_announces_a_direction_end_to_end(self) -> None:
        # The accessibility half of the guard: a screen reader user has no way to
        # sanity-check "Down 300.0 percent" against the chart.
        announced = describe_change(
            compare_to_previous(two_windows([-50.0, -50.0], [100.0, 100.0]), 2), days=2
        )
        assert announced == (
            "Total revenue for the previous 2 days was $0 or less, so no comparison is available."
        )
        assert "Down" not in announced
        assert "Up" not in announced
        assert "300" not in announced
        assert "percent" not in announced

    @pytest.mark.parametrize("days", [7, 30, 90])
    def test_interpolates_the_selected_range(self, days: int) -> None:
        # The card label is static, so the range is only ever named here.
        announced = describe_change(comparison(change_pct=12.4, direction="up"), days=days)
        assert announced == f"Up 12.4 percent versus the previous {days} days."

    @pytest.mark.parametrize("days", [7, 30, 90])
    def test_the_nonpositive_sentence_names_the_selected_range(self, days: int) -> None:
        announced = describe_change(
            comparison(change_pct=None, direction="nonpositive", previous=-100.0), days=days
        )
        assert announced == (
            f"Total revenue for the previous {days} days was $0 or less, "
            "so no comparison is available."
        )

    @pytest.mark.parametrize(
        ("change_pct", "direction"),
        [(12.4, "up"), (-12.4, "down"), (0.0, "flat"), (None, "none"), (None, "nonpositive")],
    )
    def test_no_decorative_glyph_reaches_the_announcement(
        self, change_pct: float | None, direction: str
    ) -> None:
        # The glyphs announce inconsistently or not at all, which is why the
        # visible run is aria-hidden and this sentence exists.
        announced = describe_change(comparison(change_pct=change_pct, direction=direction), days=30)
        for glyph in (UP_GLYPH, DOWN_GLYPH, FLAT_GLYPH, EM_DASH):
            assert glyph not in announced

    @pytest.mark.parametrize(
        ("change_pct", "direction"),
        [(12.4, "up"), (-12.4, "down"), (0.0, "flat"), (None, "none"), (None, "nonpositive")],
    )
    def test_prose_spells_out_percent_and_carries_no_sign(
        self, change_pct: float | None, direction: str
    ) -> None:
        announced = describe_change(comparison(change_pct=change_pct, direction=direction), days=30)
        assert "%" not in announced
        assert "+" not in announced
        assert MINUS_SIGN not in announced


class TestDescribeFigureWithComparison(ComparisonAPICase):
    def test_the_two_argument_call_is_unchanged(self) -> None:
        # Existing callers pass two arguments and must keep the old string.
        text = describe_figure(frame([100, 300]), days=7)
        assert text == (
            "Revenue chart covering 2 days. "
            "Total $400, daily average $200. "
            "Revenue rose from $100 to $300."
        )

    def test_omitting_the_comparison_matches_passing_none(self) -> None:
        source = frame([100, 300])
        assert describe_figure(source, 7, None) == describe_figure(source, 7)

    def test_appends_the_increase_sentence_after_one_space(self) -> None:
        source = frame([100, 300])
        base = describe_figure(source, 30)
        text = describe_figure(source, 30, comparison(change_pct=12.4, direction="up"))
        assert text == f"{base} Total revenue is up 12.4 percent versus the previous 30 days."

    def test_appends_the_decrease_sentence(self) -> None:
        source = frame([300, 100])
        base = describe_figure(source, 30)
        text = describe_figure(source, 30, comparison(change_pct=-12.4, direction="down"))
        assert text == f"{base} Total revenue is down 12.4 percent versus the previous 30 days."

    def test_appends_the_flat_sentence_with_no_number(self) -> None:
        source = frame([100, 100])
        base = describe_figure(source, 30)
        text = describe_figure(source, 30, comparison(change_pct=0.0, direction="flat"))
        assert text == f"{base} Total revenue is unchanged versus the previous 30 days."

    def test_appends_the_undefined_sentence(self) -> None:
        source = frame([100, 300])
        base = describe_figure(source, 30)
        text = describe_figure(
            source, 30, comparison(change_pct=None, direction="none", previous=0.0)
        )
        assert text == (
            f"{base} There is no data for the previous 30 days, so no comparison is available."
        )

    def test_appends_the_nonpositive_sentence(self) -> None:
        source = frame([100, 300])
        base = describe_figure(source, 30)
        text = describe_figure(
            source, 30, comparison(change_pct=None, direction="nonpositive", previous=-100.0)
        )
        assert text == (
            f"{base} Total revenue for the previous 30 days was $0 or less, "
            "so no comparison is available."
        )

    def test_the_nonpositive_sentence_is_byte_identical_in_the_card_and_the_caption(self) -> None:
        # One constant, used twice. It already leads with its subject, so it needs
        # no "Total revenue is…" rewrite for the caption — and if the two ever
        # drift apart, one of them stops matching the spec.
        source = frame([100, 300])
        undefined = comparison(change_pct=None, direction="nonpositive", previous=-100.0)
        appended = describe_figure(source, 30, undefined).removeprefix(describe_figure(source, 30))

        assert appended == f" {describe_change(undefined, 30)}"

    def test_the_no_rows_sentence_is_deliberately_not_identical_in_the_two_places(self) -> None:
        # The counterpart to the test above: this one *is* rewritten for the
        # caption ("There is no data…" against the card's "No data…"), so a shared
        # constant here would be wrong.
        source = frame([100, 300])
        undefined = comparison(change_pct=None, direction="none", previous=0.0)
        appended = describe_figure(source, 30, undefined).removeprefix(describe_figure(source, 30))

        assert appended != f" {describe_change(undefined, 30)}"
        assert appended == (
            " There is no data for the previous 30 days, so no comparison is available."
        )

    def test_the_two_appended_undefined_sentences_are_distinct(self) -> None:
        source = frame([100, 300])
        base = describe_figure(source, 30)
        no_rows = describe_figure(
            source, 30, comparison(change_pct=None, direction="none", previous=0.0)
        ).removeprefix(base)
        nonpositive = describe_figure(
            source, 30, comparison(change_pct=None, direction="nonpositive", previous=-100.0)
        ).removeprefix(base)

        assert no_rows != nonpositive

    @pytest.mark.parametrize("days", [7, 30, 90])
    def test_the_appended_sentence_names_the_selected_range(self, days: int) -> None:
        source = frame([100, 300])
        text = describe_figure(source, days, comparison(change_pct=12.4, direction="up"))
        assert text.endswith(f"versus the previous {days} days.")

    def test_nothing_is_appended_when_the_range_is_empty(self) -> None:
        # The caption already says there is no data; a comparison sentence on
        # top of it would contradict itself.
        text = describe_figure(empty_frame(), 30, comparison(change_pct=12.4, direction="up"))
        assert text == describe_figure(empty_frame(), 30)
        assert "versus the previous" not in text

    @pytest.mark.parametrize("direction", ["none", "nonpositive"])
    def test_nothing_is_appended_when_the_range_is_empty_and_undefined(
        self, direction: str
    ) -> None:
        text = describe_figure(
            empty_frame(), 30, comparison(change_pct=None, direction=direction, previous=0.0)
        )
        assert text == describe_figure(empty_frame(), 30)
        assert "no comparison is available" not in text

    @pytest.mark.parametrize(
        ("change_pct", "direction"),
        [(12.4, "up"), (-12.4, "down"), (0.0, "flat"), (None, "none"), (None, "nonpositive")],
    )
    def test_the_caption_carries_no_glyph_or_percent_sign(
        self, change_pct: float | None, direction: str
    ) -> None:
        text = describe_figure(
            frame([100, 300]), 30, comparison(change_pct=change_pct, direction=direction)
        )
        for glyph in (UP_GLYPH, DOWN_GLYPH, FLAT_GLYPH, MINUS_SIGN):
            assert glyph not in text
        assert "%" not in text

    def test_the_caption_sentence_names_its_subject(self) -> None:
        # The caption is a live region read out of context, so it says what
        # went up. The card's hidden span, read in place, starts with "Up".
        source = frame([100, 300])
        appended = describe_figure(
            source, 30, comparison(change_pct=12.4, direction="up")
        ).removeprefix(describe_figure(source, 30))
        assert appended == " Total revenue is up 12.4 percent versus the previous 30 days."
