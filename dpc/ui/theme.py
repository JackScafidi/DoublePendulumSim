"""The one place the dashboard's visual values live.

Flat technical-dashboard style (docs/dashboard-visual-design.md): one neutral
surface, 1 px hairlines to separate things, one accent for the primary action,
and the signal colours kept for traces only. A panel never invents a colour or
a size; it takes it from here.
"""

# Surface and lines
SURFACE = "#ffffff"
"""Page, cards, plots and the mechanism canvas: one surface."""
SURFACE_ALT = "#f4f5f7"
"""Hover and the inactive track of a segmented control. Never a panel."""
BORDER = "#e3e5ea"
"""Hairline between and around cards."""
BORDER_STRONG = "#b9bdc7"
"""Edge of anything you can click or type in."""
GRID = "#e8eaee"

# Ink
TEXT = "#16181d"
TEXT_2 = "#454a56"
TEXT_3 = "#6b7080"

ACCENT = "#1d2433"
ACCENT_HOVER = "#0e131c"
"""Ink: Run, the active chip, focus, the scrub thumb. A dark neutral rather
than a brand hue, so no chrome can be mistaken for one of the signal colours."""

MODIFIED = "#9a6700"
"""Amber: a value moved off its default, and the "falling behind" status."""

# Signals (traces only)
TH1 = "#2a78d6"
TH2 = "#b4531f"
X_TRUE = "#12795a"
X_COUNT = "#a35400"
A_CMD = "#b03a67"
A_DEL = "#008300"
TAU = "#4a3aa7"
LIMIT = "#a82b3f"
"""A threshold, never data."""

CART_FILL = "#2c2f36"
CART_EDGE = "#454b57"
RAIL = "#3b414c"

# Type
#
# Qt stylesheets do not honour a CSS font-family fallback list, so the family is
# resolved against what is installed, once.

SANS_PREF = (
    "Public Sans",
    "Inter",
    "IBM Plex Sans",
    "Segoe UI Variable Text",
    "Segoe UI",
    "DejaVu Sans",
    "Helvetica Neue",
)
MONO_PREF = (
    "JetBrains Mono",
    "IBM Plex Mono",
    "Cascadia Mono",
    "Consolas",
    "DejaVu Sans Mono",
    "Menlo",
)

_resolved: tuple[str, str] | None = None


def _first_installed(prefs: tuple[str, ...], fallback: str) -> str:
    try:
        from PySide6.QtGui import QFontDatabase

        families = set(QFontDatabase.families())
    except ImportError:
        return fallback
    return next((n for n in prefs if n in families), fallback)


def fonts() -> tuple[str, str]:
    """(sans, mono) actually available. Needs a QApplication."""
    global _resolved
    if _resolved is None:
        _resolved = (
            _first_installed(SANS_PREF, "sans-serif"),
            _first_installed(MONO_PREF, "monospace"),
        )
    return _resolved


SIZE_TITLE = 17
SIZE_LABEL = 13
SIZE_VALUE = 13
SIZE_TICK = 11

# Spacing and shape
PAD_WINDOW = 12
GAP_PANEL = 8
PAD_PANEL = 8
PAD_ICON = 4
CARD_INSET = 12
"""px from a card's edge to its content."""
RADIUS = 6
RADIUS_CTRL = 4

GAP_SECTION_BEFORE = 16
GAP_SECTION_AFTER = 4
ROW_PITCH = 24
FIELD_W = 88
ARROW_W = 14
UNIT_W = 44
SCROLLBAR_W = 8
CONSTANTS_WIDTH = 320

SWATCH_W = 14
SWATCH_H = 8
SWATCH_PEN = 2.0
GAP_LEGEND = 12
PAD_LEGEND = 6

GROOVE_H = 4
THUMB_D = 14
SCRUB_PAD = 8

PAD_PILL_X = 8
PAD_PILL_Y = 2

TRACE_W = 1.6
LIMIT_W = 0.9
LIMIT_HEADROOM = 1.15
RAIL_W = 3
LINK_W = 7
JOINT_R = 5.5
JOINT_RING = 2.5
STOP_H = 12
CART_MIN_W = 22
CART_ASPECT = 0.42
CART_RADIUS = 4
CART_EDGE_W = 1.5
TIP_R = 4
TRAIL_ALPHA = 74
GHOST_ALPHA = 166


