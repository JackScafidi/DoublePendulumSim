"""3D view of the rig. STUB: replaced by the real panel in a later commit.

Interface the dashboard relies on:
    View3DPanel(parent=None)
    .show_sample(sample: Sample | None, p: Params) -> None
    .clear() -> None
    .set_geometry(geom: RigGeometry) -> None
"""

from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


class View3DPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        QVBoxLayout(self).addWidget(QLabel("3D view coming"))

    def show_sample(self, sample, p) -> None:
        pass

    def clear(self) -> None:
        pass

    def set_geometry(self, geom) -> None:
        pass
