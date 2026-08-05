"""Callback tests without a browser.

The callbacks are importable functions, so they can be called directly. Only
behaviour that genuinely needs a rendered page belongs in the browser layer.
"""

from __future__ import annotations

import pandas as pd
import pytest

import app as app_module
from app import DEFAULT_RANGE, persist_range, update_dashboard
from data import DataUnavailable

TOTAL, MEAN, DAYS, FIGURE, DESCRIPTION, BANNER_TEXT, BANNER_HIDDEN = range(7)


def test_happy_path_populates_stats_and_hides_the_banner() -> None:
    result = update_dashboard(DEFAULT_RANGE)

    assert result[TOTAL].startswith("$")
    assert result[MEAN].startswith("$")
    assert int(result[DAYS]) > 0
    assert result[BANNER_HIDDEN] is True
    assert result[BANNER_TEXT] == ""


def test_chart_description_is_populated_for_screen_readers() -> None:
    result = update_dashboard(DEFAULT_RANGE)
    assert "Revenue chart" in result[DESCRIPTION]


@pytest.mark.parametrize("days", [7, 30, 90])
def test_narrower_ranges_never_cover_more_days(days: int) -> None:
    assert int(update_dashboard(days)[DAYS]) <= days


def test_load_failure_shows_the_banner_instead_of_an_empty_chart(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The bug this guards: swallowing the error and rendering a blank chart, so
    # a broken source is indistinguishable from a quiet day.
    def explode() -> pd.DataFrame:
        raise DataUnavailable("source is unreachable")

    monkeypatch.setattr(app_module, "load_sales", explode)
    result = update_dashboard(DEFAULT_RANGE)

    assert result[BANNER_HIDDEN] is False
    assert "source is unreachable" in result[BANNER_TEXT]
    assert result[TOTAL] == "—"
    assert "unavailable" in result[DESCRIPTION]


def test_load_failure_still_returns_a_renderable_figure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Returning None here blanks the graph component rather than showing a state.
    def explode() -> pd.DataFrame:
        raise DataUnavailable("nope")

    monkeypatch.setattr(app_module, "load_sales", explode)
    figure = update_dashboard(DEFAULT_RANGE)[FIGURE]

    assert figure is not None
    assert figure.layout.annotations


def test_persist_range_round_trips_the_selection() -> None:
    assert persist_range(7) == 7
