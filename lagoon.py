"""Single-window desktop shell for the interactive OpenGL lagoon."""
from __future__ import annotations

from hashlib import blake2s
import math
import sys
import time
from pathlib import Path

try:
    import numpy as np
    from PyQt6.QtCore import QPoint, QPointF, QRectF, QSettings, Qt, QTimer, QUrl
    from PyQt6.QtGui import (QColor, QDesktopServices, QFont, QFontMetrics, QIcon,
                             QImage, QKeySequence, QLinearGradient, QPainter, QPen,
                             QPixmap, QShortcut, QSurfaceFormat, QTextDocument)
    from PyQt6.QtOpenGLWidgets import QOpenGLWidget
    from PyQt6.QtWidgets import (QApplication, QCheckBox, QColorDialog, QComboBox, QFrame, QGridLayout,
                                 QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
                                 QFileDialog, QPlainTextEdit, QPushButton, QStackedWidget, QTextBrowser,
                                 QToolButton, QVBoxLayout, QWidget)
    from aero_theme import GlassCombo, LagoonOrb, card_colors, palette, place_card, preview_css
    from tropic_chrome import GlassAction, GlassPanel, liquid_styles
    from renderer import OceanRenderer, look_at, pack_island_mesh, perspective
except ImportError as exc:
    if __name__ != '__main__':
        raise
    print(f'Не удалось загрузить зависимости. Установите их из requirements.txt: {exc}', file=sys.stderr)
    raise SystemExit(75) from exc

from island_appearance import (folder_character_totals, island_content_length, island_scale,
                               landmark_detail, vegetation_count)
from islandgen import island_meshes
from markdown_notes import FONTS, inline
from markdown_preview import (fenced_code, markdown_link, prefix_lines, render_markdown,
                              resolve_image, save_image, verified_image)
import layout as archipelago_layout
from storage import PASTELS, STRUCTURE_LABELS, Store

FOV = math.radians(55)


def button(text, action, *, rail=False, role=None, tooltip=None):
    control = QPushButton(text)
    if rail:
        control.setProperty('nav', True)
    if role:
        control.setProperty('role', role)
    if tooltip:
        control.setToolTip(tooltip)
    control.setCursor(Qt.CursorShape.PointingHandCursor)
    control.clicked.connect(action)
    return control


def label(text, role=None):
    control = QLabel(text)
    if role:
        control.setProperty('role', role)
    return control


def field_in_row(field, extra):
    host = QWidget()
    row = QHBoxLayout(host)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(6)
    row.addWidget(field, 1)
    row.addWidget(extra)
    return host


def snippet(content):
    return ' '.join(''.join(piece for piece, _ in inline(content[:800])).split())


