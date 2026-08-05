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
from transforms import build_revenue_figure, describe_figure, filter_by_days, summarize

logging.basicConfig(level=logging.INFO)
LOGGER = logging.getLogger(__name__)

RANGE_OPTIONS = [
    {"label": "Last 7 days", "value": 7},
    {"label": "Last 30 days", "value": 30},
    {"label": "Last 90 days", "value": 90},
]
DEFAULT_RANGE = 30

Panel = tuple[str, str, str, Figure, str, str, bool]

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
                _stat("Total", "stat-total"),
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
        )

    window = filter_by_days(frame, days)
    stats = summarize(window)
    return (
        f"${stats['total']:,.0f}",
        f"${stats['mean']:,.0f}",
        str(stats["days"]),
        build_revenue_figure(window),
        describe_figure(window, days),
        "",
        True,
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
