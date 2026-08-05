"""Pure transforms behind the dashboard's callbacks.

Every callback in `app.py` stays thin and delegates here. That is deliberate:
these functions are importable and testable with no server and no browser, which
is where the bulk of the test suite belongs.

Nothing in this module reads global state, touches the network, or knows that
Dash exists.
"""

from __future__ import annotations

import math
from typing import TypedDict

import pandas as pd
import plotly.graph_objects as go

from theme import TEMPLATE_NAME


class Summary(TypedDict):
    total: float
    mean: float
    days: int


class Comparison(TypedDict):
    """Current window against the one immediately before it.

    `change_pct` is stored *already rounded* to one decimal, and `direction` is
    derived from that same rounded value — never from the raw one. A +0.04%
    change must render as `▬ 0.0%`, not `▲ +0.0%`, so the glyph and the digits
    can never contradict each other.

    `direction` takes five values. Three carry a number — "up", "down", "flat" —
    and two are the undefined cases, which render as prose and set `change_pct`
    to None:

    - "none": the prior window has no rows at all → `No prior data`.
    - "nonpositive": the prior window has rows, but its total is not strictly
      positive (or is not finite) → `Prior total $0 or less`.

    The two undefined cases are separate values rather than one shared "none"
    because they render different strings, on screen and to a screen reader, and
    callers must be able to tell them apart. `No prior data` used for a window
    that *has* rows would assert something false about the data.
    """

    current: float
    previous: float
    change_pct: float | None
    direction: str


# Direction is never carried by colour — the spec is explicit about that — so
# the glyph and the sign are the whole signal.
CHANGE_GLYPHS = {"up": "▲", "down": "▼", "flat": "▬"}  # U+25B2, U+25BC, U+25AC
MINUS_SIGN = "−"  # U+2212, not a hyphen: same advance width as a digit.

# The two prose renderings. Both are statements of fact, not failures, and they
# are never swapped for each other: the split is whether the prior window has
# rows, never the sign of its total.
NO_PRIOR_DATA = "No prior data"
NONPOSITIVE_PRIOR = "Prior total $0 or less"

# One constant, used twice: the card's hidden sentence and the figcaption's
# appended sentence are byte-identical here. It already leads with its subject,
# so it needs no "Total revenue is…" rewrite for the caption, and writing it out
# in two places is how the two copies drift apart.
NONPOSITIVE_PRIOR_SENTENCE = (
    "Total revenue for the previous {days} days was $0 or less, so no comparison is available."
)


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


def previous_window(frame: pd.DataFrame, days: int) -> pd.DataFrame:
    """The `days`-long window immediately before the one `filter_by_days` returns.

    Takes the *full* frame, not a pre-filtered window, and anchors to the same
    `frame["date"].max()` that `filter_by_days` uses — never to the wall clock.
    Current is `[max − (days − 1), max]`, prior is `[max − (2·days − 1), max − days]`,
    so the two never overlap.
    """
    if days < 1:
        raise ValueError(f"days must be >= 1, got {days}")
    if frame.empty:
        return frame.copy()

    anchor = frame["date"].max()
    start = anchor - pd.Timedelta(days=2 * days - 1)
    end = anchor - pd.Timedelta(days=days)
    window: pd.DataFrame = frame.loc[(frame["date"] >= start) & (frame["date"] <= end)]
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


def compare_to_previous(frame: pd.DataFrame, days: int) -> Comparison:
    """Total revenue in the current window against the prior one, as a percentage.

    Takes the full frame plus the range length, so both windows are cut from the
    same anchor. State selection keys on the *prior* window first, before any
    division, which keeps `inf`, `nan` and ZeroDivisionError off the page — and,
    more importantly, keeps an inverted direction unreachable.

    Three branches, in order:

    1. The prior window has no rows → "none".
    2. It has rows but its total is not a usable base → "nonpositive". No
       percentage is computed at all.
    3. Otherwise compute, round to one decimal, and pick up / down / flat.

    The split between 1 and 2 is *whether the prior window has rows*, never the
    sign of its total, so a window whose rows cancel to $0.00 is "nonpositive":
    it has prior data, so `No prior data` would be false there.
    """
    prior = previous_window(frame, days)
    current = summarize(filter_by_days(frame, days))["total"]
    previous = summarize(prior)["total"]

    # Branch 1. Row count, not the total: an all-NaN prior window sums to 0.0 but
    # it still *has* rows, so it belongs in branch 2.
    if len(prior) == 0:
        return Comparison(current=current, previous=previous, change_pct=None, direction="none")

    # Branch 2. The test is `previous > 0` — strictly positive — never `!= 0`.
    # Dividing by a negative flips the sign of the ratio, so a prior of -100
    # against a current of +200 computes -300.0 and would render "▼ −300.0%" for
    # the largest possible improvement. Guarding the base makes that unreachable,
    # because dividing by a positive number preserves the sign of the difference.
    #
    # Written as a negated `>` on purpose: every comparison with NaN is False, so
    # `not (previous > 0)` catches a NaN total without a separate test. `inf`
    # does compare True against 0, so finiteness is checked alongside it.
    if not (previous > 0) or not math.isfinite(previous):
        return Comparison(
            current=current, previous=previous, change_pct=None, direction="nonpositive"
        )

    change = round((current - previous) / previous * 100, 1)
    if change > 0:
        direction = "up"
    elif change < 0:
        direction = "down"
    else:
        # Rounding a tiny negative change yields -0.0; normalise it so the flat
        # form never formats as "-0.0%".
        change = 0.0
        direction = "flat"

    return Comparison(current=current, previous=previous, change_pct=change, direction=direction)


