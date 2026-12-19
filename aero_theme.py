"""Painted glass desktop chrome for the Ocean Notes Qt window."""

from dataclasses import dataclass

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPalette, QPen, QRadialGradient
from PyQt6.QtWidgets import QComboBox, QWidget


@dataclass(frozen=True)
class Chrome:
    ink: str
    muted: str
    teal: str
    halo: str
    shell_top: str
    shell_mid: str
    shell_bottom: str
    surface_top: str
    surface_bottom: str
    rim: str
    glint: str
    field_top: str
    field_bottom: str
    paper: str
    button_top: str
    button_shine: str
    button_base: str
    button_end: str
    button_hover: str
    button_checked: str
    primary_top: str
    primary_shine: str
    primary_base: str
    primary_end: str
    primary_ink: str
    danger: str
    selection: str


DAY = Chrome(
    '#173c43', '#355b64', '#086d82', '#78ddee',
    '#cbf3f6', '#e5f5ec', '#b9dfcc', '#fafdff', '#d2eaed',
    '#9abdca', '#ffffff', '#f7fbfd', '#e5f4f6', '#f6fcfd',
    '#ffffff', '#edfaff', '#d7eff2', '#d1e8ec', '#e7fafd', '#b6e7ea',
    '#d5ffb0', '#b0f18b', '#92df68', '#75c956', '#133b23',
    '#9f3447', '#176e82',
)
NIGHT = Chrome(
    '#e2f5fa', '#aed1dd', '#89e7ec', '#8be6ef',
    '#122f43', '#112736', '#0a202b', '#244455', '#173140',
    '#477083', '#6592a4', '#102937', '#1d3947', '#122b38',
    '#3a6379', '#2e5368', '#224657', '#1e4051', '#376b80', '#3d7486',
    '#bbef9b', '#a8e68e', '#79c96c', '#66af56', '#173927',
    '#ffb9c3', '#276376',
)


def theme(night=False):
    return NIGHT if night else DAY


def palette(night):
    c = theme(night)
    p = QPalette()
    roles = QPalette.ColorRole
    for role, color in (
        (roles.Window, c.surface_bottom), (roles.WindowText, c.ink),
        (roles.Base, c.paper), (roles.AlternateBase, c.field_bottom),
        (roles.Text, c.ink), (roles.Button, c.button_base), (roles.ButtonText, c.ink),
        (roles.Highlight, c.selection), (roles.HighlightedText, '#ffffff'),
        (roles.Link, c.teal), (roles.LinkVisited, c.teal),
        (roles.PlaceholderText, c.muted), (roles.ToolTipBase, c.paper),
        (roles.ToolTipText, c.ink),
    ):
        p.setColor(role, QColor(color))
    for role in (roles.Text, roles.ButtonText, roles.WindowText):
        p.setColor(QPalette.ColorGroup.Disabled, role, QColor(c.muted))
    return p


