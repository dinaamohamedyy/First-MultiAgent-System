"""End-to-end tests that drive a real browser.

Marked `browser` and excluded from the default run: they need `dash[testing]`
and a matching chromedriver, and they are slow. Everything testable without a
browser is tested in the other modules instead — these are only the things a
component tree cannot answer: what the browser *computes* (the accessible name,
the applied media query, the focus order) and what the user sees *between* two
callback returns.

Nothing here imports `selenium` or `dash.testing` at module level. Neither is
installed everywhere this collects, and a module-level import would turn a
skipped suite into a collection error.

Run with: pytest -m browser -q
"""

from __future__ import annotations

import pytest

from app import app

pytestmark = pytest.mark.browser

# Written as codepoints so no assertion here can be mangled by an encoding round
# trip, and so the WebDriver key needs no selenium import at collection time.
EM_DASH = chr(0x2014)
UP_GLYPH = chr(0x25B2)
DOWN_GLYPH = chr(0x25BC)
FLAT_GLYPH = chr(0x25AC)

NO_PRIOR_DATA_TEXT = "No prior data"
NONPOSITIVE_PRIOR_TEXT = "Prior total $0 or less"

# The spec's three breakpoints, as (viewport width, stat-row columns,
# --stat-value-size in px at a 16px root). 960 and 640 are included as
# themselves: the boundaries are `max-width: 959.98px` and `max-width: 639.98px`,
# so a viewport of exactly 960 is default and one of exactly 640 is compact. The
# stylesheet's old `max-width: 640px` caught 640 and is the correction under test.
BREAKPOINTS = [
    (1280, 4, "28px"),  # default
    (960, 4, "28px"),  # default: 960 is not below 959.98
    (959, 2, "24px"),  # compact
    (640, 2, "24px"),  # compact: 640 is not below 639.98 — the correction
    (639, 2, "20px"),  # mobile
    (320, 2, "20px"),  # mobile: the row never collapses to one column
]


def _apply_viewport_width(dash_duo, width: int, height: int = 900) -> None:  # type: ignore[no-untyped-def]
    """Emulate a viewport of exactly `width` CSS pixels, and prove it took effect.

    `set_window_size` sets the *outer* window, which differs from the viewport by
    whatever decoration the platform adds, and Chrome refuses to go below roughly
    500px wide — so the 320px row could never be tested that way, and every other
    row would be off by the decoration. Device-metrics emulation sets the layout
    viewport directly and is exactly what media queries resolve against.

    The `matchMedia` assertions are a check on this helper, not on the product:
    they evaluate the queries written here, so they fail if the override silently
    did not apply, rather than letting the caller test the wrong breakpoint. The
    assertions about the stylesheet are the caller's computed-style checks.
    """
    driver = dash_duo.driver
    if not hasattr(driver, "execute_cdp_cmd"):
        pytest.skip("exact viewport widths are set over the Chrome DevTools Protocol")

    driver.execute_cdp_cmd(
        "Emulation.setDeviceMetricsOverride",
        {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False},
    )
    below_960, below_640 = driver.execute_script(
        "return [window.matchMedia('(max-width: 959.98px)').matches,"
        " window.matchMedia('(max-width: 639.98px)').matches];"
    )

    assert below_960 is (width <= 959), f"the viewport did not become {width}px"
    assert below_640 is (width <= 639), f"the viewport did not become {width}px"


def _root_font_size(dash_duo) -> str:  # type: ignore[no-untyped-def]
    return dash_duo.driver.execute_script(
        "return getComputedStyle(document.documentElement).fontSize"
    )


def _grid_column_count(dash_duo) -> int:  # type: ignore[no-untyped-def]
    """How many columns the stat row resolves to, read off the computed style."""
    columns = dash_duo.driver.execute_script(
        "return getComputedStyle(document.querySelector('.stat-row')).gridTemplateColumns"
    )
    return len(columns.split())


def _accessible_names(dash_duo, selector: str) -> list[str]:  # type: ignore[no-untyped-def]
    """Every name and value the browser's own accessibility tree exposes under `selector`.

    This is the one assertion that cannot be made anywhere cheaper: the component
    tree can be checked for an `aria-hidden` attribute, but only the browser
    decides what that attribute *does* to the computed accessible name. Ignored
    nodes are dropped here exactly as assistive tech would drop them.
    """
    driver = dash_duo.driver
    if not hasattr(driver, "execute_cdp_cmd"):
        pytest.skip("the accessibility tree is read over the Chrome DevTools Protocol")

    driver.execute_cdp_cmd("Accessibility.enable", {})
    document = driver.execute_cdp_cmd("DOM.getDocument", {"depth": -1})
    node = driver.execute_cdp_cmd(
        "DOM.querySelector", {"nodeId": document["root"]["nodeId"], "selector": selector}
    )
    assert node.get("nodeId"), f"{selector} is not in the DOM"

    tree = driver.execute_cdp_cmd(
        "Accessibility.getPartialAXTree", {"nodeId": node["nodeId"], "fetchRelatives": True}
    )
    names = []
    for ax_node in tree["nodes"]:
        if ax_node.get("ignored"):
            continue
        for key in ("name", "value", "description"):
            value = ax_node.get(key, {}).get("value")
            if isinstance(value, str) and value.strip():
                names.append(value)
    return names


