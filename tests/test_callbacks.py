"""Callback tests without a browser.

The callbacks are importable functions, so they can be called directly. Only
behaviour that genuinely needs a rendered page belongs in the browser layer.

`update_dashboard` returns a positional tuple, so the constants below are the
only place that knows which index means what. Index 7 was appended after the
original seven: indices 0-6 keep the meaning they had before the comparison card
existed, and `test_the_registered_output_order_matches_the_documented_indices`
pins that at the wiring level, where a reordered `Output` would otherwise move
every value one card to the left with nothing failing.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import pytest
from dash import html
from dash._callback import GLOBAL_CALLBACK_LIST  # Dash-internal: see _callback_spec below

import app as app_module
from app import DEFAULT_RANGE, persist_range, update_dashboard
from data import DataUnavailable, empty_frame, sample_frame
from transforms import compare_to_previous, describe_change, filter_by_days, format_change

TOTAL, MEAN, DAYS, FIGURE, DESCRIPTION, BANNER_TEXT, BANNER_HIDDEN, CHANGE = range(8)

# Non-ASCII written as codepoints so no assertion can be mangled by an encoding
# round trip on the way into this file.
EM_DASH = chr(0x2014)
UP_GLYPH = chr(0x25B2)
DOWN_GLYPH = chr(0x25BC)
FLAT_GLYPH = chr(0x25AC)
MINUS_SIGN = chr(0x2212)

NO_PRIOR_DATA_TEXT = "No prior data"
NONPOSITIVE_PRIOR_TEXT = "Prior total $0 or less"

# The eight outputs in their documented order. Written out rather than read back
# off the callback, so a reordering fails here instead of agreeing with itself.
EXPECTED_OUTPUT_ORDER = [
    "stat-total.children",
    "stat-mean.children",
    "stat-days.children",
    "revenue-chart.figure",
    "chart-description.children",
    "error-banner.children",
    "error-banner.hidden",
    "stat-change.children",
]


def negative_prior_frame() -> pd.DataFrame:
    """Fourteen days whose first seven net a loss.

    Prior total -350 against a current total of +700. Divided by the negative
    base that is -300.0, which is what rendered as a decrease for the largest
    possible improvement.
    """
    return pd.DataFrame(
        {
            "date": pd.date_range("2026-01-01", periods=14, freq="D"),
            "revenue": [-50.0] * 7 + [100.0] * 7,
        }
    )


def _props(component: object) -> dict[str, object]:
    """A component's props, via the same serialisation Dash sends to the browser."""
    return dict(component.to_plotly_json()["props"])  # type: ignore[attr-defined]


def rendered_text(node: object) -> str:
    """Every string in the subtree, whether or not assistive tech would see it."""
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if isinstance(node, (list, tuple)):
        return "".join(rendered_text(child) for child in node)
    return rendered_text(_props(node).get("children"))


def accessible_text(node: object) -> str:
    """The strings a screen reader would reach: `aria-hidden` subtrees removed.

    An approximation of the accessible name, computed on the component tree. The
    browser's own computation is asserted in the browser layer; this is the cheap
    check that the markup is shaped so that computation can come out right.
    """
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if isinstance(node, (list, tuple)):
        return "".join(accessible_text(child) for child in node)
    props = _props(node)
    if props.get("aria-hidden") == "true":
        return ""
    return accessible_text(props.get("children"))


def spans_with_class(node: object, class_name: str) -> list[object]:
    """Every component in the subtree carrying exactly this className."""
    if node is None or isinstance(node, str):
        return []
    if isinstance(node, (list, tuple)):
        return [found for child in node for found in spans_with_class(child, class_name)]
    props = _props(node)
    here = [node] if props.get("className") == class_name else []
    return here + spans_with_class(props.get("children"), class_name)


