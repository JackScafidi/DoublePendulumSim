# Dashboard visual design

*2026-12-25.* Replaces the earlier neumorphic (soft-UI) design; the artboards in
`docs/design/` show that older style and are kept only for history. Every value
below lives in `dpc/ui/theme.py`; no panel invents its own.

## Style

A flat technical dashboard, the kind of instrument panel you read for an hour:

- **One surface.** Page, cards, plots and the mechanism canvas are all `#ffffff`.
  Nothing is raised or sunk; there are no shadows.
- **Hairlines separate.** Cards are a 1 px `#e3e5ea` border at 6 px radius.
  Anything you can click or type in takes a stronger `#b9bdc7` edge, so
  affordance never rests on fill alone.
- **One accent.** Indigo `#4f46e5` marks the primary action (Run), the active
  chip of a segmented control, focus and the scrub thumb. It is never a trace
  colour.
- **Signal colours are for data only.** θ₁ blue, θ₂ rust, cart green, step count
  amber, commanded/delivered acceleration rose/green, torque violet, limits red
  and dashed. A dashed copy of a trace in its own colour is the state estimate
  (Hardware fidelity only, hidden when it equals truth).
- **Amber `#9a6700`** marks state, not data: a constant moved off its default,
  and the "falling behind" status.

## Type and spacing

| Role | Size | Notes |
|---|---|---|
| window title | 15 px, 600 | sans (Inter / IBM Plex Sans / system) |
| card and section titles | 11 px, 600, caps, 0.6 px tracking | muted `#6b7080` |
| labels | 12 px | `#454a56` |
| values | 12 px mono | fixed-width fields so live numbers do not jitter |
| ticks, units, notes | 10-11 px | muted, mono where numeric |

Window padding 12, gap between cards 8, card inset 12, row pitch 24, section
headers with 16 above and 4 below plus a hairline.

## Layout

Top strip: title, **Experiment** picker (tooltip = the experiment's docstring),
**Ideal | Hardware** fidelity toggle, Restart, Stop, Run. Left column: the
Mechanism card (a **2D | 3D** toggle in its header, live angles and clock on
the right), the transport bar (play, scrub, status, speed), and four plots.
Right column: the experiment's start state and note, its live **Score** (whole
run, then one block per segment), the live readout (active command's mode
first), editable drive limits and read-only plant constants.

## Taste pass (Dec 2026)

- Accent is dark ink (`#1d2433`), not indigo: Run, the active segment, focus
  and the scrub thumb. Chrome never shares a hue with a trace.
- Card and section headings are sentence case, 13 px, semibold, full-strength
  ink. No uppercase eyebrow labels.
- Labels and values 13 px, units and notes 12 px, ticks 11 px.
- Public Sans is the first-choice family when it is installed.
