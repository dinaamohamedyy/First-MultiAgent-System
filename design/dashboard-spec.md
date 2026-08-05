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
3. **Stat row** — four equal cards, in this order: Total, Change vs previous
   period, Daily average, Days covered.
4. **Chart** — revenue over time, filling the remaining width.

The comparison card sits **second, immediately after Total**. It is a modifier on
Total, not a fourth independent fact, and the two are read as one sentence:
"Total $142,300, up 12.4%." Putting it last would separate the number from the
thing it qualifies. This order also pairs correctly when the row wraps to 2×2:
row one is Total and Change, row two is Daily average and Days covered.

### Breakpoints

Three now, not two. Four cards at 1.75rem do not fit two abreast of each other
between 640px and 960px — at a 640px viewport a four-column grid leaves 88px of
content width per card against a value that needs ~148px. The row goes to 2×2
before it goes to one column.

| Name | Width | Stat row | `--stat-value-size` | Header |
|---|---|---|---|---|
| mobile | < 640px | `repeat(2, 1fr)` (2×2) | `1.25rem` | wraps to two rows |
| compact | 640–959px | `repeat(2, 1fr)` (2×2) | `1.5rem` | single row |
| default | ≥ 960px | `repeat(4, 1fr)` | `1.75rem` | single row |

The stat row never collapses to a single column. Four full-width stacked cards
add ~97px of vertical space and push the chart off every phone screen, which
defeats the goal above. 2×2 costs half that.

Implementation notes that must survive:

- Base rule is `repeat(4, 1fr)`; a `max-width: 959.98px` query overrides it to
  `repeat(2, 1fr)`. A second `max-width: 639.98px` query sets the mobile value
  size and reduces card horizontal padding from `--space-3` to `--space-2`.
- The existing query boundary is `max-width: 640px`, which catches 640px — a
  width this table calls *compact*. Use `639.98px`. This is a correction to the
  current stylesheet, not a new rule.
- Verified to fit without wrapping down to a 320px viewport for totals up to
  `$999,999`. A seven-digit total wraps on mobile only.

## Change vs previous period

### What it compares

The current window is `[max_date − (days − 1), max_date]`, where `max_date` is
the latest date present in the data — the same anchor `filter_by_days` already
uses. The prior window is the same length immediately before it:
`[max_date − (2 × days − 1), max_date − days]`. No overlap.

Anchoring to the data's maximum rather than to today is deliberate and matches
the existing transform: the number does not move with the wall clock, and tests
stay deterministic.

The figure compared is **total revenue** in each window:
`(current_total − prior_total) / prior_total × 100`, computed **only when
`prior_total > 0`**. The formula is undefined for a non-positive base; see the
state-selection rule.

### Card label

Literal string in the layout: `Change vs previous period`. Rendered uppercase by
the existing `.stat-label` rule. The label is static — it does not name the
range, because a dynamic label costs another callback output for no gain; the
range is named in the screen-reader text instead, where it is actually needed.

The label wraps to two lines at every breakpoint. Reserve the height with
`--stat-label-min-height` on all four cards so the values stay on one baseline
and the grid rows do not go ragged.

### Number format

`{sign}{abs value formatted to one decimal place, comma-grouped}%`

- **One decimal place.** Zero decimals rounds a real change down to "0%", which
  would collide with the genuinely-flat state. Two is false precision.
- **Sign is shown.** `+` (U+002B) for an increase, `−` (U+2212 MINUS SIGN, not a
  hyphen) for a decrease. U+2212 carries the same advance width as a digit in
  the system font stack, so it aligns with `font-variant-numeric: tabular-nums`.
- **`%` is present**, no space before it.
- **Comma grouping** above three digits, matching the currency values:
  `+1,204.0%`.
- **No cap.** A tiny prior period can produce an absurd percentage. It is still
  the truth; let it wrap rather than clamp it to a number that is wrong.

### Direction rule

Decide on the **rounded** value, not the raw one. If the value rounds to `0.0`,
render the flat form regardless of its sign — otherwise a +0.04% change renders
as `▲ +0.0%`, where the glyph and the number contradict each other.

State selection keys on the **prior** total first, and the test is on the base,
not on the sign of the result:

1. Prior window has **no rows** → `No prior data`.
2. Prior window has rows but its total is **not strictly positive** — `<= 0`, or
   not finite → `Prior total $0 or less`. No percentage is computed at all.
