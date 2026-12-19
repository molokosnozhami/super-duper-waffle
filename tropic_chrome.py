"""Painter-made optical chrome layered over the live Qt/OpenGL surface."""

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (QColor, QLinearGradient, QPainter, QPainterPath, QPen,
                         QPixmap, QRadialGradient)
from PyQt6.QtWidgets import QPushButton, QWidget

from aero_theme import stylesheet


def tint(hex_color, alpha):
    result = QColor(hex_color)
    result.setAlpha(alpha)
    return result


def liquid_gradient(rect, stops):
    gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    for where, color, alpha in stops:
        gradient.setColorAt(where, tint(color, alpha))
    return gradient


def bead(painter, x, y, radius, night=False):
    """Small layered water lens with a reversed glint and colored cast."""
    p = painter
    r = QRectF(x-radius, y-radius*.72, 2*radius, radius*1.44)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(tint('#02263e', 70))
    p.drawEllipse(r.translated(.9, 1.5))
    g = QRadialGradient(QPointF(x-radius*.35,y-radius*.34), radius*2.1)
    g.setColorAt(0., tint('#efffff', 231 if not night else 165))
    g.setColorAt(.27, tint('#b8ffef', 119))
    g.setColorAt(.57, tint('#4cb6da', 53))
    g.setColorAt(.88, tint('#104c79', 103))
    g.setColorAt(1., tint('#7ee1e6', 178))
    p.setPen(QPen(tint('#edfcff', 134), .7))
    p.setBrush(g)
    p.drawEllipse(r)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(tint('#ffffff', 215))
    p.drawEllipse(QRectF(x-radius*.55, y-radius*.40, radius*.53, radius*.26))


