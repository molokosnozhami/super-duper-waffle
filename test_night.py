"""Rendering input contracts and Qt night-mode control without a display."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest


@unittest.skipUnless(all(importlib.util.find_spec(m) for m in ('numpy', 'OpenGL')),
                     'requires renderer dependencies')
class MaterialTests(unittest.TestCase):
    def test_batch_keeps_terrain_emissive_window_and_bronze_materials(self):
        import numpy as np
        from landmarks import SCULPTURE_SWATCHES
        from renderer import LIT_GLASS, pack_island_mesh

        def triangle(color):
            points = np.eye(3, dtype=np.float32)
            return points, points, np.tile(color, (3, 1))

        terrain = triangle((.37, .49, .24))
        stone = triangle((.39, .40, .42))
        windows = triangle(LIT_GLASS)
        figure = [triangle(swatch) for swatch in SCULPTURE_SWATCHES]
        vertices, normals, colors, materials = pack_island_mesh([terrain, stone, windows, *figure])
        self.assertEqual(len(vertices), len(normals))
        self.assertEqual(len(vertices), len(colors))
        np.testing.assert_array_equal(materials, [1]*3 + [0]*3 + [2]*3 + [3]*12)
        self.assertEqual(materials.dtype, np.float32)


@unittest.skipUnless(all(importlib.util.find_spec(m) for m in ('PyQt6', 'OpenGL', 'numpy')),
                     'requires Qt and OpenGL')
class NightControlTests(unittest.TestCase):
    def test_toggle_preference_restores_after_restart(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PyQt6.QtCore import QSettings
        from PyQt6.QtWidgets import QApplication
        from lagoon import Window
        from storage import Store

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            settings = QSettings(str(folder / 'display.ini'), QSettings.Format.IniFormat)
            store = Store(folder / 'notes')
            first = Window(store, settings)
            self.assertEqual(first.lagoon.night_factor, 0.)
            first.night_switch.click()
            self.assertTrue(first.lagoon.night)
            self.assertIn('День', first.night_switch.text())
            settings.sync()
            first.close()
            del first
            second = Window(store, QSettings(settings.fileName(), QSettings.Format.IniFormat))
            self.assertEqual(second.lagoon.night_factor, 1.)
            self.assertTrue(second.night_switch.isChecked())
            second.night_switch.click()
            self.assertFalse(second.lagoon.night)
            second.close()
            app.processEvents()