class Lagoon(QOpenGLWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.renderer = OceanRenderer()
        self.meshes = {}
        self.scales = {}
        self.cards = []
        self.view_projection = None
        self.overlay = CardOverlay(self)
        self.query = ''
        self.folder_filter = None
        self.phase = 0.
        self.paused = False
        self.night = False
        self.night_factor = 0.
        self.last = time.monotonic()
        self.target = np.zeros(3)
        self.distance = 33.
        self.yaw = -.10
        self.pitch = 1.18
        self.drag = None
        self.frame_pending = True
        self.geometry_dirty = True
        self.failed = None
        self.failure_reported = False
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.clock = QTimer(self, interval=30)
        self.clock.timeout.connect(self.tick)
        self.clock.start()
        self.setAccessibleName("Карта островов")

    def tick(self):
        now = time.monotonic()
        elapsed = max(0., min(now - self.last, .09))
        self.last = now
        if not self.isVisible():
            return
        target = float(self.night)
        transitioning = self.night_factor != target
        if transitioning:
            step = 1.65 * elapsed
            self.night_factor += max(-step, min(step, target-self.night_factor))
            if abs(target - self.night_factor) < .001:
                self.night_factor = target
        if not self.paused:
            self.phase += elapsed
        if transitioning or not self.paused:
            self.update()

    def set_night(self, enabled, immediate=False):
        self.night = bool(enabled)
        if immediate or not self.isVisible():
            self.night_factor = float(self.night)
        self.update()

    def initializeGL(self):
        try:
            self.renderer = OceanRenderer()
            self.renderer.init_gl()
            self.geometry_dirty = True
        except Exception as exc:
            self.failed = str(exc)
            QTimer.singleShot(0, lambda: self.host.graphics_failed() if self.failed else None)

    def resizeGL(self, _width, _height):
        self.overlay.setGeometry(self.rect())
        if not self.drag:
            self.frame_pending = True

    def matching(self, note):
        if self.folder_filter is not None and (note.get('folder') or '') != self.folder_filter:
            return False
        return not self.query or self.query in (note['title'] + '\n' + note['content']).casefold()

    def frame(self):
        # Nearly overhead by default; right-drag can still reveal the horizon.
        islands = self.host.store.islands
        if self.folder_filter is not None:
            islands = [n for n in islands if (n.get('folder') or '') == self.folder_filter]
        self.target[:] = 0.
        self.yaw, self.pitch = -.17, 1.18
        self.distance = 18.
        if islands:
            forward = np.array([math.sin(self.yaw), math.cos(self.yaw)])
            right = np.array([forward[1], -forward[0]])
            centres = np.array([(n['x'],n['z']) for n in islands])
            aspect = max(self.width(), 1) / max(self.height(), 1)
            totals = folder_character_totals(islands)
            padding = np.array([island_scale(island_content_length(n, totals),
                                n.get('kind', 'note'), base=2.1)*1.12 for n in islands])
            centre_x, centre_z = centres @ right, centres @ forward
            midx = ((centre_x-padding).min() + (centre_x+padding).max())*.5
            midz = ((centre_z-padding).min() + (centre_z+padding).max())*.5
            # Project bounding samples instead of a fixed map radius. Near
            # islands and taller monuments need slightly more perspective room.
            angle = np.linspace(0, math.tau, 12, endpoint=False)
            x = (centre_x-midx)[:,None] + np.cos(angle)*padding[:,None]
            z = (centre_z-midz)[:,None] + np.sin(angle)*padding[:,None]
            y = np.array([radius*(1.38 if n.get('kind') == 'catalog' else .72)
                          for n,radius in zip(islands,padding)])[:,None]
            sinp, cosp = math.sin(self.pitch), math.cos(self.pitch)
            hfov = math.tan(FOV*.5)
            max_w = max(.56, .86 - 65/max(self.width(), 215))
            horizontal = np.abs(x)/(hfov*aspect*max_w)
            lo = -z*sinp
            hi = lo + y*cosp
            vertical = np.maximum(np.abs(lo),np.abs(hi))/(hfov*.82)
            depth = z*cosp+y*sinp
            self.distance = max(13., float(np.max(depth+np.maximum(horizontal, vertical))))
            # Compensate for the overlaid tool rail without detaching the
            # map origin or altering the stored island positions.
            shift = min(.205, 160/max(self.width(), 215))
            target = right*(midx-self.distance*hfov*aspect*shift) + forward*midz
            self.target[[0,2]] = target
        self.frame_pending = False
        self.update()

    def zoom(self, steps):
        self.distance = min(390.,max(8.,self.distance*math.exp(-steps*.16)))
        self.update()

    def camera(self):
        c = math.cos(self.pitch)
        offset = self.distance * np.array([math.sin(self.yaw) * c, math.sin(self.pitch), math.cos(self.yaw) * c])
        return self.target + offset

    def paintGL(self):
        if self.failed:
            return
        try:
            self.draw_frame()
        except Exception as exc:
            self.failed = str(exc)
            QTimer.singleShot(0, lambda: self.host.graphics_failed() if self.failed else None)

    def draw_frame(self):
        if self.frame_pending:
            self.frame()
        if self.geometry_dirty:
            batch = {}
            totals = folder_character_totals(self.host.store.islands)
            self.scales = {}
            for n in self.host.store.islands:
                iid = n['id']
                color = self.host.store.folder_color(n.get('folder', ''))
                kind = n.get('kind', 'note')
                structure = n.get('structure', 'none') if kind == 'catalog' else 'none'
                content_len = island_content_length(n, totals)
                self.scales[iid] = island_scale(content_len, kind, base=2.1)
                sig = (color, kind, structure, vegetation_count(content_len, kind),
                       landmark_detail(content_len) if kind == 'catalog' else 0)
                if iid not in self.meshes or self.meshes[iid][0] != sig:
                    seed = int.from_bytes(blake2s(iid.encode(), digest_size=4).digest(), 'big')
                    pieces = island_meshes(color, seed, kind=kind, structure=structure,
                                            content_len=content_len)
                    # These local meshes share their transform, so keep one
                    # draw call and one VAO per island.
                    self.meshes[iid] = sig, [pack_island_mesh(pieces)]
                batch[iid] = self.meshes[iid]
            self.meshes = batch
            self.renderer.upload_islands({iid: item[1] for iid, item in batch.items()})
            self.geometry_dirty = False
        w, h = max(self.width(), 1), max(self.height(), 1)
        ratio = self.devicePixelRatioF()
        self.renderer.width, self.renderer.height = round(w*ratio), round(h*ratio)
        self.renderer.set_viewport()
        eye = self.camera()
        islands = self.host.store.islands
        from OpenGL.GL import (glDisable, glDepthMask, glColorMask, glUseProgram,
                               GL_SCISSOR_TEST, GL_BLEND, GL_TRUE)
        glDisable(GL_SCISSOR_TEST)
        glDisable(GL_BLEND)
        glDepthMask(GL_TRUE)
        glColorMask(True, True, True, True)
        self.renderer.render(self.phase, eye, self.target, islands, self.host.selected,
                             self.scales, {}, lagoon=True, night=self.night_factor,
                             glass_regions=self.host.glass_regions())
        vp = perspective(FOV, self.renderer.width/self.renderer.height, .1, 850.) @ look_at(eye, self.target, (0,1,0))
        glUseProgram(0)
        self.view_projection = vp
        self.overlay.update()

    def mousePressEvent(self, event):
        self.setFocus()
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            self.drag = event.button(), event.position(), event.position()

    def mouseMoveEvent(self, event):
        if not self.drag:
            return
        which, start, last = self.drag
        delta = event.position()-last
        self.drag = which, start, event.position()
        if which == Qt.MouseButton.RightButton:
            self.yaw -= delta.x()*.006
            self.pitch = min(1.52,max(.19,self.pitch+delta.y()*.006))
        elif (event.position()-start).manhattanLength() > 5:
            s = self.distance / max(self.height(), 1)
            c, a = math.cos(self.yaw), math.sin(self.yaw)
            self.target += np.array([-c*delta.x()+a*delta.y(),0,a*delta.x()+c*delta.y()])*s
        self.update()

    def mouseReleaseEvent(self, event):
        drag, self.drag = self.drag, None
        if drag and drag[0] == Qt.MouseButton.LeftButton and (event.position()-drag[1]).manhattanLength() <= 5:
            for box, iid in reversed(self.cards):
                if box.contains(event.position()):
                    self.host.open_note(iid)
                    break

    def wheelEvent(self, event):
        self.zoom(event.angleDelta().y()/120)


class CardOverlay(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)

    def paintEvent(self, _event):
        lagoon = self.parentWidget()
        vp = lagoon.view_projection
        if vp is None:
            return
        w, h = self.width(), self.height()
        lagoon.cards = []
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            title_font = QFont('Noto Sans', 10, QFont.Weight.DemiBold)
            body_font = QFont('Noto Sans', 9)
            body_metrics = QFontMetrics(body_font)
            visible = [n for n in lagoon.host.store.islands if lagoon.matching(n)]
            positions = {}
            footprints = {}
            right_x, right_z = math.cos(lagoon.yaw), -math.sin(lagoon.yaw)
            for n in visible:
                if n.get('kind') == 'catalog':
                    # Offset the card towards the near shore so it does not
                    # cover the landmark at the summit.
                    reach = 1.02 * lagoon.scales.get(n['id'], 5.25)
                    x_offset, z_offset = math.sin(lagoon.yaw) * reach, math.cos(lagoon.yaw) * reach
                    anchor = (n['x'] + x_offset, .16, n['z'] + z_offset, 1.)
                else:
                    anchor = (n['x'], .31, n['z'], 1.)
                clip = vp @ np.array(anchor)
                if clip[3] <= 0:
                    continue
                x, y = (clip[0]/clip[3]+1)*w/2, (1-clip[1]/clip[3])*h/2
                if 0 <= x <= w and 0 <= y <= h:
                    positions[n['id']] = (x, y)
                    reach = lagoon.scales.get(n['id'], 2.1)
                    extent = []
                    for edge in (-1,1):
                        point=vp@np.array((n['x']+edge*reach*right_x, .2,
                                           n['z']+edge*reach*right_z, 1.))
                        if point[3] > 0:
                            extent.append(point[0]/point[3]*w*.5)
                    footprints[n['id']] = abs(extent[1]-extent[0]) if len(extent)==2 else 90.
            # Visible tether lines connect subordinate notes to their catalog.
            for n in visible:
                parent = n.get('parent')
                if parent in positions and n['id'] in positions:
                    x1, y1 = positions[parent]
                    x2, y2 = positions[n['id']]
                    color = QColor(lagoon.host.store.folder_color(n.get('folder', '')))
                    color.setAlpha(210)
                    p.setPen(QPen(color, 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                    p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor('#fff4cf'))
                    p.drawEllipse(QPointF((x1+x2)/2, (y1+y2)/2), 2.5, 2.5)
            visible.sort(key=lambda n: (
                n['id'] != lagoon.host.selected, n.get('kind') != 'catalog', n['id']))
            allocated = [QRectF(rx*w, ry*h, rw*w, rh*h)
                         for rx,ry,rw,rh in lagoon.host.glass_regions()]
            drawn = []
            viewport = QRectF(0., 0., w, h)
            for n in visible:
                if n['id'] not in positions:
                    continue
                x, y = positions[n['id']]
                title = n['title'].strip().splitlines()[0] if n['title'].strip() else 'Без названия'
                if n.get('kind') == 'catalog':
                    title = '★ ' + title
                folder = n.get('folder') or ''
                footprint = footprints[n['id']]
                title_width = QFontMetrics(title_font).horizontalAdvance(title)
                width = min(198., max(135., .91*footprint, title_width+23.))
                text_width = int(width-22)
                remaining = snippet(n['content']).split()
                lines = []
                while remaining and len(lines) < 2:
                    current = remaining.pop(0)
                    while remaining and body_metrics.horizontalAdvance(current+' '+remaining[0]) <= text_width:
                        current += ' '+remaining.pop(0)
                    if remaining and len(lines) == 1:
                        current += '…'
                    lines.append(body_metrics.elidedText(current,Qt.TextElideMode.ElideRight,text_width))
                height = 30 + 15*len(lines)
                desired = QRectF(x-width/2, y-height*.52, width, height)
                box = place_card(viewport, desired, allocated)
                if box is None:
                    # If the shoreline is too crowded, the lower-priority
                    # notes remain reachable through search or a closer zoom.
                    continue
                allocated.append(box)
                drawn.append((n, folder, title, lines, box, QPointF(x,y)))

            # Small leaders differentiate displaced labels from real island
            # tethers. Paint them first so overlapping lines cannot cross text.
            for _note, _folder, _title, _lines, box, anchor in drawn:
                if box.adjusted(-10.,-10.,10.,10.).contains(anchor):
                    continue
                lead = QColor('#b9e8ef' if lagoon.night else '#ebffff')
                lead.setAlpha(155)
                p.setPen(QPen(lead, 1.15))
                edge = QPointF(max(box.left(), min(anchor.x(), box.right())),
                               max(box.top(), min(anchor.y(), box.bottom())))
                p.drawLine(anchor, edge)

            for n, folder, title, lines, box, _anchor in drawn:
                width = box.width()
                for expansion, alpha in ((3, 13), (1, 40)):
                    shadow = box.adjusted(-expansion, -expansion, expansion, expansion).translated(0, 4)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(9,43,65,alpha))
                    p.drawRoundedRect(shadow, 11, 11)
                is_catalog = n.get('kind') == 'catalog'
                upper, lower, border, ink, muted = card_colors(
                    lagoon.night, is_catalog, n['id'] == lagoon.host.selected)
                fill = QLinearGradient(box.topLeft(), box.bottomLeft())
                fill.setColorAt(0, QColor(upper))
                if not lagoon.night:
                    fade = QColor(upper)
                    fade.setAlpha(194)
                    fill.setColorAt(0, fade)
                    fade = QColor(lower)
                    fade.setAlpha(169)
                    fill.setColorAt(1, fade)
                else:
                    fill.setColorAt(.46, QColor(upper))
                    fill.setColorAt(.52, QColor(lower))
                    fill.setColorAt(1, QColor(lower))
                p.setBrush(fill)
                p.setPen(QPen(QColor(border), 1.35))
                p.drawRoundedRect(box, 10, 10)
                # Rim highlight and archipelago colour remain distinct.
                p.setPen(QPen(QColor(255,255,255,76), .65))
                p.drawLine(QPointF(box.x()+12,box.y()+2), QPointF(box.right()-13,box.y()+2))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(lagoon.host.store.folder_color(folder)))
                p.drawRoundedRect(QRectF(box.x()+4, box.y()+8, 3, box.height()-16), 1.5, 1.5)
                p.setPen(QColor(ink))
                p.setFont(title_font)
                elided = QFontMetrics(title_font).elidedText(title, Qt.TextElideMode.ElideRight, int(width-21))
                p.drawText(QPointF(box.x()+12, box.y()+19), elided)
                p.setPen(QColor(muted))
                p.setFont(body_font)
                for i, line in enumerate(lines):
                    p.drawText(QPointF(box.x()+12, box.y()+35+i*15), line)
                lagoon.cards.append((box, n['id']))
        finally:
            p.end()


