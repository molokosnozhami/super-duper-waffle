"""Integration checks for the painted desktop chrome (no GL display required)."""

import importlib.util
import os
from pathlib import Path
import tempfile
import unittest


READY = all(importlib.util.find_spec(name) for name in ('PyQt6', 'OpenGL', 'numpy', 'markdown_it'))


@unittest.skipUnless(READY, 'needs Qt and project dependencies')
class AeroUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PyQt6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication(['ocean-notes-test'])
        cls.app.setStyle('Fusion')

    def test_map_navigation_preview_save_and_night_persistence(self):
        from PyQt6.QtCore import QSettings
        from PyQt6.QtGui import QPalette
        from aero_theme import DAY, NIGHT
        from lagoon import Window
        from storage import Store

        with tempfile.TemporaryDirectory() as root:
            settings = QSettings(str(Path(root) / 'display.ini'), QSettings.Format.IniFormat)
            store = Store(Path(root) / 'notes-data')
            note = store.add(title='Атлас', content='# Волны')
            window = Window(store, settings)
            self.assertFalse(window.map_tools.isHidden())
            self.assertEqual(window.palette().color(QPalette.ColorRole.Base).name(), DAY.paper)

            window.open_note(note['id'])
            self.assertTrue(window.map_tools.isHidden())
            self.assertIs(window.stack.currentWidget(), window.editor)
            editor = window.editor
            editor.source.setPlainText('# Залив\n\n- остров')
            editor.preview()
            self.assertIn('Залив', editor.reading.toPlainText())
            self.assertIn('ПРЕДПРОСМОТР', editor.mode_badge.text())
            window.night_switch.click()
            self.assertTrue(window.lagoon.night)
            self.assertTrue(settings.value('lagoon/night', False, type=bool))
            self.assertEqual(window.palette().color(QPalette.ColorRole.Base).name(), NIGHT.paper)
            self.assertIn('Залив', editor.reading.toPlainText())
            editor.activate_source()
            self.assertEqual(editor.mode_badge.text(), 'MARKDOWN')
            editor.close_note()
            self.assertIsNone(window.editor)
            self.assertFalse(window.map_tools.isHidden())
            self.assertEqual(store.get(note['id'])['content'], '# Залив\n\n- остров')

            reloaded = Window(store, settings)
            self.assertTrue(reloaded.lagoon.night)
            self.assertIn('НОЧНАЯ', reloaded.scene_mode.text())
            reloaded.night_switch.click()
            self.assertFalse(reloaded.lagoon.night)

    def test_controls_and_editor_paper_have_readable_theme_contrast(self):
        from aero_theme import DAY, NIGHT

        def luminance(color):
            channels = [int(color[i:i+2],16)/255 for i in (1,3,5)]
            linear = [v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4 for v in channels]
            return sum(value*weight for value,weight in zip(linear,(.2126,.7152,.0722)))

        def contrast(a,b):
            high, low = sorted((luminance(a),luminance(b)),reverse=True)
            return (high+.05)/(low+.05)

        for c in (DAY, NIGHT):
            self.assertGreaterEqual(contrast(c.ink,c.paper),4.5)
            self.assertGreaterEqual(contrast(c.muted,c.field_bottom),4.5)
            self.assertGreaterEqual(contrast(c.teal,c.surface_bottom),4.5)
            self.assertGreaterEqual(contrast(c.primary_ink,c.primary_end),4.5)


    def test_projected_cards_stay_in_view_and_avoid_previous_labels(self):
        from PyQt6.QtCore import QRectF
        from aero_theme import place_card

        viewport = QRectF(0., 0., 480., 290.)
        desired = QRectF(160., 67., 155., 59.)
        occupied = []
        for _ in range(6):
            box = place_card(viewport, desired, occupied)
            self.assertIsNotNone(box)
            self.assertTrue(viewport.contains(box))
            self.assertFalse(any(box.intersects(old) for old in occupied))
            occupied.append(box)
        self.assertEqual(occupied[0], desired)
        self.assertIsNone(place_card(QRectF(0., 0., 100., 90.), desired, ()))
        self.assertEqual(place_card(viewport, desired, occupied),
                         place_card(viewport, desired, list(occupied)))