3. Otherwise compute, round to one decimal, and pick up / down / flat.

**The base test is `prior_total > 0`, not `prior_total != 0`.** Dividing by a
negative flips the sign of the ratio, so the card would state the opposite of
what happened: prior −100 against current +200 computes −300.0 and renders
`▼ −300.0%` for the largest possible improvement, and announces "Down 300.0
percent" with it. That output is unrecoverable — a user cannot tell it is wrong
by looking harder, and a screen reader hears it as confidently as any true value.
An inverted direction is worse than no number. Guarding the base makes it
unreachable, because dividing by a positive number preserves the sign of
`current − prior`.

`revenue` is coerced with `pd.to_numeric` and negatives are never rejected, so a
prior window dominated by refunds or chargebacks reaches branch 2 with real rows
in it. This is not a data-quality bug to be repaired upstream; it is a period
that netted a loss, and the card must say so rather than divide by it.

**Exactly zero belongs in branch 2, not branch 1.** A prior window whose rows
cancel to `$0.00` *has* prior data, so `No prior data` is as false there as it
would be for a negative total. The split between the two prose strings is
**whether the prior window has rows**, never the sign of the total. That keeps
each string literally true and gives the developer a two-line test:
`if prior_rows == 0 … elif not prior_total > 0 …`.

Branch 1 is not a corner case. The shipped sample data is 90 days, so the "Last
90 days" range has nothing at all before it and shows `No prior data` on first
load. It has to look deliberate.

Because the window is anchored to `max_date`, an empty current window implies an
empty frame implies an empty prior window. There is no state where the current
range is empty and the comparison shows −100.0%.

### Exact display copy

These are the literal visible strings. `12.4` stands in for the computed value.

| Case | Visible string |
|---|---|
| Increase | `▲ +12.4%` |
| Decrease | `▼ −12.4%` |
| Flat (rounds to 0.0) | `▬ 0.0%` |
| Prior window has no rows | `No prior data` |
| Prior window has rows, total ≤ 0 | `Prior total $0 or less` |
| Error (load failed) | `—` |

One U+0020 space between glyph and number. Glyphs are `▲` U+25B2, `▼` U+25BC,
`▬` U+25AC. The em dash is U+2014, identical to the other three cards.

Both prose strings render identically: `--stat-value-size-text` in `--muted`,
same element and same class, no new CSS and no new token. They read as
statements of fact, not failures: no `⚠`, no `--danger`, no banner, no zero.
Neither may ever render as `0%`, `n/a`, `-`, or an empty card.

`Prior total $0 or less` is verbatim and contains no math symbol — no `≤`, no
`<=` — so there is no glyph that can fall back to tofu. It says nothing about
sign because it covers both zero and negative, and the user does not need the
distinction: either way the base cannot carry a percentage. It wraps to two lines
("Prior total" / "$0 or less") at the narrowest supported card, the same as
`No prior data`, so it costs no extra row height.

The two prose strings must not be swapped for each other. `No prior data` claims
there were no rows; using it for a negative period would assert something false
about the data, which is the failure this rule exists to prevent.

### Markup shape

```
<p class="stat-value">
  <span aria-hidden="true"><span class="stat-change-glyph">▲</span> +12.4%</span>
  <span class="visually-hidden">Up 12.4 percent versus the previous 30 days.</span>
</p>
```

The visible run is `aria-hidden` in full and the hidden span is the sole
accessible text, so a screen reader hears one clean sentence rather than the
number twice. The glyph gets its own span only so `--font-symbol` can apply to
it without pulling the digits out of the tabular-figure font.

Both prose cases use the same two-span shape — visible prose string in the
`aria-hidden` span, its sentence from the table below in the hidden span — minus
the `.stat-change-glyph` span, which exists only for `▲ ▼ ▬`.

On error the value element contains only `—`, with no spans, exactly like the
other three cards.

## States

Each data region specifies all five. The build is not done until every one
renders.