def color_icon(color):
    pix = QPixmap(14, 14)
    pix.fill(QColor(color))
    return QIcon(pix)


class NotePreview(QTextBrowser):
    """Render inert HTML; resolve images only from the active note's files."""

    def __init__(self):
        super().__init__(openExternalLinks=False, openLinks=False, readOnly=True)
        self.note_dir = None
        self.legacy_root = None

    def loadResource(self, resource_type, url):
        if resource_type != QTextDocument.ResourceType.ImageResource.value or self.note_dir is None:
            return None
        path = resolve_image(self.note_dir, url.toString(QUrl.ComponentFormattingOption.FullyEncoded),
                             legacy_root=self.legacy_root)
        if path is not None:
            try:
                payload, _ = verified_image(path)
                return QImage.fromData(payload)
            except (OSError, ValueError):
                pass
        # Do not let the stock browser try URL/absolute-path loading.
        return QImage()


class NotePane(QFrame):
    ROOT_FOLDER = 'Без архипелага'
    NO_PARENT = '— без главного острова —'

    def __init__(self, host, note):
        super().__init__(objectName='notePane')
        self.host, self.iid = host, note['id']
        self.saved_parent = note.get('parent', '')
        self.ready = False
        self.layout = QVBoxLayout(self)
        self.layout.setSpacing(9)
        self.layout.setContentsMargins(15, 13, 15, 13)

        head = QHBoxLayout()
        head.addWidget(button('‹  Карта', self.close_note, tooltip='К островам (Esc)'))
        head.addWidget(label('РЕДАКТОР ЗАМЕТКИ', 'section'))
        head.addStretch(1)
        self.catalog = QCheckBox('Главный остров')
        self.catalog.setChecked(note.get('kind') == 'catalog')
        head.addWidget(self.catalog)
        head.addWidget(button('Сохранить', self.save, role='primary', tooltip='Ctrl+S'))
        self.layout.addLayout(head)

        self.title = QLineEdit(note['title'], objectName='noteTitle', placeholderText='Название острова')
        self.title.setAccessibleName('Название острова')
        self.title.setFont(QFont('Noto Sans', 16, QFont.Weight.DemiBold))
        self.layout.addWidget(self.title)

        settings = QFrame(objectName='editorSettings')
        grid = QGridLayout(settings)
        grid.setContentsMargins(10, 7, 10, 8)
        grid.setVerticalSpacing(3)
        grid.setHorizontalSpacing(10)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self.folder = GlassCombo()
        self.folder.setAccessibleName('Архипелаг')
        add = button('+', self.add_folder, tooltip='Создать архипелаг')
        add.setAccessibleName('Создать архипелаг')
        self.parent = GlassCombo()
        self.parent.setAccessibleName('Связь с главным островом')
        self.parent.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.parent.setMinimumContentsLength(12)
        self.structure = GlassCombo()
        self.structure.setAccessibleName('Строение на главном острове')
        for key, name in STRUCTURE_LABELS.items():
            self.structure.addItem(name, key)
        self.structure.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.structure.setMinimumContentsLength(12)
        self.structure.currentIndexChanged.connect(self.on_structure_changed)
        self.sand = GlassCombo()
        self.sand.setAccessibleName('Цвет песка архипелага')
        for index, color in enumerate(PASTELS, 1):
            self.sand.addItem(color_icon(color), f'Песок {index}', color)
        self.sand.activated.connect(self.pick_palette_sand)
        grid.addWidget(label('АРХИПЕЛАГ', 'section'), 0, 0)
        grid.addWidget(label('СВЯЗЬ С ГЛАВНЫМ ОСТРОВОМ', 'section'), 0, 1)
        grid.addWidget(field_in_row(self.folder, add), 1, 0)
        grid.addWidget(self.parent, 1, 1)
        grid.addWidget(label('СТРОЕНИЕ', 'section'), 2, 0)
        grid.addWidget(label('ПЕСОК АРХИПЕЛАГА', 'section'), 2, 1)
        grid.addWidget(self.structure, 3, 0)
        grid.addWidget(field_in_row(self.sand, button('Цвет…', self.custom_sand,
                                                     tooltip='Выбрать цвет песка')), 3, 1)
        self.layout.addWidget(settings)

        tools = QHBoxLayout()
        tools.setSpacing(5)
        bold = button('B', lambda: self.wrap('**', '**'), role='format', tooltip='Жирный (Ctrl+B)')
        bold.setAccessibleName('Жирный текст')
        tools.addWidget(bold)
        italic = button('I', lambda: self.wrap('*', '*'), role='format', tooltip='Курсив (Ctrl+I)')
        italic.setAccessibleName('Курсив')
        tools.addWidget(italic)
        fonts = GlassCombo()
        fonts.addItems(['Шрифт', *FONTS])
        fonts.activated.connect(lambda i: self.font_choice(fonts, i))
        tools.addWidget(fonts)
        tools.addWidget(button('Цвет', self.pick_color, tooltip='Цвет текста'))
        menu_button = QToolButton(text='Вставка ▾')
        menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        insert_menu = QMenu(menu_button)
        insert_items = (
            ('Ссылка…', self.insert_link),
            ('Изображение по ссылке…', lambda: self.insert_link(image=True)),
            ('Изображение из файла…', self.insert_image),
            ('Таблица', self.insert_table),
            ('Блок кода', self.insert_code_block),
            ('Цитата', lambda: self.prefix_lines('> ')),
            ('Маркированный список', lambda: self.prefix_lines('- ')),
            ('Нумерованный список', lambda: self.prefix_lines(lambda i: f'{i}. ')),
            ('Задача', lambda: self.prefix_lines('- [ ] ')),
            ('Разделитель', lambda: self.insert_block('---\n')),
            ('Заголовок', lambda: self.prefix_lines('## ')),
            ('Зачёркнутый текст', lambda: self.wrap('~~', '~~')),
            ('Встроенный код', lambda: self.wrap('`', '`')),
            ('Сноска', lambda: self.insert_text('[^1]')),
            ('Определение сноски', lambda: self.insert_block('[^1]: Текст сноски')),

        )
        for menu_label, action in insert_items:
            insert_menu.addAction(menu_label, action)
        menu_button.setMenu(insert_menu)
        tools.addWidget(menu_button)
        tools.addStretch(1)
        self.toggle = button('Просмотр', self.preview, tooltip='Переключить Markdown и предпросмотр')
        tools.addWidget(self.toggle)
        self.layout.addLayout(tools)

        self.pages = QStackedWidget()
        self.source = QPlainTextEdit(note['content'])
        self.source.setAccessibleName('Текст заметки Markdown')
        self.source.setFont(QFont('Noto Sans Mono', 11))
        self.source.setUndoRedoEnabled(True)
        self.source.setTabStopDistance(QFontMetrics(self.source.font()).horizontalAdvance(' ') * 4)
        self.reading = NotePreview()
        self.reading.setAccessibleName('Предпросмотр заметки')
        self.reading.document().setDefaultFont(QFont('Noto Sans', 11))
        self.reading.anchorClicked.connect(self.open_link)
        self.pages.addWidget(self.source)
        self.pages.addWidget(self.reading)
        self.layout.addWidget(self.pages, 1)

        footer = QHBoxLayout()
        self.mode_badge = label('MARKDOWN', 'badge')
        footer.addWidget(self.mode_badge)
        footer.addStretch(1)
        footer.addWidget(button('Удалить остров', self.remove, role='danger'))
        self.layout.addLayout(footer)

        self.fill_folders(note.get('folder', ''))
        self.refresh_parents(self.saved_parent)
        self.catalog.toggled.connect(self.on_catalog_toggled)
        self.folder.currentIndexChanged.connect(self.on_folder_changed)
        self.ready = True
        self.sync_sand()
        self.sync_structure(note)
        QShortcut(QKeySequence('Ctrl+S'), self, activated=self.save)
        QShortcut(QKeySequence('Ctrl+B'), self, activated=lambda: self.wrap('**', '**'))
        QShortcut(QKeySequence('Ctrl+I'), self, activated=lambda: self.wrap('*', '*'))
        QShortcut(QKeySequence('Ctrl+K'), self, activated=self.insert_link)
        QShortcut(QKeySequence('Ctrl+Shift+I'), self, activated=self.insert_image)
        QShortcut(QKeySequence('Ctrl+Return'), self, activated=self.preview)
        QShortcut(QKeySequence('Escape'), self, activated=self.close_note)

    # ---------------- archipelago / catalog helpers ----------------
    def current_folder(self):
        label = self.folder.currentText()
        return '' if label in ('', self.ROOT_FOLDER) else label

    def fill_folders(self, selected=''):
        self.folder.blockSignals(True)
        self.folder.clear()
        self.folder.addItem(self.ROOT_FOLDER, '')
        for folder in self.host.store.folders():
            self.folder.addItem(folder, folder)
        index = self.folder.findData(selected or '')
        self.folder.setCurrentIndex(max(0, index))
        self.folder.blockSignals(False)

    def on_folder_changed(self, _index=0):
        if self.ready:
            self.refresh_parents()
            self.sync_sand()
            self.sync_structure()

    def refresh_parents(self, preferred=None):
        if preferred is None:
            preferred = self.parent.currentData() or self.saved_parent
        folder = self.current_folder()
        self.parent.blockSignals(True)
        self.parent.clear()
        self.parent.addItem(self.NO_PARENT, '')
        for note in self.host.store.islands:
            if (note['id'] != self.iid and note.get('kind') == 'catalog'
                    and (note.get('folder') or '') == folder):
                title = (note.get('title') or 'Без названия').strip().splitlines()[0][:40]
                self.parent.addItem(title, note['id'])
        index = self.parent.findData(preferred or '')
        self.parent.setCurrentIndex(max(0, index))
        self.parent.blockSignals(False)

    def sync_sand(self):
        index = self.sand.findData(self.host.store.folder_color(self.current_folder()))
        if index >= 0:
            self.sand.blockSignals(True)
            self.sand.setCurrentIndex(index)
            self.sand.blockSignals(False)

    def sync_structure(self, note=None):
        folder = self.current_folder()
        structure = self.host.store.folder_structure(folder)
        if note and note.get('kind') == 'catalog':
            structure = note.get('structure', structure)
        index = self.structure.findData(structure or 'none')
        self.structure.blockSignals(True)
        self.structure.setCurrentIndex(max(0, index))
        self.structure.blockSignals(False)
        self.structure.setEnabled(self.catalog.isChecked())

    def on_catalog_toggled(self, _checked):
        self.structure.setEnabled(self.catalog.isChecked())
        self.refresh_parents()

    def on_structure_changed(self, _index=0):
        if not self.ready or not self.catalog.isChecked():
            return
        structure = self.structure.currentData() or 'none'
        try:
            self.host.store.set_folder_structure(self.current_folder(), structure)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Строение не сохранено', str(exc))
            return
        self.host.lagoon.geometry_dirty = True
        self.host.lagoon.update()

    def add_folder(self):
        name, ok = QInputDialog.getText(self, 'Новый архипелаг',
                                        'Название директории для заметок:')
        if not ok or not name.strip():
            return
        try:
            folder = self.host.store.create_folder(name)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Архипелаг не создан', str(exc))
            return
        self.fill_folders(folder)
        self.refresh_parents()
        self.sync_sand()
        self.sync_structure()
        self.host.refresh_folder_filter()
        self.host.lagoon.geometry_dirty = True
        self.host.lagoon.frame_pending = True
        self.host.status.setText(f'Архипелаг «{folder}» создан — главный остров уже в центре')

    def pick_palette_sand(self, index):
        color = self.sand.itemData(index)
        if color:
            self.apply_sand(color)

    def custom_sand(self):
        color = QColorDialog.getColor(QColor(self.host.store.folder_color(self.current_folder())),
                                      self, 'Цвет песка архипелага')
        if color.isValid():
            self.apply_sand(color.name())

    def apply_sand(self, color):
        folder = self.current_folder()
        try:
            self.host.store.set_folder_color(folder, color)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Цвет не сохранён', str(exc))
            return
        self.sync_sand()
        self.host.lagoon.geometry_dirty = True
        self.host.lagoon.update()
        self.host.status.setText(f'Цвет песка «{folder or self.ROOT_FOLDER}» обновлён')

    # ---------------- editing ----------------
    def activate_source(self):
        self.pages.setCurrentWidget(self.source)
        self.toggle.setText('Просмотр')
        self.mode_badge.setText('MARKDOWN')
        self.source.setFocus()

    def insert_text(self, text):
        self.activate_source()
        cursor = self.source.textCursor()
        cursor.insertText(text)
        self.source.setTextCursor(cursor)

    def insert_block(self, text):
        self.activate_source()
        cursor = self.source.textCursor()
        cursor.beginEditBlock()
        if cursor.hasSelection():
            cursor.removeSelectedText()
        prefix = '' if cursor.atBlockStart() else '\n\n'
        suffix = '' if cursor.atBlockEnd() else '\n\n'
        cursor.insertText(prefix + text + suffix)
        cursor.endEditBlock()
        self.source.setTextCursor(cursor)

    def prefix_lines(self, marker):
        self.activate_source()
        cursor = self.source.textCursor()
        doc = cursor.document()
        start = doc.findBlock(cursor.selectionStart())
        end_pos = cursor.selectionEnd()
        end = doc.findBlock(end_pos)
        if cursor.hasSelection() and end.position() == end_pos:
            end = end.previous()
        cursor.setPosition(start.position())
        cursor.setPosition(end.position() + end.length() - 1, cursor.MoveMode.KeepAnchor)
        selected = cursor.selectedText().replace('\u2029', '\n')
        fn = marker if callable(marker) else lambda _i: marker
        cursor.insertText(prefix_lines(selected, fn))
        cursor.setPosition(start.position(), cursor.MoveMode.KeepAnchor)
        self.source.setTextCursor(cursor)

    def insert_table(self):
        self.insert_block('| Столбец 1 | Столбец 2 |\n| --- | --- |\n| Значение | Значение |\n')

    def insert_code_block(self):
        selected = self.source.textCursor().selectedText().replace('\u2029', '\n')
        self.insert_block(fenced_code(selected or 'код') + '\n')

    def insert_link(self, *, image=False):
        selected = self.source.textCursor().selectedText().replace('\u2029', ' ')
        url, ok = QInputDialog.getText(self, 'Вставить ссылку', 'Адрес:')
        if ok and url.strip():
            self.insert_text(markdown_link(selected or ('изображение' if image else 'ссылка'),
                                           url, image=image))

    def insert_image(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Вставить изображение', '',
            'Изображения (*.png *.jpg *.jpeg *.gif *.bmp *.webp);;Все файлы (*)')
        if not path:
            return
        try:
            url = save_image(self.host.store, self.iid, Path(path))
        except (OSError, ValueError, ImportError) as exc:
            QMessageBox.warning(self, 'Не удалось вставить изображение', str(exc))
            return
        self.insert_text(markdown_link(Path(path).stem, url, image=True))

    def find_in_note(self):
        self.activate_source()
        query, ok = QInputDialog.getText(self, 'Найти в заметке', 'Текст:')
        if not ok or not query:
            return
        found = self.source.find(query)
        if not found:
            cursor = self.source.textCursor()
            cursor.movePosition(cursor.MoveOperation.Start)
            self.source.setTextCursor(cursor)
            found = self.source.find(query)
        if not found:
            self.host.status.setText('Совпадений нет')

    def open_link(self, url):
        if url.isRelative() and not url.path() and url.hasFragment():
            self.reading.scrollToAnchor(url.fragment())
            return
        scheme = url.scheme().lower()
        if scheme not in {'http', 'https', 'mailto'}:
            self.host.status.setText('Открываются только http, https и mailto-ссылки')
            return
        QDesktopServices.openUrl(url)

    def wrap(self, before, after):
        self.activate_source()
        cursor = self.source.textCursor()
        if cursor.hasSelection():
            start = cursor.selectionStart()
            text = cursor.selectedText().replace('\u2029', '\n')
            result = '\n'.join(line[:len(line)-len(line.lstrip())] + before + line.strip() + after
                               + line[len(line.rstrip()):] if line.strip() else line
                               for line in text.split('\n'))
            cursor.insertText(result)
            end = cursor.position()
            cursor.setPosition(start)
            cursor.setPosition(end, cursor.MoveMode.KeepAnchor)
            self.source.setTextCursor(cursor)
        else:
            cursor.insertText(before)
            middle = cursor.position()
            cursor.insertText(after)
            cursor.setPosition(middle)
            self.source.setTextCursor(cursor)

    def font_choice(self, box, i):
        if i:
            self.wrap(f'<span style="font-family:{FONTS[box.itemText(i)]}">','</span>')
            box.setCurrentIndex(0)

    def pick_color(self):
        color = QColorDialog.getColor(QColor('#176963'), self, 'Цвет текста')
        if color.isValid():
            self.wrap(f'<span style="color:{color.name()}">','</span>')

    def preview(self):
        if self.pages.currentWidget() is self.reading:
            self.activate_source()
            return
        try:
            self.reading.note_dir = self.host.store.note_directory(self.iid)
            self.reading.legacy_root = self.host.store.dir / 'attachments' / self.iid
            self.reading.document().setDefaultStyleSheet(preview_css(self.host.lagoon.night))
            self.reading.setHtml(render_markdown(self.source.toPlainText(), plain_checkboxes=True))
        except (ImportError, OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Ошибка предпросмотра Markdown', str(exc))
            return
        self.pages.setCurrentWidget(self.reading)
        self.toggle.setText('Редактировать')
        self.mode_badge.setText('ПРЕДПРОСМОТР')
        self.reading.setFocus()

    def save(self):
        try:
            self.host.store.update(
                self.iid,
                title=self.title.text().strip(),
                content=self.source.toPlainText(),
                folder=self.current_folder(),
                kind='catalog' if self.catalog.isChecked() else 'note',
                parent=self.parent.currentData() or '',
                structure=self.structure.currentData() or 'none')
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self,'Заметка не сохранена',str(exc))
            return False
        self.saved_parent = self.parent.currentData() or ''
        self.host.refresh_folder_filter()
        self.host.lagoon.geometry_dirty = True
        self.host.lagoon.frame_pending = True
        self.host.filter(self.host.search.text())
        self.host.status.setText('Заметка сохранена')
        return True

    def close_note(self):
        if self.save():
            self.host.show_map()

    def remove(self):
        if QMessageBox.question(self,'Удалить остров?','Заметка будет удалена с диска.') != QMessageBox.StandardButton.Yes:
            return
        try:
            self.host.store.remove(self.iid)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self,'Остров не удалён',str(exc))
            return
        self.host.lagoon.geometry_dirty = True
        self.host.selected = None
        self.host.refresh_folder_filter()
        self.host.show_map()


