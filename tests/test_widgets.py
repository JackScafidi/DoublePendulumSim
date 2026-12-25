import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from dpc.ui.widgets import Check, IconButton, SegmentedControl, Slider, button  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _press(w, x: float = 5.0, y: float = 5.0):
    p = QPointF(x, y)
    w.mousePressEvent(
        QMouseEvent(
            QEvent.Type.MouseButtonPress,
            p,
            p,
            p,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.MouseEventSource.MouseEventNotSynthesized,
        )
    )


def test_only_the_primary_button_carries_the_accent_name(qapp):
    """The stylesheet keys the accent fill off objectName, so exactly the
    primary action gets it."""
    assert button("Run", primary=True).objectName() == "primary"
    assert button("Stop").objectName() == ""


def test_the_icon_button_never_changes_size_with_its_glyph(qapp):
    b = IconButton("pause")
    size = b.size()
    b.glyph = "play"
    assert b.size() == size


def test_the_checkbox_toggles(qapp):
    c = Check()
    assert c.isCheckable() and not c.isChecked()
    c.click()
    assert c.isChecked()


def test_clicking_the_scrub_bar_jumps_to_that_point(qapp):
    s = Slider()
    s.setRange(0, 1000)
    s.resize(216, 24)  # 8 px pad each side -> a 200 px groove
    _press(s, x=8 + 100, y=12)
    assert s.value() == pytest.approx(500, abs=10)


def test_the_scrub_bar_clamps_at_both_ends(qapp):
    s = Slider()
    s.setRange(0, 1000)
    s.resize(216, 24)
    _press(s, x=-50, y=12)
    assert s.value() == 0
    _press(s, x=9999, y=12)
    assert s.value() == 1000


def test_each_chip_of_the_segmented_control_owns_its_own_span(qapp):
    seg = SegmentedControl(("0.25×", "1×", "2×"))
    seg.resize(seg.sizeHint())
    pad = seg.pad
    chip = (seg.width() - 2 * pad) / 3.0
    for x, want in (
        (pad + 0.1, 0),
        (pad + chip - 0.1, 0),
        (pad + chip + 0.1, 1),
        (seg.width() - 0.1, 2),
        (-5.0, 0),
        (seg.width() + 200.0, 2),
    ):
        seg.set_active(1 if want != 1 else 0)
        _press(seg, x=x, y=seg.height() / 2.0)
        assert seg.active == want, x


def test_setting_the_active_chip_does_not_emit(qapp):
    """set_active reflects state back; if it emitted, the reflection would
    look like a click."""
    seg = SegmentedControl(("Ideal", "Hardware"))
    seen: list[int] = []
    seg.selected.connect(seen.append)
    seg.set_active(1)
    assert seg.active == 1
    assert seen == []


def test_the_scrub_groove_never_changes_length_when_the_status_does(qapp):
    """The slider is the only thing that stretches in the transport row, so a
    status arriving mid-run must not shorten it under the user's finger."""
    from dpc.ui.panels.controls import BEHIND, DONE, STOPPED, TransportPanel

    bar = TransportPanel()
    bar.resize(900, bar.sizeHint().height())
    widths = []
    for text in ("", BEHIND, DONE, STOPPED, ""):
        bar.set_status(text)
        bar.layout().activate()
        widths.append(bar.slider.width())
    assert len(set(widths)) == 1, widths