| State | Total / Daily average / Days covered | Change vs previous period | Chart | Banner |
|---|---|---|---|---|
| Loading | previous values, dimmed by `dcc.Loading` | previous value, dimmed | spinner overlay | hidden |
| Populated, prior total > 0 | formatted values | `▲ +12.4%` or `▼ −12.4%` | series with points | hidden |
| Populated, current equals prior | formatted values | `▬ 0.0%` | series with points | hidden |
| Populated, prior window has no rows | formatted values | `No prior data` | series with points | hidden |
| Populated, prior window has rows totalling ≤ 0 | formatted values | `Prior total $0 or less` | series with points | hidden |
| Empty (range has no rows) | zeros | `No prior data` | "No data in this range" inside the plot | hidden |
| Error (load failed) | em dash `—` | em dash `—` | empty-state figure | **visible**, with the reason |
| Single data point | real values | same rule as Populated — one point in the prior window is a valid base if its total is > 0 | marker only, no line | hidden |

Empty and error must never look alike. Empty means the query worked; error means
it did not, and the user needs to know which. The comparison card now has **four**
non-numeric renderings and they must stay distinct: `No prior data` (there was
nothing to compare against), `Prior total $0 or less` (there was, and it cannot
serve as a base), `—` (the load failed), and the dimmed previous value (still
loading). None of them is `0.0%`.

How a user tells them apart:

- `—` versus either prose string: the em dash is full `--stat-value-size` in
  `--ink` and sits on the same baseline as the other three cards' values; the
  prose is `1rem` in `--muted`. Different size, different weight of colour,
  different vertical position. This is the existing empty-is-not-error rule
  applied to this card, and it is the distinction that carries risk — mistaking
  a failed load for a defined-but-uncomparable period would send a user looking
  for a data problem that does not exist.
- The two prose strings from each other: they share a treatment deliberately,
  because both mean "no percentage is available" and neither is a fault. They
  are told apart by reading them, and `Prior total $0 or less` is the only value
  in the card that contains a currency symbol, which distinguishes it at a
  glance from a string with no digits in it. Confusing the two costs the user
  nothing — both point at the prior period — so it does not earn a second visual
  treatment.
- Loading from all three: the card is showing a number, dimmed, under a spinner.

During loading the card holds its previous rendering. It must not flash
`No prior data`, `Prior total $0 or less`, or `—` on the way to a value.

### Interactive states

The stat cards are not interactive. No hover, focus, active, or selected
treatment; the cursor stays `default`; they never receive `tabindex`. Adding a
fourth card changes nothing about the focus order. In particular, neither prose
string gets a `title` tooltip — that would be a hover-only affordance a keyboard
user cannot reach, and the full explanation is already in the accessible text.

## Persistence

The selected range survives a reload **within the same tab session** and resets
in a new one. That is `storage_type="session"` — `local` outlives the session,
`memory` does not survive the reload.

The comparison adds **no new persisted state**. It is derived entirely from the
range that `range-store` already holds, so it is restored for free on reload.
Do not add a second `dcc.Store` for it. The non-positive-base branch adds none
either — it is recomputed from the same range.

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

### No colour role for direction

**Up and down introduce no new colour.** All four stat values stay `--ink`; the
two prose strings are `--muted` because they are secondary prose, not because
they are a status. This is a decision, not an omission — the build must not
invent a green/red pair.

The reasoning: direction is already carried twice, by the glyph and by the sign,
so colour would add a third redundant channel at real cost. The only red already
in the system is `--danger`, which means *the load failed*. A near-identical red
for *revenue fell* would put the spec's own empty-is-not-error rule under
pressure at exactly the point where a user is scanning fastest. If product later
wants colour here, it arrives as `--positive` / `--negative` tokens with light
and dark values verified against `--surface`, and it arrives **in addition to**
the glyph, never instead of it.

A negative prior total is likewise not a status and gets no `--danger`. The
period may have been bad, but the card is reporting arithmetic, not raising an
alarm.

### New tokens

| Token | Value | Purpose |
|---|---|---|
| `--stat-value-size` | `1.75rem`; `1.5rem` < 960px; `1.25rem` < 640px | responsive stat value size, replacing the hard-coded `font-size` on `.stat-value` |
| `--stat-value-size-text` | `1rem` | prose values (`No prior data`, `Prior total $0 or less`), which do not fit at display size |
| `--stat-label-min-height` | `2.1rem` | two reserved label lines so the four cards align on one baseline |
| `--font-symbol` | `"Segoe UI Symbol", "Apple Symbols", "Noto Sans Symbols 2", sans-serif` | fallback stack for `▲ ▼ ▬`, so a missing glyph never renders as a tofu box |