class LagoonShell(QWidget):
    def __init__(self, owner):
        super().__init__(objectName='shell')
        self.owner = owner

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.owner.position_panels()


class Window(QMainWindow):
    def __init__(self, store, display_settings=None):
        super().__init__()
        self.store = store
        self.display_settings = (QSettings('Ocean Notes', 'Ocean Notes')
                                 if display_settings is None else display_settings)
        self.selected = None
        self.editor = None
        self.setWindowTitle('Ocean Notes')
        self.resize(1240, 760)
        self.setMinimumSize(780, 560)
        self.shell = LagoonShell(self)
        self.setCentralWidget(self.shell)
        scene_layout = QVBoxLayout(self.shell)
        scene_layout.setContentsMargins(0,0,0,0)
        self.stack = QStackedWidget()
        self.lagoon = Lagoon(self)
        self.stack.addWidget(self.lagoon)
        scene_layout.addWidget(self.stack,1)

        self.map_tools = GlassPanel('top', self.shell)
        row = QHBoxLayout(self.map_tools)
        row.setContentsMargins(15,9,15,9)
        row.setSpacing(9)
        row.addWidget(LagoonOrb())
        title = label('Ocean Notes', 'glossHeading')
        title.setFont(QFont('Noto Sans', 16, QFont.Weight.Bold))
        row.addWidget(title)
        row.addStretch(1)
        self.search = QLineEdit(objectName='search', placeholderText='Найти заметку…',
                                clearButtonEnabled=True)
        self.search.setMaximumWidth(360)
        self.search.setAccessibleName('Поиск по островам')
        self.search.setToolTip('Поиск в названии и тексте (Ctrl+F)')
        self.search.textChanged.connect(self.filter)
        row.addWidget(self.search, 1)
        self.night_switch = GlassAction('Ночь', self.toggle_night, glyph='night', icon_only=True)
        self.night_switch.setCheckable(True)
        self.night_switch.setAccessibleName('Ночной режим лагуны')
        self.night_switch.setToolTip('Сменить день и ночь на карте и в редакторе')
        row.addWidget(self.night_switch)
        self.motion = GlassAction('Пауза волн', self.pause, glyph='waves', icon_only=True)
        self.motion.setCheckable(True)
        row.addWidget(self.motion)

        self.tools_rail = GlassPanel('rail', self.shell)
        rail = QVBoxLayout(self.tools_rail)
        rail.setContentsMargins(13,15,13,16)
        rail.setSpacing(8)
        self.scene_mode = label('ДНЕВНАЯ ЛАГУНА', 'glossHeading')
        rail.addWidget(self.scene_mode)
        self.home = GlassAction('Все острова', self.all_islands, glyph='map')
        self.home.setCheckable(True)
        self.home.setChecked(True)
        rail.addWidget(self.home)
        rail.addWidget(GlassAction('Архипелаг', self.create_folder, glyph='plus'))
        rail.addWidget(GlassAction('Упорядочить', self.arrange_islands, glyph='frame'))
        rail.addStretch(1)
        self.status = label('', 'glossHeading')
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(28)
        rail.addWidget(self.status)
        rail.addWidget(GlassAction('Управление', self.help, glyph='help'))

        self.dock = GlassPanel('dock', self.shell)
        dock = QHBoxLayout(self.dock)
        dock.setContentsMargins(13,9,13,10)
        dock.setSpacing(7)
        self.new_note_button = GlassAction('Новый остров', self.create_note, glyph='note', strong=True)
        self.new_note_button.setToolTip('Новый остров (Ctrl+N)')
        self.new_note_button.setMinimumWidth(128)
        dock.addWidget(self.new_note_button)
        self.folder_filter = GlassCombo(objectName='lagoonFilter')
        self.folder_filter.setMinimumContentsLength(12)
        self.folder_filter.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.folder_filter.setAccessibleName('Фильтр по архипелагам')
        self.folder_filter.setToolTip('Показать заметки выбранного архипелага')
        self.folder_filter.currentIndexChanged.connect(self.filter_folder)
        dock.addWidget(self.folder_filter,1)
        self.reframe_button = GlassAction('Вписать острова', self.lagoon.frame, glyph='frame', icon_only=True)
        self.zoom_out = GlassAction('Уменьшить', lambda: self.lagoon.zoom(-1), glyph='minus', icon_only=True)
        self.zoom_in = GlassAction('Увеличить', lambda: self.lagoon.zoom(1), glyph='plus', icon_only=True)
        dock.addWidget(self.reframe_button)
        dock.addWidget(self.zoom_out)
        dock.addWidget(self.zoom_in)
        self.panels = (self.map_tools,self.tools_rail,self.dock)
        self.position_panels()
        night = self.display_settings.value('lagoon/night', False, type=bool)
        self.night_switch.setChecked(night)
        self.lagoon.set_night(night, immediate=True)
        self.apply_chrome(night)
        QShortcut(QKeySequence('Ctrl+N'), self, activated=self.create_note)
        QShortcut(QKeySequence('Ctrl+F'), self, activated=self.find)
        QShortcut(QKeySequence('Ctrl+Shift+L'), self, activated=lambda: self.toggle_night(not self.lagoon.night))
        QShortcut(QKeySequence('F1'), self, activated=self.help)
        self.search.returnPressed.connect(self.open_match)
        self.refresh_folder_filter()
        self.filter('')

    def position_panels(self):
        if not hasattr(self,'panels'):
            return
        w,h=self.shell.width(),self.shell.height()
        self.map_tools.setGeometry(10,9,max(1,w-20),62)
        self.tools_rail.setGeometry(10,80,181,min(302,max(236,h-165)))
        dock_width=min(467,max(370,w-240))
        self.dock.setGeometry((w-dock_width)//2,max(80,h-73),dock_width,62)
        for panel in self.panels:
            panel.raise_()

    def glass_regions(self):
        if self.editor is not None or not hasattr(self,'panels'):
            return ()
        w,h=max(1,self.lagoon.width()),max(1,self.lagoon.height())
        result=[]
        for panel in self.panels:
            if panel.isHidden():
                continue
            r=panel.window_rect()
            point=self.lagoon.mapFrom(self.shell,panel.pos()+r.topLeft())
            result.append((point.x()/w,point.y()/h,r.width()/w,r.height()/h))
        return tuple(result)

    def set_map_chrome(self, visible):
        for panel in self.panels:
            panel.setVisible(visible)
            if visible:
                panel.raise_()

    def refresh_folder_filter(self):
        current = self.folder_filter.currentData()
        self.folder_filter.blockSignals(True)
        self.folder_filter.clear()
        self.folder_filter.addItem('◆  Все архипелаги', None)
        for name in self.store.folders():
            self.folder_filter.addItem(f'◆  {name}', name)
        index = self.folder_filter.findData(current)
        self.folder_filter.setCurrentIndex(max(0, index))
        self.folder_filter.blockSignals(False)

    def filter_folder(self, _index=0):
        self.lagoon.folder_filter = self.folder_filter.currentData()
        self.lagoon.frame()
        self.filter(self.search.text())

    def filter(self, text):
        self.lagoon.query = text.strip().casefold()
        count = sum(self.lagoon.matching(n) for n in self.store.islands)
        folders = len(self.store.folders())
        if text.strip():
            self.status.setText(f'Найдено: {count}')
        else:
            self.status.setText(f'Островов: {count}  ·  архипелагов: {folders}')
        self.lagoon.update()

    def find(self):
        if self.editor is not None:
            self.editor.find_in_note()
        else:
            self.search.setFocus()

    def open_match(self):
        note = next((n for n in self.store.islands if self.lagoon.matching(n)), None)
        if note is not None:
            self.open_note(note['id'])

    def all_islands(self):
        if self.editor and not self.editor.save():
            self.home.setChecked(False)
            return
        self.search.clear()
        self.folder_filter.setCurrentIndex(0)
        self.lagoon.folder_filter = None
        self.show_map()
        self.lagoon.frame()

    def pause(self):
        self.lagoon.paused = not self.lagoon.paused
        self.motion.setChecked(self.lagoon.paused)
        self.motion.setText('Запустить волны' if self.lagoon.paused else 'Пауза волн')
        self.motion.setToolTip(self.motion.text())

    def apply_chrome(self, night):
        self.setPalette(palette(night))
        self.setStyleSheet(liquid_styles(night))
        for panel in self.panels:
            panel.set_night(night)
        self.night_switch.glyph = 'sun' if night else 'night'
        self.night_switch.setText('День' if night else 'Ночь')
        self.scene_mode.setText('НОЧНАЯ ЛАГУНА' if night else 'ДНЕВНАЯ ЛАГУНА')
        if self.editor is not None and self.editor.pages.currentWidget() is self.editor.reading:
            scroll = self.editor.reading.verticalScrollBar()
            position = scroll.value()
            self.editor.reading.document().setDefaultStyleSheet(preview_css(night))
            self.editor.reading.setHtml(render_markdown(
                self.editor.source.toPlainText(), plain_checkboxes=True))
            scroll.setValue(position)
        self.lagoon.overlay.update()

    def toggle_night(self, enabled):
        self.lagoon.set_night(enabled)
        self.night_switch.setChecked(enabled)
        self.apply_chrome(enabled)
        self.display_settings.setValue('lagoon/night', enabled)

    def help(self):
        QMessageBox.information(
            self, 'Управление',
            'Клик по карточке открывает заметку.\n'
            'Перетаскивание — перемещение камеры.\n'
            'Правая кнопка — поворот и наклон. Колесо — масштаб.\n'
            '«Ночь» меняет освещение, воду и небо; «День» возвращает дневной вид.\n'
            'Ctrl+N — новая заметка, Ctrl+F — поиск, Ctrl+Enter — предпросмотр.\n\n'
            'Каждая директория — архипелаг со своим цветом песка.\n'
            'В редакторе можно включить «Главный остров» и выбрать\n'
            'главный остров для связи с заметкой.')

    def create_folder(self):
        name, ok = QInputDialog.getText(self, 'Новый архипелаг',
                                        'Название директории для заметок:')
        if not ok or not name.strip():
            return
        try:
            folder = self.store.create_folder(name)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Архипелаг не создан', str(exc))
            return
        self.refresh_folder_filter()
        index = self.folder_filter.findData(folder)
        if index >= 0:
            self.folder_filter.setCurrentIndex(index)
        self.lagoon.geometry_dirty = True
        self.lagoon.frame_pending = True
        self.status.setText(f'Архипелаг «{folder}» создан. Его главный остров уже стоит в центре.')
        catalog = self.store.folder_catalog(folder)
        if catalog:
            self.open_note(catalog['id'])

    def arrange_islands(self):
        try:
            moved = archipelago_layout.arrange(self.store)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Не удалось упорядочить острова', str(exc))
            return
        self.lagoon.geometry_dirty = True
        self.lagoon.frame_pending = True
        self.status.setText(f'Архипелаги собраны: перемещено островов — {moved}.')
        self.lagoon.frame()

    def create_note(self):
        if self.editor and not self.editor.save():
            return
        folder = self.folder_filter.currentData() or ''
        x, z = archipelago_layout.free_spot(self.store, folder)
        try:
            note = self.store.add(title='Новый остров', x=float(x), z=float(z),
                                  folder=folder)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self,'Остров не создан',str(exc))
            return
        self.search.clear()
        self.lagoon.geometry_dirty = True
        self.lagoon.frame_pending = True
        self.open_note(note['id'], save_previous=False)

    def open_note(self, iid, save_previous=True):
        if self.editor and save_previous and not self.editor.save():
            return
        note = self.store.get(iid)
        if note is None:
            return
        self.show_map()
        self.selected = iid
        self.editor = NotePane(self,note)
        self.stack.addWidget(self.editor)
        self.stack.setCurrentWidget(self.editor)
        self.set_map_chrome(False)
        self.home.setChecked(False)
        self.editor.title.setFocus()

    def show_map(self):
        self.stack.setCurrentWidget(self.lagoon)
        self.set_map_chrome(True)
        if self.editor:
            self.stack.removeWidget(self.editor)
            self.editor.deleteLater()
            self.editor = None
        self.home.setChecked(True)
        self.refresh_folder_filter()
        self.filter(self.search.text())

    def graphics_failed(self):
        QApplication.exit(75)

    def closeEvent(self, event):
        if self.editor and not self.editor.save():
            event.ignore()
        else:
            super().closeEvent(event)


