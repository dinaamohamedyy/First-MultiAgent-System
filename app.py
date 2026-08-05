"""Dash entry point.

Callbacks here stay thin on purpose: parse the input, call a pure function from
`transforms`, return. The logic worth testing lives in modules that import
without a server, and `server` is exported for gunicorn.
"""

from __future__ import annotations

import logging

from dash import Dash, Input, Output, callback, dcc, html
from plotly.graph_objects import Figure

import theme  # noqa: F401  — registers the Plotly template on import
from data import DataUnavailable, empty_frame, load_sales
from transforms import (
    Comparison,
    build_revenue_figure,
    change_parts,
    compare_to_previous,
    describe_change,
    describe_figure,
    filter_by_days,
    format_change,
    summarize,
)

logging.basicConfig(level=logging.INFO)
LOGGER = logging.getLogger(__name__)

RANGE_OPTIONS = [
    {"label": "Last 7 days", "value": 7},
    {"label": "Last 30 days", "value": 30},
    {"label": "Last 90 days", "value": 90},
]
DEFAULT_RANGE = 30

# The comparison card's children are spans, not a string, on every path except
# the error one — which is the bare em dash the other three cards use.
ChangeValue = str | list[html.Span]
# Index 7 is appended after the original seven so the existing positional
# unpacking in the test suite keeps its meaning.
Panel = tuple[str, str, str, Figure, str, str, bool, ChangeValue]

app = Dash(__name__, title="Revenue dashboard")

# Exported for gunicorn: `gunicorn app:server`. The Dash dev server never
# serves production.
server = app.server


def _stat(label: str, value_id: str) -> html.Div:
    return html.Div(
        className="stat",
        children=[
            html.P(label, className="stat-label"),
            html.P("—", id=value_id, className="stat-value"),
        ],
    )


def change_value_children(comparison: Comparison, days: int) -> list[html.Span]:
    """The comparison card's contents: an aria-hidden visible run, then the sentence.

    The visible run is hidden from assistive tech in full and the visually-hidden
    span is the sole accessible text, so a screen reader hears one clean sentence
    instead of the number twice. The glyph gets its own span only so the symbol
    font applies to it without pulling the digits out of tabular figures.

    The glyph and the number arrive pre-split from `transforms.change_parts`, so
    this builds the two spans by concatenation and never has to slice a prefix
    back off a string another module formatted.

    Dash accepts aria-* as wildcard props at runtime, but the generated stubs
    only declare the named ones.
    """
    parts = change_parts(comparison)
    announced = html.Span(describe_change(comparison, days), className="visually-hidden")

    if parts is None:
        # Prose, not a number: quieter and smaller, and deliberately unlike both
        # the em dash of the error state and any form of "0%". Both prose cases —
        # no prior rows, and a prior total that cannot serve as a base — share
        # this treatment; `format_change` picks which sentence.
        return [
            html.Span(
                format_change(comparison),
                className="stat-change-text",
                **{"aria-hidden": "true"},  # type: ignore[arg-type]
            ),
            announced,
        ]

    glyph, number = parts
    return [
        html.Span(
            [html.Span(glyph, className="stat-change-glyph"), number],
            **{"aria-hidden": "true"},  # type: ignore[arg-type]
        ),
        announced,
    ]


app.layout = html.Main(
    className="page",
    children=[
        html.Header(
            className="page-header",
            children=[
                html.H1("Revenue"),
                html.Label("Date range", htmlFor="range-select", className="visually-hidden"),
                dcc.Dropdown(
                    id="range-select",
                    options=RANGE_OPTIONS,
                    value=DEFAULT_RANGE,
                    clearable=False,
                    className="range-select",
                ),
            ],
        ),
        # Persists the chosen range across a reload within the same tab session,
        # which is what the spec asks for. `local` would outlive the session and
        # `memory` would not survive the reload at all.
        dcc.Store(id="range-store", storage_type="session"),
        html.Div(id="error-banner", className="error-banner", role="alert", hidden=True),
        html.Section(
            className="stat-row",
            children=[
                # Change sits second: it is a modifier on Total, and the two are
                # read as one sentence. This order also pairs correctly when the
                # row wraps to 2×2.
                _stat("Total", "stat-total"),
                _stat("Change vs previous period", "stat-change"),
                _stat("Daily average", "stat-mean"),
                _stat("Days covered", "stat-days"),
            ],
        ),
        dcc.Loading(
            type="default",
            children=html.Figure(
                className="chart",
                children=[
                    dcc.Graph(id="revenue-chart", config={"displayModeBar": False}),
                    # Screen-reader only: an SVG chart announces nothing on its own.
                    # Dash accepts aria-* as wildcard props at runtime, but the
                    # generated stubs only declare the named ones.
                    html.Figcaption(
                        id="chart-description",
                        className="visually-hidden",
                        **{"aria-live": "polite"},  # type: ignore[arg-type]
                    ),
                ],
            ),
        ),
    ],
)


@callback(
    Output("stat-total", "children"),
    Output("stat-mean", "children"),
    Output("stat-days", "children"),
    Output("revenue-chart", "figure"),
    Output("chart-description", "children"),
    Output("error-banner", "children"),
    Output("error-banner", "hidden"),
    # Appended last on purpose: the existing outputs keep their indices.
    Output("stat-change", "children"),
    Input("range-select", "value"),
)
def update_dashboard(days: int) -> Panel:
    """Recompute the whole panel for the selected range.

    A load failure returns a populated error banner rather than an empty chart:
    "no data" and "broken" are different states and must look different.
    """
    try:
        frame = load_sales()
    except DataUnavailable as exc:
        LOGGER.exception("data load failed")
        return (
            "—",
            "—",
            "—",
            build_revenue_figure(empty_frame()),
            "Revenue chart unavailable: the data could not be loaded.",
            f"Could not load revenue data: {exc}",
            False,
            # The load failed, so there is nothing to compare: the bare em dash,
            # exactly like the other three cards.
            "—",
        )

    window = filter_by_days(frame, days)
    stats = summarize(window)
    comparison = compare_to_previous(frame, days)
    return (
        f"${stats['total']:,.0f}",
        f"${stats['mean']:,.0f}",
        str(stats["days"]),
        build_revenue_figure(window),
        describe_figure(window, days, comparison),
        "",
        True,
        change_value_children(comparison, days),
    )


@callback(
    Output("range-store", "data"),
    Input("range-select", "value"),
    prevent_initial_call=True,
)
def persist_range(days: int) -> int:
    """Remember the range so a reload restores it instead of snapping to default."""
    return days


if __name__ == "__main__":
    # Development only. debug=True exposes a console that executes code.
    app.run(debug=True, port=8050)