No token is removed or repurposed. `--font-symbol` applies only to
`.stat-change-glyph`. The non-positive-base case adds no token.

### Contrast

| Pair | Light | Dark |
|---|---|---|
| `--ink` on `--surface` | pass AA | pass AA |
| `--muted` on `--surface` (both prose strings) | 5.46:1 | 6.61:1 |

Both exceed the 4.5:1 AA threshold for normal-size text, which is the bar that
applies at `--stat-value-size-text`.

## Charts

**The comparison does not touch the charts.** No new trace, no annotation, no
template change, no new entry in `theme.py`, no change to `TEMPLATE_NAME` or
`SERIES_COLORS`. This is a stat-row change only.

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
- Focus order is unchanged by the fourth card: range selector, then the chart.
  The stat cards are not in the tab order and must not be put there.
- The chart carries a text alternative in a `figcaption` describing the range,
  the totals, and the direction of travel. It is `aria-live="polite"` so a
  screen reader hears the update when the range changes.
- The error banner is `role="alert"` and prefixed with a `⚠` glyph, so the
  failure is not signalled by colour alone.
- No announced sentence may state a direction the data does not support. The
  base guard is an accessibility requirement, not only a numeric one: a screen
  reader user has no way to sanity-check `▼ −300.0%` against the chart.

### Direction is never colour alone

The non-colour carrier for direction is the **glyph prefix** — `▲` up, `▼` down,
`▬` flat — the same pattern as the `⚠` prefix on the error banner, backed by the
explicit `+` / `−` sign on the number. Since no colour is used at all here, the
glyph and sign are not redundancy; they are the whole signal.

### What a screen reader hears

The glyphs are decorative and announce inconsistently or not at all, so they are
`aria-hidden` along with the whole visible run. The accessible text is a
**visually-hidden span inside the card**, and it is the exact sentence:

| Case | Announced sentence |
|---|---|
| Increase | `Up 12.4 percent versus the previous 30 days.` |
| Decrease | `Down 12.4 percent versus the previous 30 days.` |
| Flat | `Unchanged versus the previous 30 days.` |
| Prior window has no rows | `No data for the previous 30 days, so no comparison is available.` |
| Prior window has rows, total ≤ 0 | `Total revenue for the previous 30 days was $0 or less, so no comparison is available.` |
| Error | none — the value is `—`, as on the other three cards |

`30` is the selected range. "percent" is spelled out; the number carries no sign
in prose, because "Up" already states the direction. The non-positive-base
sentence says what the prior total was and why that ends the comparison — it must
not be shortened to "no comparison is available", which would leave a screen
reader user unable to tell it apart from the no-rows case.

The card's hidden span is **not** a live region. It exists so that a user
browsing the stat row hears something true when they reach the card.

### Which region announces the change

The comparison **joins the existing `aria-live="polite"` figcaption**; it does
not get a live region of its own. One sentence is appended to the string
`describe_figure` already returns:

| Case | Appended to the figcaption |
|---|---|
| Increase | `Total revenue is up 12.4 percent versus the previous 30 days.` |
| Decrease | `Total revenue is down 12.4 percent versus the previous 30 days.` |
| Flat | `Total revenue is unchanged versus the previous 30 days.` |
| Prior window has no rows | `There is no data for the previous 30 days, so no comparison is available.` |
| Prior window has rows, total ≤ 0 | `Total revenue for the previous 30 days was $0 or less, so no comparison is available.` |
| Current range empty | nothing appended — the caption already says there is no data |
| Error | nothing appended — the caption already states the failure |

One leading space separates it from the preceding sentence. The
non-positive-base sentence is byte-identical in the card span and the figcaption;
it needs no "Total revenue is…" rewrite because it already leads with the
subject. One constant, used twice.

Why one live region and not two: both would be written by the same callback and
fire on the same range change, so the user would hear the comparison twice.
The figcaption is the right home because it already announces exactly when this
number changes, and because the comparison answers the same question the caption
exists to answer.

Why this is not double-announcing with the card's hidden span: a live region
announces on mutation, and the card's span has no `aria-live`, so changing it is
silent. The two never fire together. The span is read only when the user
navigates to the card, the caption only when the range changes.

## Open questions

- Should the range selector offer a custom date range, or are the three presets
  enough?
