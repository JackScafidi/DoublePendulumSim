# Keeping the dashboard fast

Why opening 3D used to freeze the window, what other live dashboards do about
it, and what to watch when you add a panel or a slow controller.

## What made 3D freeze

The four plots each redrew up to 6000 antialiased points per curve, two or
three times per frame, and every redraw was sent to the screen separately. The
3D view was a `QOpenGLWidget`, and one of those anywhere in a window makes Qt
compose the whole window through OpenGL. So opening 3D turned every plot
redraw into a full composition and a buffer swap on the GUI thread. On Windows,
Qt delivers its own queued events, repaints included, before it hands over
mouse and keyboard input. The sim kept animating while clicks waited, which
Windows reports as "Not Responding".

| `dpc-dash --perf` on a Windows machine | Before, 2D | Before, 3D | After, 2D | After, 3D |
|---|---|---|---|---|
| Frames per second | 11 | 10 | 48 | 32 |
| Whole-window repaints per frame | 4.3 | 4.0 | 1.0 | 1.0 |
| GUI-thread time per frame, mean (ms) | 91 | 96 | 16 | 26 |
| Input wait, p95 / max (ms) | 651 / 761 | 1185 / 9386 | 8 / 13 | 18 / 26 |
| First switch into 3D (ms) | | 9046 | | 173 |

That machine is GitHub's Windows runner, which has no graphics card and draws
3D in software. The old version was marked "Not Responding" there, sim still
moving. A real GPU makes the 3D rows faster, and its driver is the one thing
these numbers can't speak for.

## What others do, and what we do

| Pattern | Who does it | Here |
|---|---|---|
| Keep 3D out of the window's composition | Qt says `QOpenGLWindow` in a window container is [faster than `QOpenGLWidget`](https://doc.qt.io/qt-6/qopenglwidget.html) because it skips the composition step. VTK ships [a widget built that way](https://vtk.org/doc/nightly/html/classQVTKOpenGLStereoWidget.html). | The 3D view is a `QOpenGLWindow` with its own buffer swap, built the first time you open 3D. The rest of the window never touches OpenGL. |
| Don't wait for the display on the GUI thread | `QOpenGLWindow` [blocks for vsync](https://doc.qt.io/qt-6/qopenglwindow.html) on every swap by default. A [swap interval of 0](https://doc.qt.io/qt-6/qsurfaceformat.html) turns that off, where the driver allows it. | Swap interval 0; the frame timer sets the pace. |
| Draw about as many points as there are pixels | Rerun [combines points that share an x pixel](https://rerun.com/blog/primary-query-caching), Foxglove [keeps min, max, first and last](https://docs.foxglove.dev/docs/visualization/panels/plot), and pyqtgraph has a [min/max "peak" mode](https://pyqtgraph.readthedocs.io/en/latest/api_reference/graphicsItems/plotdataitem.html). A [comparison study](https://ar5iv.labs.arxiv.org/html/2304.00900) recommends min/max for visual stability. | Each curve is cut to the min and max of each pixel column, about 2 points per pixel, so spikes survive. |
| One paint per frame | Qt's own [repaint code](https://codebrowser.dev/qt6/qtbase/src/widgets/kernel/qwidgetrepaintmanager.cpp.html) calls a flush for every `repaint()` "bad" for this reason. | All plots update together and the window repaints once. |
| Draw only when something changed | pygfx's canvas has an ["ondemand" mode](https://rendercanvas.readthedocs.io/stable/api.html). PyVista's Qt widget [stopped redrawing on a timer by default](https://qt.pyvista.org/api_reference.html) in 0.15. Foxglove [skips downsampling](https://github.com/foxglove/studio/pull/7362) when no new data arrived. | Paused or finished runs draw nothing, and 3D redraws only when the pose, camera or size changes. |
| Leave a gap for input | Without a vsync signal, Qt delays each window update by [up to 5 ms](https://doc.qt.io/qt-6/qwindow.html) so the event loop can gather system events. | The frame timer is re-armed after painting, so a slow frame lowers the frame rate and input still gets its turn. |
| Spend no time on what nobody sees | Rerun [never rebuilds a cache](https://rerun.com/blog/primary-query-caching) that no view is using. | Live text updates only while its tab is open. The score is recomputed less often as it gets slower. |

Foxglove also downsamples in worker threads. We keep the simulation on the GUI
thread and give it a time budget per frame instead. Pro: no locks, and your
controllers can stay plain Python. Con: one very slow `update()` call still
holds the window for as long as it runs.

Qt recommends a window container only when nothing else will do, so know its
[limits](https://codebrowser.dev/qt6/qtbase/src/widgets/kernel/qwindowcontainer.cpp.html):
it always sits on top as an opaque box, so no widget can be drawn over the 3D
view, and `QWidget.render()` can't capture it. Keep it out of scroll areas, and
keep it to one.

## Check it

```bash
dpc-dash --perf
```

It opens the real window, runs the tuning demo in Hardware mode in 2D and then
3D, closes itself and prints a report. Leave the window in front while it runs.
Look at three lines: **frames / second** should be near 50, **flushes / frame**
should be near 1 (more means widgets are repainting separately), and **input
wait** is how long the window took to answer a message. The last line says OK,
SLOW, HUNG or NO 3D, and names the biggest cost when it's slow.

## Rules when you add to it

- **One update per frame.** Change a panel from the dashboard's frame, not from
  its own timer or once per sample.
- **Never call `repaint()`.** Call `update()`, which Qt merges into the next
  paint.
- **Never `setData` more points than you have pixels to show them.** Decimate
  first, about two points per pixel. Wide pens and antialiasing both make every
  point cost more.
- **No work while hidden or unchanged.** Check that the tab or view is visible
  and that the data is new before building text or curves.
- **A slow controller such as MPC makes playback fall behind, not freeze.** Each
  frame steps the sim until its budget runs out and then paints. The budget is
  checked between steps, so keep one `update()` call to a few milliseconds.
