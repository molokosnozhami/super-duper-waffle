"""Contract checks for the live-map overlay and fresh demo, without EGL."""

import importlib.util
import math
import os
from pathlib import Path
import tempfile
import unittest


READY = all(importlib.util.find_spec(name) for name in ('PyQt6', 'OpenGL', 'numpy', 'markdown_it'))


@unittest.skipUnless(READY, 'needs Qt and project dependencies')
class TropicalUiTests(unittest.TestCase):
    def test_map_panels_and_zoom_do_not_exist_over_an_open_note(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PyQt6.QtCore import QSettings
        from PyQt6.QtWidgets import QApplication, QWidget
        from lagoon import Window
        from storage import Store

        app = QApplication.instance() or QApplication(['ocean-notes-test'])
        with tempfile.TemporaryDirectory() as root:
            data = Store(Path(root) / 'data')
            note = data.add(title='Риф')
            window = Window(data, QSettings(str(Path(root) / 'prefs'), QSettings.Format.IniFormat))
            glassless_mock = QWidget()
            window.stack.addWidget(glassless_mock)
            window.stack.setCurrentWidget(glassless_mock)
            window.resize(980,650)
            window.show()
            app.processEvents()
            window.lagoon.resize(window.shell.size())
            regions = window.glass_regions()
            self.assertEqual(len(regions),3)
            for x,y,w,h in regions:
                self.assertGreaterEqual(x,0.)
                self.assertGreaterEqual(y,0.)
                self.assertLessEqual(x+w,1.)
                self.assertLessEqual(y+h,1.)
            zoom = window.lagoon.distance
            window.zoom_in.click()
            self.assertLess(window.lagoon.distance,zoom)
            window.zoom_out.click()
            self.assertAlmostEqual(window.lagoon.distance,zoom)
            window.open_note(note['id'])
            self.assertEqual(window.glass_regions(),())
            self.assertTrue(all(panel.isHidden() for panel in window.panels))
            window.close()

    def test_fresh_demo_hub_is_centered_and_camera_is_almost_overhead(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PyQt6.QtCore import QSettings
        from PyQt6.QtWidgets import QApplication
        from lagoon import Window, seed
        from storage import Store

        app = QApplication.instance() or QApplication(['ocean-notes-test'])
        with tempfile.TemporaryDirectory() as root:
            data = Store(Path(root) / 'data')
            seed(data)
            self.assertEqual(len(data.islands),5)
            hub = next(n for n in data.islands if n.get('kind')=='catalog')
            peers = [n for n in data.islands if n.get('parent')==hub['id']]
            self.assertEqual(len(peers),2)
            for key in ('x','z'):
                self.assertAlmostEqual(hub[key],sum(p[key] for p in peers)/len(peers))
            self.assertTrue(all(n['content'] for n in data.islands))
            window = Window(data,QSettings(str(Path(root)/'prefs'),QSettings.Format.IniFormat))
            window.lagoon.resize(1120,700)
            window.lagoon.frame()
            self.assertGreater(math.degrees(window.lagoon.pitch),65)
            self.assertLess(math.degrees(window.lagoon.pitch),72)
            self.assertGreater(window.lagoon.distance,10)
            window.close()
