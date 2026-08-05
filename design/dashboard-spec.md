# Revenue dashboard — design spec

The baseline spec `dashboard-dev` builds against. Owned by `ux-designer`; no
other agent writes in `design/`.

## Goal

One question, answered above the fold: **is revenue trending up or down, and by
how much, over a range the user picks.**

## Layout

Single column, max width 1100px, centred.

1. **Header** — title left, range selector right. Wraps to two rows below 640px.
2. **Error banner** — full width, directly under the header, hidden unless the
   load failed.
3. **Stat row** — three equal cards: Total, Daily average, Days covered.
4. **Chart** — revenue over time, filling the remaining width.

### Breakpoints

| Name | Width | Change |
|---|---|---|
| mobile | < 640px | stat row collapses to one column; header wraps |
| default | ≥ 640px | three-column stat row |

## States

Each data region specifies all five. The build is not done until every one
renders.

| State | Stat row | Chart | Banner |
|---|---|---|---|
| Loading | previous values, dimmed by `dcc.Loading` | spinner overlay | hidden |
| Populated | formatted values | series with points | hidden |
| Empty (range has no rows) | zeros | "No data in this range" inside the plot | hidden |
| Error (load failed) | em dash `—` | empty-state figure | **visible**, with the reason |
| Single data point | real values | marker only, no line | hidden |

Empty and error must never look alike. Empty means the query worked; error means
it did not, and the user needs to know which.

## Persistence

The selected range survives a reload **within the same tab session** and resets
in a new one. That is `storage_type="session"` — `local` outlives the session,
`memory` does not survive the reload.

## Visual system

Tokens live in `assets/style.css` as custom properties and are mirrored in
`theme.py` for charts. Light and dark are both supported via
`prefers-color-scheme`.

| Role | Light | Dark |
|---|---|---|
| ink | `#1c2733` | `#e8edf3` |
| muted | `#5d6b7a` | `#9aa8b8` |
| surface | `#ffffff` | `#1b2129` |
| page | `#f5f7fa` | `#12161c` |
| accent | `#2f6f9f` | `#6ea8d8` |
| danger | `#9f3a2f` | `#f0a79c` |

Spacing scale: 0.5 / 1 / 1.5 / 2.5rem. Radius: 10px.

Stat values use tabular figures so the number does not jitter as it changes.

## Charts

- **Mark**: line with visible markers. The question is direction over time, which
  is what a line answers; markers keep a one-point series from vanishing.
- **Template**: the registered `dashboard` Plotly template. No chart styles
  itself.
- **Series colours**: `#2f6f9f`, `#c26a3d`, `#4e8b6a`, `#8a6ba8` — distinguishable
  under common colour-vision deficiency.
- **Tooltip**: date and value, formatted as currency.
- **Legend**: horizontal, below the plot.
- **Empty series**: annotation centred in the plot area, axes hidden.

## Accessibility

Requirements, not suggestions. A gap here is a blocking review finding.

- Body and stat values meet WCAG AA against `--surface` in both schemes.
- The range selector has a label; it is visually hidden, not absent.
- Focus is visible everywhere: 3px `--accent` outline, 2px offset.
- The chart carries a text alternative in a `figcaption` describing the range,
  the totals, and the direction of travel. It is `aria-live="polite"` so a
  screen reader hears the update when the range changes.
- The error banner is `role="alert"` and prefixed with a `⚠` glyph, so the
  failure is not signalled by colour alone.

## Open questions

- Is a comparison against the previous period wanted? Not specified, not built.
- Should the range selector offer a custom date range, or are the three presets
  enough?