def stylesheet(night):
    c = theme(night)
    return f"""
QWidget {{ color: {c.ink}; }}
QWidget#shell {{
  background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
      stop:0 {c.shell_top}, stop:.47 {c.shell_mid}, stop:1 {c.shell_bottom});
}}
QFrame#sidebar, QFrame#toolbar, QFrame#sceneFrame, QFrame#notePane {{
  border: 1px solid {c.rim}; border-top-color: {c.glint};
  border-radius: 20px;
  background: qlineargradient(x1:0,y1:0,x2:.55,y2:1,
      stop:0 {c.surface_top}, stop:1 {c.surface_bottom});
}}
QFrame#brand, QFrame#statusCard, QFrame#editorSettings {{
  border: 1px solid {c.rim}; border-top-color: {c.glint};
  border-radius: 14px;
  background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
      stop:0 {c.field_top}, stop:1 {c.field_bottom});
}}
QLabel[role="muted"] {{ color: {c.muted}; }}
QLabel[role="section"] {{ color: {c.teal}; font-size: 10px; font-weight: 700; }}
QLabel[role="badge"] {{
  color: {c.teal}; font-size: 10px; font-weight: 700;
  border: 1px solid {c.rim}; border-radius: 10px; padding: 3px 8px;
  background: {c.field_top};
}}
QPushButton, QToolButton, QComboBox {{
  color: {c.ink}; border: 1px solid {c.rim}; border-top-color: {c.glint};
  border-radius: 12px; padding: 7px 12px; min-height: 18px;
  background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
      stop:0 {c.button_top}, stop:.43 {c.button_shine},
      stop:.49 {c.button_base}, stop:1 {c.button_end});
}}
QPushButton:hover, QToolButton:hover, QComboBox:hover {{ background: {c.button_hover}; }}
QPushButton:pressed, QToolButton:pressed, QComboBox:pressed, QPushButton:checked {{
  background: {c.button_checked}; border: 1px solid {c.teal};
}}
QPushButton[nav="true"] {{ text-align: left; padding-left: 13px; }}
QPushButton[role="primary"] {{
  color: {c.primary_ink}; border-color: #659f81; border-top-color: #e3ffc9;
  font-weight: 700;
  background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
      stop:0 {c.primary_top}, stop:.44 {c.primary_shine},
      stop:.50 {c.primary_base}, stop:1 {c.primary_end});
}}
QPushButton[role="primary"]:hover {{ background: {c.primary_top}; }}
QPushButton[role="primary"]:pressed {{ background: {c.primary_base}; }}
QPushButton[role="danger"] {{ color: {c.danger}; }}
QPushButton[role="format"] {{ padding: 5px 9px; font-weight: 700; }}
QToolButton::menu-indicator {{ width: 0px; }}
QPushButton:disabled, QComboBox:disabled {{
  color: {c.muted}; background: {c.field_bottom}; border-color: {c.rim};
}}
QComboBox {{ padding-right: 22px; }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: top right;
  width: 20px; border: 0; }}
QComboBox::down-arrow {{ image: none; }}
QComboBox QAbstractItemView {{
  color: {c.ink}; background: {c.paper}; border: 1px solid {c.rim};
  border-radius: 7px; padding: 3px; selection-background-color: {c.selection};
  selection-color: white; outline: 0;
}}
QComboBox QAbstractItemView::item {{ min-height: 24px; padding: 3px 7px; }}
QLineEdit, QPlainTextEdit, QTextBrowser {{
  color: {c.ink}; background: {c.paper}; border: 1px solid {c.rim};
  border-radius: 10px; padding: 7px 10px;
  selection-background-color: {c.selection}; selection-color: white;
}}
QLineEdit#search {{
  border-radius: 17px;
  background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
      stop:0 {c.field_bottom}, stop:1 {c.field_top});
}}
QLineEdit#noteTitle {{ padding: 8px 11px; }}
QPlainTextEdit, QTextBrowser {{ border-radius: 13px; padding: 11px; }}
QPushButton:focus, QToolButton:focus, QComboBox:focus,
QLineEdit:focus, QPlainTextEdit:focus, QTextBrowser:focus, QCheckBox:focus {{
  border: 1px solid {c.teal};
}}
QCheckBox {{ spacing: 6px; padding: 3px; border: 1px solid transparent; border-radius: 7px; }}
QMenu {{
  color: {c.ink}; background: {c.paper}; border: 1px solid {c.rim};
  border-radius: 8px; padding: 5px;
}}
QMenu::item {{ padding: 6px 16px; border-radius: 5px; }}
QMenu::item:selected {{ color: white; background: {c.selection}; }}
QToolTip {{ border: 1px solid {c.rim}; border-radius: 5px; padding: 4px; }}
QScrollBar:vertical {{ border: 0; width: 10px; background: transparent; margin: 3px 0; }}
QScrollBar::handle:vertical {{ background: {c.rim}; min-height: 23px; border-radius: 4px; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
"""


def preview_css(night):
    c = theme(night)
    return (f'body, p, li {{color: {c.ink};}} '
            f'a {{color: {c.teal};}} '
            f'pre, code, th {{background: {c.field_bottom};}} '
            f'blockquote {{color: {c.muted}; margin-left: 14px;}} '
            f'table {{border-collapse: collapse;}} '
            f'th, td {{padding: 5px 8px; border: 1px solid {c.rim};}}')


