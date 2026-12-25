# Dashboard visual design

Every value below lives in `dpc/ui/theme.py`; no panel invents its own.

## Style

Dark, flat, docked panels, modelled on Foxglove and the Rerun viewer:

- **Surfaces.** Window `#0f1115`, panels `#161a20`, headers, inputs and the
  inactive track `#1c2128`, hover `#242a33`. Panels are square and separated by
  1 px gaps in `#262c35`; there are no shadows or glows.
- **One accent.** Light ink `#e6e8eb` fills the primary action (Run) and the
  active chip of a segmented control, with dark text on it. It is a neutral, so
  no chrome can be mistaken for a trace.
- **Signal colours are for data only.** θ₁ `#5aa9ff`, θ₂ `#ff9f4a`, cart
  `#4cc38a`, step count `#e0b341`, commanded/delivered acceleration
  `#ff7aa2`/`#7fd6c2`, torque `#b9a4ff`, limits `#ff5d6c` thin and dashed. A
  dashed, 70 % copy of a trace in its own colour is the state estimate.
- **Amber `#d9a441`** marks state, not data: a constant moved off its default,
  and the "falling behind" status.
- **Contrast.** Body text 14:1, secondary 8:1, muted 4.6:1 or better on every
  surface it sits on; every signal 5.4:1 or better.

## Type and spacing

| Role | Size | Colour |
|---|---|---|
| window title | 17 px, 600 | `#e6e8eb`; sans: Public Sans if installed, else Inter, system |
| panel and section headings | 13 px, 600, sentence case | `#a9b0bb` |
| labels and values | 13 px (values mono) | `#e6e8eb` / `#a9b0bb` |
| units, notes, ticks | 12 / 12 / 11 px | `#828a97` |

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
