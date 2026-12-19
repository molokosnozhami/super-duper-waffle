"""Geographic catalog positioning over real saved Markdown notes."""
import itertools
import math
import tempfile
import unittest

from island_appearance import folder_character_totals
from layout import arrange, free_spot, radius
from storage import Store


class ArchipelagoGeographyTests(unittest.TestCase):
    def assert_centered(self, store, folder):
        hub = store.folder_catalog(folder)
        peers = [note for note in store.islands if (note.get('folder') or '') == folder
                 and note is not hub]
        self.assertGreaterEqual(len(peers), 2)
        for axis in ('x', 'z'):
            self.assertAlmostEqual(hub[axis], sum(note[axis] for note in peers) / len(peers))

    def test_drag_move_delete_and_reopen(self):
        with tempfile.TemporaryDirectory() as path:
            docs = Store(path)
            a = docs.create_folder('A')
            b = docs.create_folder('B')
            nested = docs.create_folder('A/child')
            primary = docs.add(folder=a, x=10, z=-5)
            docs.add(folder=a, x=2, z=20, kind='catalog')
            docs.add(folder=a, x=9, z=13)
            docs.add(folder=b, x=-4, z=5)
            docs.add(folder=b, x=-2, z=9)
            docs.add(folder=nested, x=200, z=200)
            self.assert_centered(docs, a)
            docs.update(primary['id'], x=25, z=12)
            self.assert_centered(docs, a)
            docs.update(primary['id'], folder=b)
            self.assert_centered(docs, a)
            self.assert_centered(docs, b)
            docs.remove(primary['id'])
            self.assert_centered(docs, b)
            reopened = Store(path)
            self.assert_centered(reopened, a)
            self.assert_centered(reopened, b)

    def test_arrange_separates_large_shores_and_preserves_centroids(self):
        with tempfile.TemporaryDirectory() as path:
            docs = Store(path)
            for name, count in (('A', 8), ('B', 3), ('C', 1)):
                folder = docs.create_folder(name)
                for index in range(count):
                    docs.add(folder=folder, x=index, content='я' * (1000 * (index + 2)))
            self.assertGreater(arrange(docs), 0)
            self.assertEqual(arrange(docs), 0)
            self.assert_centered(docs, 'A')
            self.assert_centered(docs, 'B')
            totals = folder_character_totals(docs.islands)
            for a, b in itertools.combinations(docs.islands, 2):
                distance = math.hypot(a['x'] - b['x'], a['z'] - b['z'])
                self.assertGreater(distance, radius(a, totals) + radius(b, totals))

    def test_second_interactive_add_clears_future_enlarged_hub(self):
        with tempfile.TemporaryDirectory() as path:
            docs = Store(path)
            folder = docs.create_folder('A')
            hub = docs.folder_catalog(folder)
            docs.update(hub['id'], content='а' * 25_000)
            first = docs.add(folder=folder, x=hub['x'] + 0.5, z=hub['z'])
            original = (first['x'], first['z'])
            x, z = free_spot(docs, folder)
            second = docs.add(folder=folder, x=x, z=z)
            self.assertEqual((first['x'], first['z']), original)
            self.assert_centered(docs, folder)
            totals = folder_character_totals(docs.islands)
            for a, b in itertools.combinations((hub, first, second), 2):
                distance = math.hypot(a['x'] - b['x'], a['z'] - b['z'])
                self.assertGreater(distance, radius(a, totals) + radius(b, totals))