def change_parts(comparison: Comparison) -> tuple[str, str] | None:
    """The visible numeric run split in two: the glyph, then everything after it.

    None when the card renders prose instead, which is the caller's signal to use
    `format_change` and the prose treatment.

    This exists so the layout can *concatenate* the two spans the spec's markup
    asks for instead of formatting the whole string and slicing the glyph back
    off it. Un-concatenating couples the layout to the internal shape of a string
    this module built: if the glyph ever stopped leading, the slice would
    silently duplicate or drop text with nothing failing.

    The remainder keeps its leading U+0020, so `"".join(parts)` is exactly
    `format_change(comparison)` — an invariant `format_change` itself relies on.
    """
    change = comparison["change_pct"]
    glyph = CHANGE_GLYPHS.get(comparison["direction"])
    if change is None or glyph is None:
        return None

    if comparison["direction"] == "up":
        return glyph, f" +{abs(change):,.1f}%"
    if comparison["direction"] == "down":
        return glyph, f" {MINUS_SIGN}{abs(change):,.1f}%"
    return glyph, f" {abs(change):,.1f}%"


def format_change(comparison: Comparison) -> str:
    """The visible string for the comparison card.

    The two undefined cases are prose, not numbers: they state a fact rather than
    signalling a failure, and must never render as "0%", "n/a" or an empty card.
    They render identically but say different things, and are chosen by
    `direction` alone — `change_pct` is None for both.
    """
    parts = change_parts(comparison)
    if parts is None:
        if comparison["direction"] == "nonpositive":
            return NONPOSITIVE_PRIOR
        return NO_PRIOR_DATA
    return "".join(parts)


def describe_change(comparison: Comparison, days: int) -> str:
    """The card's hidden sentence, and the only accessible text it carries.

    The glyphs announce inconsistently or not at all, so the visible run is
    `aria-hidden` and this sentence stands in for it. It is not a live region:
    it is read when the user reaches the card, never on mutation.
    """
    change = comparison["change_pct"]
    direction = comparison["direction"]
    # Checked before the None guard: both undefined cases have change_pct None,
    # and shortening this one to the no-rows sentence would leave a screen-reader
    # user unable to tell them apart.
    if direction == "nonpositive":
        return NONPOSITIVE_PRIOR_SENTENCE.format(days=days)
    if change is None or direction == "none":
        return f"No data for the previous {days} days, so no comparison is available."
    if direction == "up":
        return f"Up {abs(change):,.1f} percent versus the previous {days} days."
    if direction == "down":
        return f"Down {abs(change):,.1f} percent versus the previous {days} days."
    return f"Unchanged versus the previous {days} days."


def _caption_change_sentence(comparison: Comparison, days: int) -> str:
    """The comparison sentence appended to the chart's figcaption."""
    change = comparison["change_pct"]
    direction = comparison["direction"]
    # The same constant the card's hidden span uses, byte for byte: it already
    # leads with its subject, so the caption needs no "Total revenue is…" rewrite.
    if direction == "nonpositive":
        return NONPOSITIVE_PRIOR_SENTENCE.format(days=days)
    if change is None or direction == "none":
        return f"There is no data for the previous {days} days, so no comparison is available."
    if direction == "up":
        return f"Total revenue is up {abs(change):,.1f} percent versus the previous {days} days."
    if direction == "down":
        return f"Total revenue is down {abs(change):,.1f} percent versus the previous {days} days."
    return f"Total revenue is unchanged versus the previous {days} days."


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


def describe_figure(frame: pd.DataFrame, days: int, comparison: Comparison | None = None) -> str:
    """The text alternative announced for the chart.

    A screen reader gets nothing from an SVG, so the trend is stated in words.

    `comparison` is optional so the two-argument callers keep working. When it is
    supplied the comparison joins this caption — which is already
    `aria-live="polite"` and already fires on exactly the change that moves the
    number — rather than getting a second live region that would announce the
    same fact twice. Nothing is appended on the empty path: the caption already
    says there is no data.
    """
    if frame.empty:
        return f"Revenue chart. No data in the last {days} days."

    summary = summarize(frame)
    first = float(frame["revenue"].iloc[0])
    last = float(frame["revenue"].iloc[-1])
    direction = "rose" if last > first else "fell" if last < first else "held flat"
    description = (
        f"Revenue chart covering {summary['days']} days. "
        f"Total ${summary['total']:,.0f}, daily average ${summary['mean']:,.0f}. "
        f"Revenue {direction} from ${first:,.0f} to ${last:,.0f}."
    )
    if comparison is None:
        return description
    return f"{description} {_caption_change_sentence(comparison, days)}"