def seed(store):
    """Populate only a new store with a compact, immediately readable map."""
    folder = store.create_folder('Прибрежная мастерская', structure='lenin')
    hub = store.folder_catalog(folder)
    store.update(hub['id'], title='Мастерская у моря',
                 content='Наброски, маршруты и идеи, которые стоит взять с собой.')
    store.add(title='Идеи для путешествия',
              content='Найти бухту без толпы. Взять маску, ласты и блокнот.', x=-11., z=-6.1,
              folder=folder, parent=hub['id'])
    store.add(title='Проект «Остров»',
              content='Тёплый песок, прозрачная вода и немного тишины.', x=9., z=-4.5,
              folder=folder, parent=hub['id'])
    store.add(title='Ежедневный фокус',
              content='Сделать прототип и оставить время для прогулки.', x=-9., z=6.9)
    store.add(title='Список покупок',
              content='Свежий кофе, маленький блокнот и персики на пляж.', x=8.7, z=7.6)


def main():
    fmt = QSurfaceFormat()
    fmt.setVersion(3,3)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    fmt.setDepthBufferSize(24)
    fmt.setSamples(4)
    QSurfaceFormat.setDefaultFormat(fmt)
    app = QApplication(sys.argv)
    app.setFont(QFont('Noto Sans',10))
    app.setStyle('Fusion')
    try:
        store = Store()
        if store.first_run:
            seed(store)
    except OSError as exc:
        print(exc,file=sys.stderr)
        return 1
    window = Window(store)
    window.show()
    QTimer.singleShot(1200, lambda: window.graphics_failed() if not window.lagoon.isValid() else None)
    code = app.exec()
    if code == 75:
        print(window.lagoon.failed or 'Unable to create an embedded OpenGL context.',file=sys.stderr)
    return code


if __name__ == '__main__':
    raise SystemExit(main())
