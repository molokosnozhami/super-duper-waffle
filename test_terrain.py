"""Regression probes for the ground surface consumed by the Qt renderer."""

import importlib.util
import unittest


@unittest.skipUnless(importlib.util.find_spec('numpy'), 'needs NumPy')
class TerrainTests(unittest.TestCase):
    def test_seed_controls_coast_but_text_does_not_change_unit_ground(self):
        import numpy as np
        from islandgen import island_meshes
        one = island_meshes('#f6e7c1', 17, kind='catalog')[0]
        grown = island_meshes('#f6e7c1', 17, kind='catalog', content_len=30_000)[0]
        other = island_meshes('#f6e7c1', 836, kind='catalog')[0]
        np.testing.assert_array_equal(one[0], grown[0])
        np.testing.assert_array_equal(one[2], grown[2])
        self.assertFalse(np.array_equal(one[0], other[0]))
        self.assertLess(float(one[0][:,1].min()), 0)
        self.assertLess(len(one[0]), 26_000)
        for array in one:
            self.assertTrue(np.all(np.isfinite(array)))
        np.testing.assert_allclose(np.linalg.norm(one[1],axis=1), 1.0, atol=1e-5)

    def test_catalog_plaza_above_lawn_with_material_contrast(self):
        import numpy as np
        from islandgen import island_meshes
        v, _, c = island_meshes('#f6e7c1', 17, kind='catalog')[0]
        core = np.hypot(v[:,0], v[:,2]) < .2
        plateau = core & np.isclose(v[:,1], .340)
        pavement = core & (v[:,1] > .35)
        self.assertTrue(np.any(plateau))
        self.assertTrue(np.any(pavement))
        self.assertGreater(float(c[pavement,0].mean()), float(c[plateau,0].mean()) + .25)
        self.assertGreater(len(np.unique(c[pavement], axis=0)), 4)

    def test_beach_inherits_archipelago_tint_without_recolouring_forecourt(self):
        import numpy as np
        from islandgen import island_meshes
        pale = island_meshes('#f6e7c1', 17, kind='catalog')[0]
        lilac = island_meshes('#ba90da', 17, kind='catalog')[0]
        np.testing.assert_array_equal(pale[0], lilac[0])
        near_water = (pale[0][:,1] > .015) & (pale[0][:,1] < .070)
        forecourt = (np.hypot(pale[0][:,0], pale[0][:,2]) < .2) & (pale[0][:,1] > .35)
        self.assertGreater(float(np.abs(pale[2][near_water]-lilac[2][near_water]).mean()), .05)
        np.testing.assert_array_equal(pale[2][forecourt], lilac[2][forecourt])


if __name__ == '__main__':
    unittest.main()
