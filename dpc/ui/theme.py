"""The one place the dashboard's visual values live.

Dark technical-dashboard style (docs/dashboard-visual-design.md): a near-black
window, panels one step lighter, 1 px hairlines to separate things, a light
ink fill for the one primary action, and the signal colours kept for traces
only. A panel never invents a colour or a size; it takes it from here.
"""

# Surface and lines
BG = "#0f1115"
"""The window, and the gaps between panels."""
PANEL = "#161a20"
"""Panels, plots and the mechanism canvas."""
PANEL_2 = "#1c2128"
"""Panel headers, inputs, buttons, the track of a segmented control."""
HOVER = "#242a33"
"""A control under the pointer."""
SURFACE = PANEL
SURFACE_ALT = PANEL_2
"""Older names for PANEL and PANEL_2, kept so callers keep working."""
BORDER = "#262c35"
"""Hairline between and around panels."""
BORDER_STRONG = "#3a414d"
"""Edge of anything you can click or type in."""
FOCUS = "#6b7482"
GRID = "#222730"

# Ink
TEXT = "#e6e8eb"
TEXT_2 = "#a9b0bb"
TEXT_3 = "#828a97"

ACCENT = TEXT
ACCENT_HOVER = "#ffffff"
ON_ACCENT = BG
"""Light ink: Run, the active chip, a ticked box, the scrub thumb, with dark
text on it. A neutral rather than a brand hue, so no chrome can be mistaken
for one of the signal colours."""

MODIFIED = "#d9a441"
"""Amber: a value moved off its default, and the "falling behind" status."""

# Signals (traces only)
TH1 = "#5aa9ff"
TH2 = "#ff9f4a"
X_TRUE = "#4cc38a"
X_COUNT = "#e0b341"
A_CMD = "#ff7aa2"
A_DEL = "#7fd6c2"
TAU = "#b9a4ff"
LIMIT = "#ff5d6c"
"""A threshold, never data."""
EST_ALPHA = 178
"""An estimate is its signal's hue, dashed, at 70%."""

CART_FILL = PANEL_2
CART_EDGE = "#c9ced6"
RAIL = "#626b7a"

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
TRAIL_ALPHA = 100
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
    QMainWindow, QWidget#root {{ background: {BG}; }}
    QFrame#card {{
        background: {PANEL};
        border: 1px solid {BORDER};
        border-radius: {RADIUS}px;
    }}
    QLabel#title {{ font-size: {SIZE_TITLE}px; font-weight: 600; }}
    QLabel#panelTitle {{
        color: {TEXT_2};
        font-size: {SIZE_LABEL}px;
        font-weight: 600;
    }}
    QLabel#sectionTitle {{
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
        color: {TEXT_3};
        font-family: "{mono}";
        font-size: {SIZE_LABEL - 1}px;
    }}
    QLabel#note {{ color: {TEXT_2}; font-size: {SIZE_LABEL - 1}px; }}

    QPushButton {{
        background: {PANEL_2};
        border: 1px solid {BORDER_STRONG};
        border-radius: {RADIUS_CTRL}px;
        padding: 4px 12px;
        color: {TEXT};
    }}
    QPushButton:hover {{ background: {HOVER}; }}
    QPushButton:focus {{ border-color: {FOCUS}; }}
    QPushButton:checked {{ background: {HOVER}; border-color: {FOCUS}; }}
    QPushButton:disabled {{ color: {TEXT_3}; border-color: {BORDER}; }}
    QPushButton#primary {{
        background: {ACCENT}; border-color: {ACCENT}; color: {ON_ACCENT};
        font-weight: 600; padding: 4px 18px;
    }}
    QPushButton#primary:hover {{ background: {ACCENT_HOVER}; }}
    QPushButton#primary:disabled {{
        background: {PANEL_2}; border-color: {BORDER}; color: {TEXT_3};
    }}

    QComboBox, QDoubleSpinBox, QSpinBox, QLineEdit {{
        background: {PANEL_2};
        border: 1px solid {BORDER_STRONG};
        border-radius: {RADIUS_CTRL}px;
        padding: 3px 8px;
        selection-background-color: {ACCENT};
        selection-color: {ON_ACCENT};
    }}
    QComboBox:hover, QDoubleSpinBox:hover, QSpinBox:hover, QLineEdit:hover {{
        background: {HOVER};
    }}
    QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus, QLineEdit:focus {{
        border-color: {FOCUS};
    }}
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
    QAbstractItemView {{
        background: {PANEL_2};
        border: 1px solid {BORDER_STRONG};
        outline: none;
        selection-background-color: {HOVER};
        selection-color: {TEXT};
    }}
    QToolTip {{
        background: {PANEL_2}; color: {TEXT};
        border: 1px solid {BORDER_STRONG}; padding: 4px 6px;
    }}

    QTabWidget::pane {{ border: none; background: {PANEL}; }}
    QTabBar {{ qproperty-drawBase: 0; }}
    QTabBar::tab {{
        background: transparent;
        color: {TEXT_2};
        padding: 6px 12px;
        border: none;
        border-bottom: 2px solid transparent;
    }}
    QTabBar::tab:hover {{ color: {TEXT}; }}
    QTabBar::tab:selected {{ color: {TEXT}; border-bottom-color: {ACCENT}; }}

    QSplitter::handle {{ background: {BG}; }}
    QSplitter::handle:hover {{ background: {FOCUS}; }}

    QSlider::groove:horizontal {{
        height: {GROOVE_H}px; background: {BORDER_STRONG};
        border-radius: {GROOVE_H // 2}px;
    }}
    QSlider::sub-page:horizontal {{
        background: {TEXT_2}; border-radius: {GROOVE_H // 2}px;
    }}
    QSlider::handle:horizontal {{
        background: {ACCENT}; width: 12px; margin: -4px 0; border-radius: 6px;
    }}

    QScrollArea {{ border: none; }}
    QScrollBar:vertical {{
        background: transparent; width: {SCROLLBAR_W}px; margin: 0;
    }}
    QScrollBar:horizontal {{
        background: transparent; height: {SCROLLBAR_W}px; margin: 0;
    }}
    QScrollBar::handle {{
        background: {BORDER_STRONG}; border-radius: {SCROLLBAR_W // 2}px;
        min-height: 24px; min-width: 24px;
    }}
    QScrollBar::handle:hover {{ background: {FOCUS}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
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