def stylesheet() -> str:
    """Application-wide Qt stylesheet. Colour, type and borders only."""
    sans, mono = fonts()
    return f"""
    QWidget {{
        background: transparent;
        color: {TEXT};
        font-family: "{sans}";
        font-size: {SIZE_LABEL}px;
    }}
    QMainWindow, QWidget#root {{ background: {SURFACE}; }}
    QFrame#card {{
        background: {SURFACE};
        border: 1px solid {BORDER};
        border-radius: {RADIUS}px;
    }}
    QLabel#title {{ font-size: {SIZE_TITLE}px; font-weight: 600; }}
    QLabel#panelTitle, QLabel#sectionTitle {{
        color: {TEXT};
        font-size: {SIZE_LABEL}px;
        font-weight: 600;
    }}
    QLabel#label {{ color: {TEXT_2}; }}
    QLabel#value {{
        font-family: "{mono}";
        font-size: {SIZE_VALUE}px;
        border: 1px solid transparent;
        padding: 2px {8 + ARROW_W}px 2px 8px;
    }}
    QLabel#unit, QLabel#baseline, QLabel#headUnit {{
        color: {TEXT_2};
        font-family: "{mono}";
        font-size: {SIZE_LABEL - 1}px;
    }}
    QLabel#note {{ color: {TEXT_2}; font-size: {SIZE_LABEL - 1}px; }}

    QPushButton {{
        background: {SURFACE};
        border: 1px solid {BORDER_STRONG};
        border-radius: {RADIUS_CTRL}px;
        padding: 4px 12px;
        color: {TEXT_2};
    }}
    QPushButton:hover {{ background: {SURFACE_ALT}; }}
    QPushButton:checked {{ border-color: {ACCENT}; color: {TEXT}; }}
    QPushButton:disabled {{ color: {BORDER_STRONG}; border-color: {BORDER}; }}
    QPushButton#primary {{
        background: {ACCENT}; border-color: {ACCENT}; color: #ffffff;
        font-weight: 600; padding: 4px 18px;
    }}
    QPushButton#primary:hover {{ background: {ACCENT_HOVER}; }}

    QComboBox, QDoubleSpinBox {{
        background: {SURFACE};
        border: 1px solid {BORDER_STRONG};
        border-radius: {RADIUS_CTRL}px;
        padding: 3px 8px;
        selection-background-color: {ACCENT};
    }}
    QComboBox:focus, QDoubleSpinBox:focus {{ border-color: {ACCENT}; }}
    QDoubleSpinBox {{
        font-family: "{mono}";
        font-size: {SIZE_VALUE}px;
        padding: 2px 8px;
    }}
    QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
        width: 0px; height: 0px; border: none; background: none;
    }}
    QComboBox::drop-down {{ border: none; width: {ARROW_W + 6}px; }}
    QComboBox::down-arrow {{ image: none; width: 0px; height: 0px; }}
    QComboBox QAbstractItemView {{
        background: {SURFACE};
        border: 1px solid {BORDER_STRONG};
        selection-background-color: {ACCENT};
    }}
    QToolTip {{
        background: {TEXT}; color: #ffffff; border: none; padding: 4px 6px;
    }}

    QScrollArea {{ border: none; }}
    QScrollBar:vertical {{
        background: transparent; width: {SCROLLBAR_W}px; margin: 0;
    }}
    QScrollBar::handle:vertical {{
        background: {BORDER_STRONG}; border-radius: {SCROLLBAR_W // 2}px;
        min-height: 24px;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    """


# -- Layout (docked panels) ---------------------------------------------------
#
# Sizes for the docked layout, and the stylesheet rules for the bars, panels,
# tabs and splitter it adds. Kept apart from the values above so a colour pass
# and a layout pass merge cleanly; colours here are only references.

BAR_H = 44
"""Top bar and timeline bar."""
HEAD_H = 32
"""Rig panel header row; the inspector's tab bar is the same height."""
PLOT_HEAD_H = 24
AXIS_W = 46
"""Left axis width, the same on every plot so the four plot areas line up."""
INSPECTOR_W = 324
PAD_BAR = 12
PAD_INSPECTOR = 8
SPLIT_W = 1
"""Splitter handle: the hairline between docked panels."""


def layout_stylesheet() -> str:
    """Appended to stylesheet(): the docked panels are flat fills separated by
    1 px gaps that show the window's border colour through them."""
    return f"""
    QWidget#root {{ background: {BORDER}; }}
    QFrame#topBar {{ background: {SURFACE}; border-bottom: 1px solid {BORDER}; }}
    QFrame#timeline {{ background: {SURFACE}; border-top: 1px solid {BORDER}; }}
    QFrame#panel, QFrame#plotBlock {{ background: {SURFACE}; border: none; }}
    QFrame#rule {{ background: {BORDER}; border: none; }}
    QSplitter::handle {{ background: {BORDER}; }}
    QLabel#clock {{ font-family: "{fonts()[1]}"; font-size: {SIZE_VALUE}px; }}

    QTabWidget::pane {{ border: none; background: {SURFACE}; }}
    QTabBar {{ background: {SURFACE}; }}
    QTabBar::tab {{
        background: transparent;
        color: {TEXT_3};
        height: {HEAD_H - 2}px;
        padding: 0 {PAD_PANEL + 4}px;
        border: none;
        border-bottom: 2px solid transparent;
    }}
    QTabBar::tab:hover {{ color: {TEXT_2}; }}
    QTabBar::tab:selected {{
        color: {TEXT}; font-weight: 600; border-bottom-color: {ACCENT};
    }}
    """
