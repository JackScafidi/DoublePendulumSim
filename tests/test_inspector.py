import math
import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from dpc.experiments import EXPERIMENTS  # noqa: E402
from dpc.params import Params  # noqa: E402
from dpc.scoring import Score  # noqa: E402
from dpc.ui.panels.inspector import Inspector  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = Inspector()
    p.set_experiment(next(iter(EXPERIMENTS.values())))
    p.set_params(Params(), 2)
    return p


def _score(label: str, settle: float = 1.5) -> Score:
    return Score(label, 0.0, 5.0, settle, 0.1, 0.02, 3.0, 0.05, 0, 0.01)


def test_nothing_is_marked_at_the_defaults(panel):
    assert not any(r.modified for r in panel._rows.values())


def test_the_tabs_are_score_live_parameters(panel):
    assert [panel.tabText(i) for i in range(panel.count())] == [
        "Score",
        "Live",
        "Parameters",
    ]


def test_another_panel_drops_in_as_a_tab(panel):
    w = QLabel("gains")
    i = panel.add_tab("Gains", w)
    assert panel.tabText(i) == "Gains"
    assert panel.widget(i) is w


def test_the_score_tab_opens_with_the_experiment(panel):
    exp = next(iter(EXPERIMENTS.values()))
    assert exp.label in panel._experiment_head.label.text()


def test_editing_marks_the_row_and_shows_what_it_moved_from(panel):
    row = panel._rows["drive.a_max"]
    baseline = row.baseline
    panel._edited("drive.a_max", baseline + 3.0)
    assert row.modified
    assert row.base.text() == f"({baseline:g})"
    panel._edited("drive.a_max", baseline)
    assert not row.modified
    assert row.base.text() == ""


def test_the_marker_keeps_its_column_when_unmodified(panel):
    row = panel._rows["drive.v_max"]
    assert "transparent" in row.mark.styleSheet()
    panel._edited("drive.v_max", row.baseline + 0.2)
    assert "transparent" not in row.mark.styleSheet()


def test_the_filter_collapses_to_only_what_changed(panel):
    # isHidden, not isVisibleTo: the rows sit on a tab that is not showing.
    panel._edited("drive.a_max", 4.0)
    panel.filter_btn.setChecked(True)
    assert not panel._rows["drive.a_max"].isHidden()
    assert panel._rows["drive.v_max"].isHidden()
    panel.filter_btn.setChecked(False)
    assert not panel._rows["drive.v_max"].isHidden()


def test_reset_emits_every_modified_value_back_at_its_baseline(panel):
    seen = []
    panel.changed.connect(lambda n, v: seen.append((n, v)))
    panel._edited("drive.a_max", 4.0)
    panel._edited("drive.v_max", 0.9)
    seen.clear()
    panel.reset_modified()
    assert dict(seen) == {
        "drive.a_max": panel._rows["drive.a_max"].baseline,
        "drive.v_max": panel._rows["drive.v_max"].baseline,
    }


def test_the_snippet_carries_only_what_changed(panel):
    assert panel.modified_snippet() == "# nothing modified"
    panel._edited("drive.a_max", 4.0)
    assert panel.modified_snippet() == "a_max=4,"


def test_score_blocks_appear_per_segment_and_update_in_place(panel):
    panel.set_score([_score("whole run"), _score("LQR")])
    labels = panel._score_labels
    assert ("whole run", "settle time") in labels
    assert ("LQR", "settle time") in labels
    widget = labels[("LQR", "settle time")]
    assert widget.text() == "1.50"

    panel.set_score([_score("whole run"), _score("LQR", math.nan)])
    assert panel._score_labels[("LQR", "settle time")] is widget
    assert widget.text() == "—"


def test_no_scores_shows_a_note(panel):
    panel.set_score([_score("whole run")])
    panel.set_score([])
    assert panel._score_labels == {}
    panel.set_score("score() raised ValueError: x")
    assert panel._score_keys == ["score() raised ValueError: x"]