def _callback_spec(output_contains: str) -> dict[str, object]:
    """The registration record for the callback writing `output_contains`.

    Reaches into `dash._callback` because `app._callback_list` is only populated
    once the server starts, and starting a server to read a flag would move a
    one-millisecond assertion into the browser layer. Fails with the available
    outputs rather than a KeyError if Dash changes where this lives.
    """
    for spec in GLOBAL_CALLBACK_LIST:
        if output_contains in str(spec["output"]):
            return spec
    raise AssertionError(
        f"no callback registered for {output_contains!r}; "
        f"registered: {[str(s['output']) for s in GLOBAL_CALLBACK_LIST]}"
    )


class TestPanelShape:
    def test_the_panel_is_an_eight_tuple_with_the_original_seven_types_unmoved(self) -> None:
        result = update_dashboard(DEFAULT_RANGE)

        assert len(result) == 8
        assert isinstance(result[TOTAL], str)
        assert isinstance(result[MEAN], str)
        assert isinstance(result[DAYS], str)
        assert hasattr(result[FIGURE], "layout")  # a plotly Figure, not a dict
        assert isinstance(result[DESCRIPTION], str)
        assert isinstance(result[BANNER_TEXT], str)
        assert isinstance(result[BANNER_HIDDEN], bool)

    def test_the_registered_output_order_matches_the_documented_indices(self) -> None:
        # The failure this catches is invisible to every positional test in this
        # file: inserting the new Output second instead of last would put the
        # comparison spans in the Total card, and each of the other values one
        # card to the left, while every assertion here still passed.
        raw = str(_callback_spec("stat-change.children")["output"])
        outputs = [part for part in raw.strip(".").split("...") if part]

        assert len(outputs) == 8, f"could not parse the output list from {raw!r}"
        assert outputs == EXPECTED_OUTPUT_ORDER

    def test_the_panel_callback_still_fires_on_initial_load(self) -> None:
        # prevent_initial_call here would leave all four cards showing the layout's
        # em dash placeholder until the user touched the dropdown, which looks
        # exactly like a failed load.
        assert _callback_spec("stat-change.children")["prevent_initial_call"] is False

    def test_the_range_store_is_not_written_before_the_user_picks_a_range(self) -> None:
        assert _callback_spec("range-store.data")["prevent_initial_call"] is True


