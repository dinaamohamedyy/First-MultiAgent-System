"""Pure transforms behind the dashboard's callbacks.

Every callback in `app.py` stays thin and delegates here. That is deliberate:
these functions are importable and testable with no server and no browser, which
is where the bulk of the test suite belongs.

Nothing in this module reads global state, touches the network, or knows that
Dash exists.
"""

from __future__ import annotations

from typing import TypedDict

import pandas as pd
import plotly.graph_objects as go

from theme import TEMPLATE_NAME


class Summary(TypedDict):
    total: float
    mean: float
    days: int


def filter_by_days(frame: pd.DataFrame, days: int) -> pd.DataFrame:
    """Rows within the trailing `days` window, counted from the latest date present.

    Anchored to the data's own maximum rather than to today, so the result does
    not change with the wall clock and tests stay deterministic.
    """
    if days < 1:
        raise ValueError(f"days must be >= 1, got {days}")
    if frame.empty:
        return frame.copy()

    cutoff = frame["date"].max() - pd.Timedelta(days=days - 1)
    window: pd.DataFrame = frame.loc[frame["date"] >= cutoff]
    return window.reset_index(drop=True)


def summarize(frame: pd.DataFrame) -> Summary:
    """Headline numbers for the stat row. Empty input yields zeros, not NaN."""
    if frame.empty:
        return Summary(total=0.0, mean=0.0, days=0)

    revenue = frame["revenue"].dropna()
    if revenue.empty:
        return Summary(total=0.0, mean=0.0, days=int(frame["date"].nunique()))

    return Summary(
        total=float(revenue.sum()),
        mean=float(revenue.mean()),
        days=int(frame["date"].nunique()),
    )


def build_revenue_figure(frame: pd.DataFrame) -> go.Figure:
    """Revenue over time.

    An empty frame returns a figure carrying an explicit message rather than a
    blank plot, so the empty state is never mistaken for a failed one.
    """
    figure = go.Figure()

    if frame.empty:
        figure.add_annotation(
            text="No data in this range",
            showarrow=False,
            font={"size": 14},
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
        )
        figure.update_layout(
            template=TEMPLATE_NAME,
            xaxis={"visible": False},
            yaxis={"visible": False},
        )
        return figure

    # A single point renders as an invisible line, so mark points explicitly.
    mode = "lines+markers" if len(frame) > 1 else "markers"
    figure.add_trace(
        go.Scatter(
            x=frame["date"],
            y=frame["revenue"],
            mode=mode,
            name="Revenue",
            hovertemplate="%{x|%d %b}<br>%{y:$,.0f}<extra></extra>",
        )
    )
    figure.update_layout(
        template=TEMPLATE_NAME,
        yaxis={"title": "Revenue", "tickprefix": "$"},
        xaxis={"title": ""},
    )
    return figure


def describe_figure(frame: pd.DataFrame, days: int) -> str:
    """The text alternative announced for the chart.

    A screen reader gets nothing from an SVG, so the trend is stated in words.
    """
    if frame.empty:
        return f"Revenue chart. No data in the last {days} days."

    summary = summarize(frame)
    first = float(frame["revenue"].iloc[0])
    last = float(frame["revenue"].iloc[-1])
    direction = "rose" if last > first else "fell" if last < first else "held flat"
    return (
        f"Revenue chart covering {summary['days']} days. "
        f"Total ${summary['total']:,.0f}, daily average ${summary['mean']:,.0f}. "
        f"Revenue {direction} from ${first:,.0f} to ${last:,.0f}."
    )