def test_dashboard_renders_past_the_loading_state(dash_duo) -> None:  # type: ignore[no-untyped-def]
    dash_duo.start_server(app)

    dash_duo.wait_for_text_to_equal("h1", "Revenue", timeout=10)
    # Wait for the *value*, not the element. The card is in the DOM immediately
    # holding its em-dash placeholder, so waiting on the element alone races the
    # callback and asserts against the placeholder.
    dash_duo.wait_for_contains_text("#stat-total", "$", timeout=10)
    assert dash_duo.find_element("#stat-total").text != EM_DASH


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


def test_the_browser_announces_the_sentence_and_not_the_glyph(dash_duo) -> None:  # type: ignore[no-untyped-def]
    # The component tree only shows that `aria-hidden="true"` is set. What the
    # browser does with it — drop the whole visible run from the accessible name,
    # leaving the visually-hidden sentence as the sole accessible text — is
    # computed here and nowhere else.
    dash_duo.start_server(app)
    dash_duo.wait_for_contains_text("#stat-change", "%", timeout=10)

    announced = " ".join(_accessible_names(dash_duo, "#stat-change"))

    assert "versus the previous 30 days." in announced
    for glyph in (UP_GLYPH, DOWN_GLYPH, FLAT_GLYPH):
        assert glyph not in announced
    assert "%" not in announced
    assert EM_DASH not in announced


def test_the_ninety_day_card_announces_the_no_prior_data_sentence(dash_duo) -> None:  # type: ignore[no-untyped-def]
    # The prose path through the same computation: the card is not empty to a
    # screen reader just because it holds no number.
    dash_duo.start_server(app)
    dash_duo.wait_for_element("#stat-change", timeout=10)

    dash_duo.select_dcc_dropdown("#range-select", "Last 90 days")
    dash_duo.wait_for_text_to_equal("#stat-days", "90", timeout=10)

    announced = " ".join(_accessible_names(dash_duo, "#stat-change"))

    assert "No data for the previous 90 days, so no comparison is available." in announced
    assert EM_DASH not in announced


def test_the_stat_row_renders_four_cards_in_the_specified_order(dash_duo) -> None:  # type: ignore[no-untyped-def]
    dash_duo.start_server(app)
    dash_duo.wait_for_element(".stat-row", timeout=10)

    cards = dash_duo.find_elements(".stat-row .stat")
    order = dash_duo.driver.execute_script(
        "return Array.from(document.querySelectorAll('.stat-row .stat-value'))"
        ".map(function (e) { return e.id; })"
    )

    assert len(cards) == 4
    # Change sits second: it modifies Total, and the pair reads as one sentence.
    assert order == ["stat-total", "stat-change", "stat-mean", "stat-days"]


def test_the_stat_row_is_four_up_above_960px_and_two_up_below_it(dash_duo) -> None:  # type: ignore[no-untyped-def]
    # Four cards at display size do not fit abreast below 960px, and the row must
    # never collapse to a single column: four stacked cards push the chart off
    # every phone screen, which defeats the point of the page.
    dash_duo.start_server(app)
    dash_duo.wait_for_element(".stat-row", timeout=10)
    assert _root_font_size(dash_duo) == "16px", "the px expectations below assume a 16px root"

    for width, columns, value_size in BREAKPOINTS:
        _apply_viewport_width(dash_duo, width)
        # The value size and the column count come from the same two media
        # queries, so waiting on the size is waiting on the query to apply.
        dash_duo.wait_for_style_to_equal("#stat-total", "font-size", value_size, timeout=10)
        assert _grid_column_count(dash_duo) == columns, f"at {width}px"