class GlassPanel(QWidget):
    """Translucent sibling of the GL map; cache static artwork between frames."""
    def __init__(self, variant, parent):
        super().__init__(parent, objectName='glassPanel')
        self.variant = variant
        self.night = False
        self._surface = None
        self._key = None

    def set_night(self, night):
        self.night = night
        self.update()
        for control in self.findChildren(GlassAction):
            control.night = night
            control.update()

    def window_rect(self):
        return self.rect().adjusted(3,3,-3,-5)

    def paintEvent(self, _event):
        ratio = self.devicePixelRatioF()
        key = (self.width(), self.height(), ratio, self.night)
        if self._key != key:
            self._key = key
            self._surface = QPixmap(max(1, round(self.width()*ratio)),
                                   max(1, round(self.height()*ratio)))
            self._surface.setDevicePixelRatio(ratio)
            self._surface.fill(Qt.GlobalColor.transparent)
            p = QPainter(self._surface)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.paint_glass(p)
            p.end()
        p = QPainter(self)
        p.drawPixmap(0,0,self._surface)
        p.end()

    def paint_glass(self, p):
        night = self.night
        r = QRectF(self.window_rect())
        corner = min(23.,r.height()/2)
        for width, alpha, offset in ((6.,24,2.4),(3.8,43,1.9),(1.2,73,1.1)):
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(tint('#093f62',alpha),width))
            p.drawRoundedRect(r.translated(0.,offset),corner,corner)
        p.setPen(Qt.PenStyle.NoPen)
        if night:
            stops = [(0.,'#d3faff',76),(.085,'#5489b4',121),(.24,'#245276',119),
                     (.69,'#183b61',131),(.91,'#354e86',122),(1.,'#92d6ef',101)]
        else:
            stops = [(0.,'#e8fffe',112),(.09,'#67dcec',91),(.28,'#96eaff',74),
                     (.62,'#56bbd2',70),(.86,'#75e4ef',73),(1.,'#b8ffff',130)]
        p.setBrush(liquid_gradient(r,stops))
        p.drawRoundedRect(r,corner,corner)

        p.setBrush(Qt.BrushStyle.NoBrush)
        rim = liquid_gradient(r,[(0.,'#f5ffff',242),(.27,'#bafff1',195),
                                 (.63,'#3a9db7',126),(.9,'#63b6e0',150),(1.,'#ecffff',231)])
        p.setPen(QPen(rim,1.25))
        p.drawRoundedRect(r,corner,corner)
        inset = r.adjusted(2.2,2.0,-2.2,-2.2)
        p.setPen(QPen(liquid_gradient(inset,[(0.,'#ebffff',145),(.26,'#d7ffff',50),
                                            (.65,'#156594',35),(1.,'#d3fffb',155)]),1.6))
        p.drawRoundedRect(inset,corner-2,corner-2)
        self.glints(p,r,corner)

    def glints(self,p,r,corner):
        # A few long glancing reflections and chromatic lens rims, not decals.
        p.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath(QPointF(r.left()+6,r.top()+corner))
        path.quadTo(r.left()+7,r.top()+5,r.left()+corner,r.top()+5)
        path.lineTo(r.left()+r.width()*.56,r.top()+5)
        g = QLinearGradient(r.topLeft(), QPointF(r.left()+r.width()*.57,r.top()))
        for t, c, a in [(0.,'#e8ffff',22),(.09,'#ffffff',184),(.42,'#d7ffff',107),
                        (.57,'#fff3a7',94),(.66,'#ffbfe8',104),(.75,'#adfff2',77),(1.,'#ccffff',0)]:
            g.setColorAt(t,tint(c,a))
        p.setPen(QPen(g,2.25,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
        p.drawPath(path)
        path = QPainterPath(QPointF(r.right()-13,r.bottom()-corner))
        path.quadTo(r.right()-13,r.bottom()-5,r.right()-corner,r.bottom()-5)
        path.lineTo(r.left()+r.width()*.60,r.bottom()-5)
        g = QLinearGradient(r.bottomLeft(),r.bottomRight())
        for t,c,a in [(.57,'#b7ffff',0),(.68,'#a4e8ff',114),(.80,'#bfc9ff',133),
                      (.87,'#ffd9a3',140),(.97,'#ffffff',104),(1.,'#c3fbff',6)]:
            g.setColorAt(t,tint(c,a))
        p.setPen(QPen(g,2.1,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
        p.drawPath(path)
        if self.variant == 'top':
            bead(p,r.left()+r.width()*.20,r.top()+8,3.8,self.night)
            bead(p,r.right()-14,r.top()+13,4.0,self.night)
        elif self.variant == 'rail':
            bead(p,r.right()-11,r.top()+15,5.3,self.night)
            bead(p,r.left()+11,r.bottom()-12,4.4,self.night)
            bead(p,r.left()+22,r.bottom()-9,2.8,self.night)
        elif self.variant == 'dock':
            bead(p,r.right()-12,r.top()+11,4.3,self.night)


def small_icon(p, name, center, color):
    x,y=center.x(),center.y()
    p.setPen(QPen(color,1.65,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,
                  Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    if name in ('plus','minus'):
        p.drawLine(QPointF(x-5,y), QPointF(x+5,y))
        if name=='plus':
            p.drawLine(QPointF(x,y-5), QPointF(x,y+5))
    elif name == 'map':
        path=QPainterPath(QPointF(x-7,y+3))
        path.cubicTo(x-3,y-1,x-5,y-6,x-1,y-6)
        path.cubicTo(x+3,y-6,x+2,y-2,x+7,y-1)
        path.cubicTo(x+8,y+5,x-2,y+7,x-7,y+3)
        p.drawPath(path)
    elif name == 'night':
        path=QPainterPath(QPointF(x+2,y-6))
        path.cubicTo(x-11,y-6,x-8,y+10,x+6,y+4)
        path.cubicTo(x-1,y+4,x-2,y-1,x+2,y-6)
        p.drawPath(path)
    elif name == 'sun':
        p.drawEllipse(QPointF(x,y),3.1,3.1)
        for dx,dy in ((0,1),(0,-1),(1,0),(-1,0),(.7,.7),(.7,-.7),(-.7,.7),(-.7,-.7)):
            p.drawLine(QPointF(x+5*dx,y+5*dy),QPointF(x+7*dx,y+7*dy))
    elif name == 'waves':
        for offset in (-4,1,6):
            path=QPainterPath(QPointF(x-7,y+offset))
            path.cubicTo(x-2,y+offset-5,x+2,y+offset+4,x+7,y+offset-1)
            p.drawPath(path)
    elif name == 'note':
        p.drawRoundedRect(QRectF(x-5.4,y-6.5,10.8,13),2,2)
        for d in (-2.4,1.7):
            p.drawLine(QPointF(x-2.6,y+d), QPointF(x+2.6,y+d))
    elif name == 'frame':
        for dx,dy in ((1,1),(1,-1),(-1,1),(-1,-1)):
            q=QPainterPath(QPointF(x+2.7*dx,y+6.6*dy))
            q.lineTo(x+6.6*dx,y+6.6*dy)
            q.lineTo(x+6.6*dx,y+2.7*dy)
            p.drawPath(q)
    elif name == 'help':
        p.drawEllipse(QPointF(x,y),6.5,6.5)
        q=QPainterPath(QPointF(x-2,y-2.1))
        q.cubicTo(x-1.6,y-5,x+3.1,y-3.4,x+1.6,y-1)
        q.quadTo(x,y+.1,x,y+1)
        p.drawPath(q)
        p.drawPoint(QPointF(x,y+3.4))


class GlassAction(QPushButton):
    """Qt accessibility/click/keyboard state with a custom-painted lens."""
    def __init__(self, text, action, *, glyph='', icon_only=False, strong=False):
        super().__init__(text)
        self.glyph = glyph
        self.icon_only = icon_only
        self.strong = strong
        self.night = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(text)
        self.setToolTip(text)
        self.clicked.connect(action)
        self.setMinimumHeight(34)
        if icon_only:
            self.setFixedSize(38,36)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.7,1.4,-1.7,-2.1)
        radius = min(r.height()/2,16.)
        night = self.night
        active = self.isChecked() or self.isDown()
        hovered = self.underMouse() or self.hasFocus()
        base = '#214b69' if night else ('#adf8d7' if self.strong else '#94e8f4')
        frosted = '#71a6cc' if night else '#ffffff'
        deep = '#123c59' if night else '#50b8dc'
        upper = 168 if hovered else (141 if active else 118)
        if self.strong:
            upper += 25
        grad = liquid_gradient(r, [(0.,frosted,upper),(.23,base,upper),(.44,base,116),
                                   (.52,deep,99),(.91,base,166),(1.,frosted,150)])
        p.setBrush(grad)
        p.setPen(QPen(tint('#e6ffff',222 if hovered or active else 155),1.05))
        p.drawRoundedRect(r,radius,radius)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(tint('#f9ffff',75),.7))
        p.drawRoundedRect(r.adjusted(2.,2.,-2.,-2.),radius-2,radius-2)
        ink=QColor('#f0fbff' if night else '#07344e')
        if self.glyph:
            center=r.center() if self.icon_only else QPointF(r.left()+17,r.center().y())
            small_icon(p,self.glyph,center,ink)
        if not self.icon_only:
            text=r.adjusted(30 if self.glyph else 10,0,-6,0)
            p.setPen(ink)
            p.drawText(text,Qt.AlignmentFlag.AlignVCenter|Qt.AlignmentFlag.AlignLeft,self.text())
        p.end()


def liquid_styles(night):
    ink = '#e3f8ff' if night else '#10364e'
    surface = 'rgba(27,65,95,170)' if night else 'rgba(210,254,255,158)'
    border = 'rgba(174,240,255,185)' if night else 'rgba(231,255,255,236)'
    return stylesheet(night) + f"""
QLineEdit#search, QComboBox#lagoonFilter {{
 color: {ink}; background: {surface}; border: 1px solid {border};
 border-radius: 15px; padding: 5px 12px;
}}
QComboBox#lagoonFilter {{ padding-right: 22px; }}
QLabel[role="glossHeading"] {{ color: {ink}; font-weight: 700; }}
QFrame#notePane {{ border-radius: 0px; }}
"""
