"""The named Plotly template every chart shares.

Registered once at import so no chart styles itself. Values mirror the tokens in
`assets/style.css` — change both together or the charts drift from the page.
"""

from __future__ import annotations

import plotly.graph_objects as go
import plotly.io as pio

TEMPLATE_NAME = "dashboard"

# Categorical sequence. Distinguishable in both common forms of colour-vision
# deficiency; never the only carrier of meaning.
SERIES_COLORS = ("#2f6f9f", "#c26a3d", "#4e8b6a", "#8a6ba8")

INK = "#1c2733"
MUTED = "#5d6b7a"
GRID = "#dfe4ea"


def _build() -> go.layout.Template:
    return go.layout.Template(
        layout=go.Layout(
            colorway=list(SERIES_COLORS),
            font={"family": "system-ui, -apple-system, Segoe UI, sans-serif", "color": INK},
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            margin={"l": 56, "r": 24, "t": 32, "b": 48},
            xaxis={"gridcolor": GRID, "zeroline": False, "tickfont": {"color": MUTED}},
            yaxis={"gridcolor": GRID, "zeroline": False, "tickfont": {"color": MUTED}},
            hoverlabel={"bgcolor": "white", "font": {"color": INK}},
            legend={"orientation": "h", "y": -0.2},
        )
    )


def register() -> None:
    pio.templates[TEMPLATE_NAME] = _build()


register()