class TestChangeCardType:
    def test_the_change_card_is_spans_on_the_populated_path(self) -> None:
        children = update_dashboard(DEFAULT_RANGE)[CHANGE]

        assert isinstance(children, list)
        assert children, "the card must never render empty"
        assert all(isinstance(child, html.Span) for child in children)

    def test_the_change_card_is_spans_on_the_undefined_path(self) -> None:
        # The type must not switch on whether a percentage exists: prose is still
        # two spans, because the hidden sentence has to go somewhere.
        children = update_dashboard(90)[CHANGE]

        assert isinstance(children, list)
        assert all(isinstance(child, html.Span) for child in children)

    def test_the_change_card_is_a_plain_string_on_the_failure_path(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def explode() -> pd.DataFrame:
            raise DataUnavailable("source is unreachable")

        monkeypatch.setattr(app_module, "load_sales", explode)
        children = update_dashboard(DEFAULT_RANGE)[CHANGE]

        assert isinstance(children, str)
        assert children == EM_DASH


class TestFailurePath:
    @pytest.fixture(autouse=True)
    def _break_the_source(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def explode() -> pd.DataFrame:
            raise DataUnavailable("source is unreachable")

        monkeypatch.setattr(app_module, "load_sales", explode)

    def test_all_four_cards_including_the_change_card_are_the_bare_em_dash(self) -> None:
        # The error state has to stay distinguishable from every prose state: the
        # em dash is full size in --ink on the shared baseline, the prose is
        # smaller and muted. Rendering prose here would send a user looking for a
        # data problem that does not exist.
        result = update_dashboard(DEFAULT_RANGE)

        assert result[TOTAL] == EM_DASH
        assert result[MEAN] == EM_DASH
        assert result[DAYS] == EM_DASH
        assert result[CHANGE] == EM_DASH
        assert ord(result[CHANGE]) == 0x2014
        assert len(result[CHANGE]) == 1

    def test_the_failure_path_renders_neither_prose_string_and_no_percentage(self) -> None:
        change = update_dashboard(DEFAULT_RANGE)[CHANGE]

        assert NO_PRIOR_DATA_TEXT not in change
        assert NONPOSITIVE_PRIOR_TEXT not in change
        assert "%" not in change
        for glyph in (UP_GLYPH, DOWN_GLYPH, FLAT_GLYPH):
            assert glyph not in change

    def test_the_failure_path_carries_no_hidden_sentence_to_announce(self) -> None:
        # Spans here would put a sentence about the comparison beside a card that
        # is reporting a failed load.
        change = update_dashboard(DEFAULT_RANGE)[CHANGE]

        assert spans_with_class(change, "visually-hidden") == []
        assert spans_with_class(change, "stat-change-glyph") == []
        assert accessible_text(change) == EM_DASH

    def test_the_figcaption_states_the_failure_and_appends_no_comparison(self) -> None:
        description = update_dashboard(DEFAULT_RANGE)[DESCRIPTION]

        assert "unavailable" in description
        assert "no comparison is available" not in description
        assert "versus the previous" not in description
        assert "Total revenue is" not in description

    def test_the_banner_carries_the_reason(self) -> None:
        result = update_dashboard(DEFAULT_RANGE)

        assert result[BANNER_HIDDEN] is False
        assert "source is unreachable" in result[BANNER_TEXT]


class TestPopulatedChangeCard:
    def test_the_card_is_an_aria_hidden_run_followed_by_the_hidden_sentence(self) -> None:
        children = update_dashboard(DEFAULT_RANGE)[CHANGE]

        assert len(children) == 2
        assert _props(children[0])["aria-hidden"] == "true"
        assert _props(children[1])["className"] == "visually-hidden"
        assert "aria-hidden" not in _props(children[1])

    def test_the_visible_run_is_the_formatted_string_with_the_glyph_in_its_own_span(self) -> None:
        comparison = compare_to_previous(sample_frame(90), DEFAULT_RANGE)
        children = update_dashboard(DEFAULT_RANGE)[CHANGE]
        glyph_spans = spans_with_class(children, "stat-change-glyph")

        assert rendered_text(children[0]) == format_change(comparison)
        assert len(glyph_spans) == 1
        assert rendered_text(glyph_spans[0]) in {UP_GLYPH, DOWN_GLYPH, FLAT_GLYPH}

    def test_the_hidden_span_carries_the_full_announced_sentence_untruncated(self) -> None:
        comparison = compare_to_previous(sample_frame(90), DEFAULT_RANGE)
        children = update_dashboard(DEFAULT_RANGE)[CHANGE]
        hidden = spans_with_class(children, "visually-hidden")

        assert len(hidden) == 1
        assert rendered_text(hidden[0]) == describe_change(comparison, DEFAULT_RANGE)
        assert rendered_text(hidden[0]).endswith(f"versus the previous {DEFAULT_RANGE} days.")

    def test_the_decorative_glyph_never_reaches_the_accessible_text(self) -> None:
        # The glyphs announce inconsistently or not at all, so the whole visible
        # run is aria-hidden and the sentence stands in for it. A screen reader
        # must hear one clean sentence, not the number twice.
        comparison = compare_to_previous(sample_frame(90), DEFAULT_RANGE)
        children = update_dashboard(DEFAULT_RANGE)[CHANGE]

        assert accessible_text(children) == describe_change(comparison, DEFAULT_RANGE)
        for glyph in (UP_GLYPH, DOWN_GLYPH, FLAT_GLYPH, MINUS_SIGN, EM_DASH):
            assert glyph not in accessible_text(children)
        assert "%" not in accessible_text(children)
        # The glyph is on the page, just not in the accessible text.
        assert any(g in rendered_text(children) for g in (UP_GLYPH, DOWN_GLYPH, FLAT_GLYPH))

    def test_the_accessible_text_is_not_a_duplicate_of_the_visible_run(self) -> None:
        children = update_dashboard(DEFAULT_RANGE)[CHANGE]

        assert accessible_text(children) != rendered_text(children[0])
        assert len(accessible_text(children)) > len(rendered_text(children[0]))


class TestUndefinedChangeCard:
    def test_the_ninety_day_range_on_the_shipped_sample_data_shows_no_prior_data(self) -> None:
        # The real first-load state of "Last 90 days": the sample data is 90 days,
        # so nothing at all precedes it. It has to look deliberate, not broken.
        children = update_dashboard(90)[CHANGE]
        visible = spans_with_class(children, "stat-change-text")

        assert len(visible) == 1
        assert rendered_text(visible[0]) == NO_PRIOR_DATA_TEXT
        assert _props(visible[0])["aria-hidden"] == "true"

    def test_the_no_prior_data_card_is_not_the_error_state_and_not_a_zero(self) -> None:
        children = update_dashboard(90)[CHANGE]
        text = rendered_text(children)

        assert EM_DASH not in text
        assert "0.0%" not in text
        assert "%" not in text
        assert NONPOSITIVE_PRIOR_TEXT not in text

    def test_the_no_prior_data_card_still_announces_its_own_sentence(self) -> None:
        children = update_dashboard(90)[CHANGE]

        assert accessible_text(children) == (
            "No data for the previous 90 days, so no comparison is available."
        )

    def test_the_no_prior_data_card_carries_no_glyph_span(self) -> None:
        # The glyph span exists only for the three directional symbols; an empty
        # one here would apply the symbol font to nothing.
        assert spans_with_class(update_dashboard(90)[CHANGE], "stat-change-glyph") == []


class TestNonPositivePriorPath:
    @pytest.fixture(autouse=True)
    def _prior_window_nets_a_loss(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(app_module, "load_sales", negative_prior_frame)

    def test_a_negative_prior_window_renders_the_prose_not_an_inverted_decrease(self) -> None:
        # The callback-level end-to-end of the reported defect: -350 against +700
        # is the largest possible improvement, and it must not reach the card as
        # a decrease of any size.
        children = update_dashboard(7)[CHANGE]
        text = rendered_text(children)

        assert text.startswith(NONPOSITIVE_PRIOR_TEXT)
        assert NO_PRIOR_DATA_TEXT not in text
        assert "300" not in text
        assert "%" not in text
        assert DOWN_GLYPH not in text
        assert MINUS_SIGN not in text

    def test_the_hidden_sentence_says_what_the_prior_total_was(self) -> None:
        assert accessible_text(update_dashboard(7)[CHANGE]) == (
            "Total revenue for the previous 7 days was $0 or less, so no comparison is available."
        )

    def test_the_hidden_sentence_never_announces_a_direction(self) -> None:
        announced = accessible_text(update_dashboard(7)[CHANGE])

        assert "Down" not in announced
        assert "Up" not in announced
        assert "percent" not in announced

    def test_the_figcaption_sentence_is_byte_identical_to_the_card_sentence(self) -> None:
        # One constant, used twice. The caption needs no "Total revenue is…"
        # rewrite here, because this sentence already leads with its subject.
        result = update_dashboard(7)
        card_sentence = accessible_text(result[CHANGE])

        assert result[DESCRIPTION].endswith(f" {card_sentence}")

    def test_the_other_three_cards_still_carry_their_numbers(self) -> None:
        # A prior window that cannot serve as a base says nothing about the
        # current one: only the comparison card goes to prose.
        result = update_dashboard(7)

        assert result[TOTAL] == "$700"
        assert result[MEAN] == "$100"
        assert result[DAYS] == "7"
        assert result[BANNER_HIDDEN] is True


class TestFigcaption:
    def test_the_comparison_sentence_is_appended_after_exactly_one_space(self) -> None:
        window = filter_by_days(sample_frame(90), DEFAULT_RANGE)
        base = app_module.describe_figure(window, DEFAULT_RANGE)
        description = update_dashboard(DEFAULT_RANGE)[DESCRIPTION]

        assert description.startswith(base)
        appended = description.removeprefix(base)
        assert appended[0] == chr(0x0020)
        assert appended[1] != chr(0x0020)
        assert appended.startswith(" Total revenue is ")
        assert appended.endswith(f"versus the previous {DEFAULT_RANGE} days.")

    def test_the_appended_sentence_names_the_selected_range(self) -> None:
        assert update_dashboard(7)[DESCRIPTION].endswith("versus the previous 7 days.")

    def test_the_ninety_day_caption_appends_the_no_prior_data_sentence(self) -> None:
        assert update_dashboard(90)[DESCRIPTION].endswith(
            " There is no data for the previous 90 days, so no comparison is available."
        )

    def test_nothing_is_appended_when_the_range_is_empty(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The caption already says there is no data; a comparison sentence on top
        # of it would contradict itself.
        monkeypatch.setattr(app_module, "load_sales", empty_frame)
        description = update_dashboard(DEFAULT_RANGE)[DESCRIPTION]

        assert description == f"Revenue chart. No data in the last {DEFAULT_RANGE} days."
        assert "no comparison is available" not in description
        assert "versus the previous" not in description


class TestEmptyRange:
    @pytest.fixture(autouse=True)
    def _no_rows_at_all(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(app_module, "load_sales", empty_frame)

    def test_the_empty_range_is_not_the_error_state(self) -> None:
        # Empty means the query worked. Collapsing the two would tell a user their
        # data is broken when it is merely absent.
        result = update_dashboard(DEFAULT_RANGE)

        assert result[BANNER_HIDDEN] is True
        assert result[BANNER_TEXT] == ""
        assert result[TOTAL] == "$0"
        assert result[DAYS] == "0"

    def test_the_change_card_is_prose_spans_not_the_em_dash(self) -> None:
        children = update_dashboard(DEFAULT_RANGE)[CHANGE]

        assert isinstance(children, list)
        assert rendered_text(children).startswith(NO_PRIOR_DATA_TEXT)
        assert EM_DASH not in rendered_text(children)

    def test_the_empty_range_announces_the_no_rows_sentence(self) -> None:
        assert accessible_text(update_dashboard(DEFAULT_RANGE)[CHANGE]) == (
            f"No data for the previous {DEFAULT_RANGE} days, so no comparison is available."
        )


class TestNoPerUserStateLeaks:
    def test_repeated_calls_with_different_ranges_do_not_contaminate_each_other(self) -> None:
        first = update_dashboard(7)
        update_dashboard(90)
        again = update_dashboard(7)

        assert again[DESCRIPTION] == first[DESCRIPTION]
        assert rendered_text(again[CHANGE]) == rendered_text(first[CHANGE])

    def test_concurrent_calls_each_get_their_own_range(self) -> None:
        # Dash serves concurrent users from one process, so a module-level cache
        # or a shared mutable default would hand one user another user's range.
        # Single-threaded tests cannot see that.
        ranges = [7, 30, 90] * 6
        expected = {days: update_dashboard(days) for days in (7, 30, 90)}

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(update_dashboard, ranges))

        for days, result in zip(ranges, results, strict=True):
            assert result[DAYS] == expected[days][DAYS]
            assert result[DESCRIPTION] == expected[days][DESCRIPTION]
            assert accessible_text(result[CHANGE]) == accessible_text(expected[days][CHANGE])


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