def card_colors(night, catalog, selected):
    if night:
        return (('#9d244b5e' if catalog else '#a029465b'), '#e81c3448',
                '#afebf0' if selected else '#748ca7b2', '#e7f7ff', '#c4e0ea')
    return (('#e8f4ffe4' if catalog else '#e8f7fdff'),
            ('#f2bee3d6' if catalog else '#f1d0eaf0'),
            '#3b9fa6' if selected else '#f3ffffff', '#133944', '#30555e')


def place_card(viewport, desired, occupied):
    """Nearest useful free card slot, or None when a tight cluster is crowded."""
    safe = viewport.adjusted(6., 6., -6., -6.)
    if desired.width() > safe.width() or desired.height() > safe.height():
        return None

    # Favor nearby placements so labels do not jump across the whole map.
    h = desired.height() + 8.
    w = desired.width() * .61
    offsets = [(ix*w, iy*h) for ix in range(-2,3) for iy in range(-2,3)]
    offsets.sort(key=lambda d: (d[0]**2+d[1]**2, d[1] < 0, d[0] < 0))
    checked = set()
    for dx,dy in offsets:
        x = max(safe.left(), min(safe.right()-desired.width(), desired.x()+dx))
        y = max(safe.top(), min(safe.bottom()-desired.height(), desired.y()+dy))
        key = (x,y)
        if key in checked:
            continue
        checked.add(key)
        box = QRectF(x, y, desired.width(), desired.height())
        padded = box.adjusted(-4., -4., 4., 4.)
        if not any(other.intersects(padded) for other in occupied):
            return box
    return None


class GlassCombo(QComboBox):
    """Draw a legible chevron consistently across native styles and themes."""
    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        color_group = (QPalette.ColorGroup.Active if self.isEnabled()
                       else QPalette.ColorGroup.Disabled)
        color = self.palette().color(color_group, QPalette.ColorRole.ButtonText)
        p.setPen(QPen(color, 1.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        x = self.width()-12 if self.layoutDirection() == Qt.LayoutDirection.LeftToRight else 12
        y = self.height()/2
        arrow = QPainterPath(QPointF(x-3.5, y-1.6))
        arrow.lineTo(x, y+1.9)
        arrow.lineTo(x+3.5, y-1.6)
        p.drawPath(arrow)
        p.end()


class LagoonOrb(QWidget):
    """Resolution-independent painted wave mark, with no asset dependency."""
    def __init__(self):
        super().__init__()
        self.setFixedSize(44, 44)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(4., 3., 36., 36.)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(9, 61, 75, 58))
        p.drawEllipse(r.translated(0., 2.))
        orb = QRadialGradient(QPointF(17., 11.), 32.)
        orb.setColorAt(0., QColor('#f1fff0'))
        orb.setColorAt(.28, QColor('#a6f1d9'))
        orb.setColorAt(.49, QColor('#5bd6dc'))
        orb.setColorAt(.77, QColor('#208eaf'))
        orb.setColorAt(1., QColor('#155381'))
        p.setPen(QPen(QColor('#9aece7'), .8))
        p.setBrush(orb)
        p.drawEllipse(r)

        clip = QPainterPath()
        clip.addEllipse(r.adjusted(.8, .8, -.8, -.8))
        p.setClipPath(clip)
        swell = QPainterPath(QPointF(0., 28.))
        swell.cubicTo(12., 10., 28., 31., 46., 16.)
        swell.lineTo(46., 44.)
        swell.lineTo(0., 44.)
        swell.closeSubpath()
        wave = QLinearGradient(0., 16., 0., 41.)
        wave.setColorAt(0., QColor(227, 255, 254, 200))
        wave.setColorAt(.35, QColor(121, 218, 234, 138))
        wave.setColorAt(1., QColor(10, 87, 136, 136))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(wave)
        p.drawPath(swell)
        p.setBrush(QColor(255, 255, 255, 170))
        p.drawEllipse(QRectF(11., 9., 7., 4.))
        p.end()
