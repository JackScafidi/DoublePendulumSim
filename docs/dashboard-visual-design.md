# Dashboard visual design

Every value below lives in `dpc/ui/theme.py`; no panel invents its own.

## Style

A flat technical dashboard, the kind of instrument panel you read for an hour:

- **One surface.** Page, cards, plots and the mechanism canvas are all `#ffffff`.
  Nothing is raised or sunk; there are no shadows.
- **Hairlines separate.** Cards are a 1 px `#e3e5ea` border at 6 px radius.
  Anything you can click or type in takes a stronger `#b9bdc7` edge, so
  affordance never rests on fill alone.
- **One accent.** Dark ink `#1d2433` marks the primary action (Run), the
  active chip of a segmented control, focus and the scrub thumb. It is a
  neutral, not a hue, so no chrome can be mistaken for a trace.
- **Signal colours are for data only.** θ₁ blue, θ₂ rust, cart green, step count
  amber, commanded/delivered acceleration rose/green, torque violet, limits red
  and dashed. A dashed copy of a trace in its own colour is the state estimate
  (Hardware fidelity only, hidden when it equals truth).
- **Amber `#9a6700`** marks state, not data: a constant moved off its default,
  and the "falling behind" status.

## Type and spacing

| Role | Size | Notes |
|---|---|---|
| window title | 17 px, 600 | sans: Public Sans if installed, else Inter, IBM Plex Sans, system |
| card and section headings | 13 px, 600, sentence case | full-strength ink `#16181d`, no uppercase labels |
| labels | 13 px | `#454a56` |
| values | 13 px mono | fixed-width fields so live numbers do not jitter |
| units and notes | 12 px | `#454a56`, mono where numeric |
| ticks | 11 px | |

Window padding 12, gap between cards 8, card inset 8, row pitch 24, section
headers with 16 above and 4 below plus a hairline.

## Layout

Docked panels, square, separated by 1 px gaps (after Foxglove and Rerun):

- **Top bar** (44 px): title, **Experiment** picker (tooltip = the experiment's
  docstring), **Ideal | Hardware** toggle, then Restart, Stop, Run at the far
  right.
- **Body**, a splitter: the **Rig** (header with a **2D | 3D** toggle, no
  readout), the **plot column** (four plots stacked on one linked time axis,
  only the bottom one labels it; each has one header row of title, inline key
  and unit; hairlines between them, no boxes), and the **inspector** (324 px,
  tabs **Score**, **Live**, **Parameters**; other panels add tabs with
  `add_tab`).
- **Timeline** (44 px): play/pause, `t / t_end s`, the scrub groove (the only
  thing that stretches), speed, status pill.