def test_a_640px_viewport_is_compact_not_mobile(dash_duo) -> None:  # type: ignore[no-untyped-def]
    # The boundary correction, on its own: the stylesheet's `max-width: 640px`
    # caught a 640px viewport, which this spec calls compact. `639.98px` does not.
    # Both widths are 2-up, so the column count cannot tell them apart — the value
    # size and the card padding are the only visible difference.
    dash_duo.start_server(app)
    dash_duo.wait_for_element(".stat-row", timeout=10)
    assert _root_font_size(dash_duo) == "16px", "the px expectations below assume a 16px root"

    _apply_viewport_width(dash_duo, 640)
    dash_duo.wait_for_style_to_equal("#stat-total", "font-size", "24px", timeout=10)
    dash_duo.wait_for_style_to_equal(".stat", "padding-left", "24px", timeout=10)

    _apply_viewport_width(dash_duo, 639)
    dash_duo.wait_for_style_to_equal("#stat-total", "font-size", "20px", timeout=10)
    dash_duo.wait_for_style_to_equal(".stat", "padding-left", "16px", timeout=10)


def test_the_change_card_never_flashes_prose_or_a_dash_between_two_numbers(dash_duo) -> None:  # type: ignore[no-untyped-def]
    # During loading the card holds its previous rendering. A callback that
    # blanked its outputs first, or an error state written on the way through,
    # would show up as a flash of `—` or `No prior data` between two percentages
    # — visible to a user, invisible to every test that only reads the end state.
    dash_duo.start_server(app)
    dash_duo.wait_for_contains_text("#stat-change", "%", timeout=10)

    read_both = (
        "return [document.querySelector('#stat-days').textContent,"
        " document.querySelector('#stat-change').textContent];"
    )
    dash_duo.select_dcc_dropdown("#range-select", "Last 7 days")

    # Sampled, not slept on: the loop ends the moment the new range lands. It can
    # only miss a flash, never invent one, so a failure here is always real.
    samples = []
    for _ in range(400):
        samples.append(dash_duo.driver.execute_script(read_both))
        if samples[-1][0] == "7":
            break

    dash_duo.wait_for_text_to_equal("#stat-days", "7", timeout=10)
    samples.append(dash_duo.driver.execute_script(read_both))

    assert samples[-1][0] == "7", "the range never changed, so nothing was sampled"
    for days_text, change_text in samples:
        assert EM_DASH not in change_text, f"flashed the error dash while days read {days_text!r}"
        assert NO_PRIOR_DATA_TEXT not in change_text, f"flashed prose while days read {days_text!r}"
        assert NONPOSITIVE_PRIOR_TEXT not in change_text
    assert "%" in samples[-1][1]


def test_the_stat_cards_are_not_in_the_tab_order(dash_duo) -> None:  # type: ignore[no-untyped-def]
    # Adding a fourth card must change nothing about focus order: range selector,
    # then the chart. The cards are not interactive and never take a tabindex.
    dash_duo.start_server(app)
    dash_duo.wait_for_element(".stat-row", timeout=10)

    focusable_in_the_row = dash_duo.driver.execute_script(
        "return document.querySelectorAll("
        "'.stat-row [tabindex], .stat-row a, .stat-row button, .stat-row input,"
        " .stat-row select, .stat-row textarea').length"
    )
    assert focusable_in_the_row == 0

    # Asserted through document order rather than by pressing Tab. Headless
    # Chrome never moves focus on a synthetic Tab keystroke — measured here, five
    # presses left activeElement on BODY — so a keystroke version of this test
    # cannot run in this environment at all.
    #
    # Absent a positive tabindex, tab order *is* document order among focusable
    # elements, so the invariant asserted is the same. What it gives up is proof
    # that the browser actually traverses that order; nothing below recovers
    # that, and it would need a headed run to confirm.
    positive_tabindex = dash_duo.driver.execute_script(
        "return Array.from(document.querySelectorAll('[tabindex]'))"
        ".filter(function (e) { return parseInt(e.getAttribute('tabindex'), 10) > 0; }).length"
    )
    assert positive_tabindex == 0, (
        "a positive tabindex decouples tab order from document order, which is what this test reads"
    )

    # The dropdown's real focus target is an input Dash renders *outside*
    # #range-select, and it arrives with the async dropdown bundle rather than
    # with the first paint — so this waits for it instead of querying an
    # incomplete DOM. `.dash-dropdown-focus-target` is a Dash internal and will
    # need revisiting on a major Dash upgrade.
    dash_duo.wait_for_element("input.dash-dropdown-focus-target", timeout=10)

    order = dash_duo.driver.execute_script(
        "return Array.from(document.querySelectorAll("
        "'a[href], button, input, select, textarea, [tabindex]'))"
        ".filter(function (e) { return e.getAttribute('tabindex') !== '-1' && !e.disabled; })"
        ".map(function (e) { return [e.closest('.stat-row') !== null,"
        " e.classList.contains('dash-dropdown-focus-target'), e.tagName]; });"
    )

    assert order, "the page exposes no focusable elements at all"
    assert not any(in_stat_row for in_stat_row, _, _ in order), order
    assert order[0][1], f"the first focusable element should be the range selector, got {order[0]}"
