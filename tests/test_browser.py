"""End-to-end tests that drive a real browser.

Marked `browser` and excluded from the default run: they need `dash[testing]`
and a matching chromedriver, and they are slow. Everything testable without a
browser is tested in the other modules instead.

Run with: pytest -m browser -q
"""

from __future__ import annotations

import pytest

from app import app

pytestmark = pytest.mark.browser


def test_dashboard_renders_past_the_loading_state(dash_duo) -> None:  # type: ignore[no-untyped-def]
    dash_duo.start_server(app)

    dash_duo.wait_for_text_to_equal("h1", "Revenue", timeout=10)
    # A stat still showing the placeholder means the callback never landed.
    dash_duo.wait_for_element("#stat-total", timeout=10)
    assert dash_duo.find_element("#stat-total").text != "—"


def test_changing_the_range_updates_the_stats(dash_duo) -> None:  # type: ignore[no-untyped-def]
    dash_duo.start_server(app)
    dash_duo.wait_for_element("#stat-days", timeout=10)

    before = dash_duo.find_element("#stat-days").text

    dash_duo.select_dcc_dropdown("#range-select", "Last 7 days")
    dash_duo.wait_for_text_to_equal("#stat-days", "7", timeout=10)

    assert dash_duo.find_element("#stat-days").text != before


def test_no_console_errors_on_load(dash_duo) -> None:  # type: ignore[no-untyped-def]
    dash_duo.start_server(app)
    dash_duo.wait_for_element("#revenue-chart", timeout=10)

    assert dash_duo.get_logs() == []
