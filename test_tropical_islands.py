import unittest

import numpy as np

from islandgen import island_meshes


class TropicalIslandTests(unittest.TestCase):
    def test_sandy_shore_and_continuous_submerged_reef_exist_on_both_island_types(self):
        for kind in ('note', 'catalog'):
            with self.subTest(kind=kind):
                terrain, *props = island_meshes('#f6e7c1', 17, kind)
                vertices, normals, colors = terrain
                depth = vertices[:, 1]
                beach = ((depth > 0) & (depth < .07) & (colors[:, 0] > .84)
                         & (colors[:, 1] > .79))
                submerged = depth < -.06
                self.assertGreater(beach.sum(), 450)
                self.assertGreater(submerged.sum(), 850)
                self.assertGreater(np.ptp(colors[submerged, 0]), .15)
                self.assertTrue(np.all(normals[submerged, 1] > 0))
                self.assertTrue(any(mesh[0][:, 1].min() < -.025 < mesh[0][:, 1].max()
                                    for mesh in props))

    def test_palms_and_low_flowers_are_generated_on_catalogs_and_notes(self):
        for kind in ('note', 'catalog'):
            with self.subTest(kind=kind):
                *_, (vertices, normals, colors) = island_meshes('#f6e7c1', 17, kind)
                self.assertGreater(np.count_nonzero(vertices[:, 1] > .37), 1500)
                green = colors[:, 1] > colors[:, 0] + .1
                flower = ((colors[:, 0] > .62) & (colors[:, 0] > colors[:, 1] + .12)
                          & (vertices[:, 1] < .35))
                self.assertGreater(green.sum(), 10000)
                self.assertGreater(flower.sum(), 120)
                self.assertTrue(np.isfinite(normals).all())


if __name__ == '__main__':
    unittest.main()
