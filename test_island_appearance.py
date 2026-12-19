"""Regression tests for the map model and the optional Qt editing surface."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest

from island_appearance import (folder_character_totals, island_content_length,
                               island_scale, vegetation_count)


class IslandAppearanceTests(unittest.TestCase):
    def test_exact_linear_world_growth(self):
        for kind, base in (('note', 2.1), ('catalog', 5.25)):
            for length in (0, 500, 1000, 2000, 10000):
                self.assertAlmostEqual(island_scale(length, kind, base=2.1),
                                       base * (1 + length / 20000))
        self.assertAlmostEqual(island_scale(0, 'catalog') / island_scale(0), 2.5)

    def test_catalog_grows_with_markdown_in_its_archipelago(self):
        notes = [
            {'kind': 'catalog', 'folder': 'Дом', 'content': '🔭', 'title': 'Not counted'},
            {'folder': 'Дом', 'content': 'Ж' * 999},
            {'folder': 'Дом/Архив', 'content': 'a' * 2000},
            {'folder': 'Работа', 'content': 'b' * 3000},
        ]
        totals = folder_character_totals(notes)
        self.assertEqual(totals, {'Дом': 1000, 'Дом/Архив': 2000, 'Работа': 3000})
        self.assertEqual(island_content_length(notes[0], totals), 1000)
        self.assertEqual(island_content_length(notes[1], totals), 999)
        self.assertEqual(island_content_length(notes[0]), 1)
        self.assertGreater(vegetation_count(10000), vegetation_count(0))
        self.assertLessEqual(vegetation_count(10**8, 'catalog'), 24)

    @unittest.skipUnless(importlib.util.find_spec('numpy'), 'needs 3D dependencies')
    def test_catalog_is_textured_at_unit_scale_and_has_distinct_landmarks(self):
        import numpy as np
        from islandgen import island_meshes
        from storage import STRUCTURES

        args = ('#dcefdd', 31)
        plain = island_meshes(*args)
        empty = island_meshes(*args, kind='catalog')
        rich = island_meshes(*args, kind='catalog', content_len=10000)
        # World-space scaling is done by island_scale. Unit terrain is fixed.
        np.testing.assert_array_equal(empty[0][0], rich[0][0])
        self.assertGreater(len(np.unique(empty[0][2], axis=0)),
                           len(np.unique(plain[0][2], axis=0)))
        self.assertGreater(len(rich), len(empty))
        silhouettes = []
        for kind in set(STRUCTURES) - {'none'}:
            with self.subTest(kind=kind):
                pieces = island_meshes(*args, kind='catalog', structure=kind)
                points = np.concatenate([mesh[0] for mesh in pieces])
                self.assertTrue(np.isfinite(points).all())
                self.assertGreater(len(pieces), len(empty))
                self.assertGreater(np.max(points[:, 1]), np.max(empty[0][0][:, 1]))
                silhouettes.append(points)
        for i, first in enumerate(silhouettes):
            for second in silhouettes[i + 1:]:
                self.assertFalse(np.array_equal(first, second))


@unittest.skipUnless(all(importlib.util.find_spec(name) for name in
                         ('PyQt6', 'OpenGL', 'numpy', 'markdown_it', 'PIL')),
                     'needs Qt and Markdown dependencies')
class QtEditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt6.QtWidgets import QApplication
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        cls.app = QApplication.instance() or QApplication([])

    def test_renders_only_safe_local_images(self):
        from PIL import Image
        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QTextDocument
        from lagoon import NotePreview
        from markdown_preview import render_markdown

        browser = NotePreview()
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root) / 'note'
            directory.mkdir()
            image = directory / 'image space.png'
            Image.new('RGB', (3, 5), 'red').save(image)
            outside = Path(root) / 'outside.png'
            Image.new('RGB', (2, 2), 'red').save(outside)
            browser.note_dir = directory
            kind = QTextDocument.ResourceType.ImageResource.value
            for blocked in ('../outside.png', outside.as_uri(), 'https://example.com/image.png'):
                self.assertTrue(browser.loadResource(kind, QUrl(blocked)).isNull(), blocked)
            resource = browser.loadResource(kind, QUrl('image%20space.png'))
            self.assertEqual((resource.width(), resource.height()), (3, 5))
            browser.setHtml(render_markdown('![picture](image%20space.png)\n\n**bold**'))
            browser.document().size()
            self.assertIn('bold', browser.toPlainText())
            self.assertFalse(browser.document().resource(
                kind, QUrl('image%20space.png')).isNull())

    def test_prefix_replaces_selected_lines_without_clobbering_next_line(self):
        from types import SimpleNamespace
        from PyQt6.QtGui import QTextCursor
        from lagoon import NotePane
        from storage import Store

        with tempfile.TemporaryDirectory() as root:
            store = Store(root)
            note = store.add(title='Test', content='🔭 first\n  second\nthird')
            pane = NotePane(SimpleNamespace(store=store), note)
            cursor = pane.source.textCursor()
            cursor.setPosition(3)  # Qt cursor positions are UTF-16, unlike Python string indexes.
            cursor.setPosition(cursor.document().findBlockByNumber(2).position(),
                               QTextCursor.MoveMode.KeepAnchor)
            pane.source.setTextCursor(cursor)
            pane.prefix_lines(lambda i: f'{i}. ')
            self.assertEqual(pane.source.toPlainText(), '1. 🔭 first\n  2. second\nthird')
            pane.source.undo()
            self.assertEqual(pane.source.toPlainText(), '🔭 first\n  second\nthird')


class LightweightMapTests(unittest.TestCase):
    def test_landmark_options_have_distinct_silhouettes(self):
        from unittest.mock import Mock
        from island_map import paint_landmark
        from storage import STRUCTURE_LABELS

        shapes = []
        for kind in STRUCTURE_LABELS:
            if kind == 'none':
                continue
            canvas = Mock()
            paint_landmark(canvas, 100, 100, 80, kind)
            self.assertTrue(canvas.mock_calls, kind)
            shapes.append(repr(canvas.mock_calls))
        self.assertEqual(len(shapes), 6)
        self.assertEqual(len(set(shapes)), 6)

    def test_catalog_terrain_draws_more_than_standard_island(self):
        from unittest.mock import Mock
        from island_map import paint_island

        normal, catalog = Mock(), Mock()
        paint_island(normal, 0, 0, 80, {'id': 'a'}, '#dec9ab', False, 4)
        paint_island(catalog, 0, 0, 200, {'id': 'a', 'kind': 'catalog', 'structure': 'castle'},
                     '#dec9ab', False, 8)
        self.assertGreater(len(catalog.mock_calls), len(normal.mock_calls))
        self.assertGreater(catalog.create_polygon.call_count, 3)


if __name__ == '__main__':
    unittest.main()
