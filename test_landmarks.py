"""Geometry and material checks for every selectable landmark."""
import importlib.util
import unittest


@unittest.skipUnless(importlib.util.find_spec('numpy'), 'needs 3D dependencies')
class LandmarkTests(unittest.TestCase):
    def test_outward_faces_and_warm_windows(self):
        import numpy as np
        from landmarks import LIT_GLASS, make_structure

        for kind in ('manor', 'izba', 'castle', 'tower', 'skyscraper', 'lenin'):
            with self.subTest(kind=kind):
                (vertices, normals, colors), = make_structure(kind, .33, .90, 2)
                self.assertEqual(vertices.shape, normals.shape)
                self.assertEqual(vertices.shape, colors.shape)
                self.assertTrue(np.all(np.isfinite(vertices)))
                self.assertTrue(np.allclose(np.linalg.norm(normals, axis=1), 1.))
                a,b,c = vertices[::3],vertices[1::3],vertices[2::3]
                self.assertTrue(np.all(np.sum(np.cross(b-a,c-a)*normals[::3],axis=1)>0))
                self.assertTrue(np.all((colors >= 0) & (colors <= 1)))
                is_warm = np.any(np.all(np.isclose(colors, LIT_GLASS), axis=1))
                if kind in ('manor', 'izba', 'skyscraper', 'lenin'):
                    self.assertEqual(bool(is_warm), kind != 'lenin')

    def test_square_and_full_length_figure_are_distinct(self):
        import numpy as np
        from landmarks import make_structure
        (vertices, _, _), = make_structure('lenin', .33, .90)
        ground = vertices[vertices[:,1] < .38]
        figure = vertices[vertices[:,1] > .73]
        self.assertGreater(np.ptp(ground[:,0]), .75)
        self.assertGreater(np.ptp(figure[:,1]), .59)
        self.assertGreater(np.ptp(figure[:,0]), .33)
        self.assertEqual(make_structure('none', .33, .9), [])

    def test_reference_pose_extends_the_right_arm_at_shoulder_height(self):
        import numpy as np
        from landmarks import SCULPTURE_SWATCHES, make_structure
        (vertices, _, colors), = make_structure('lenin', 0., 1.)
        is_figure = np.logical_or.reduce(
            [np.all(np.isclose(colors, swatch), axis=1) for swatch in SCULPTURE_SWATCHES])
        figure = vertices[is_figure]
        extended_hand = figure[figure[:, 0] < -.40]
        self.assertGreater(len(extended_hand), 50)
        self.assertGreater(extended_hand[:, 1].min(), .96)
        self.assertLess(extended_hand[:, 1].max(), 1.05)
        self.assertLess(figure[:, 0].min(), -.45)
        self.assertLess(figure[:, 0].max(), .20)
        self.assertTrue(.43 < figure[:, 1].min() < .45)
        self.assertTrue(1.09 < figure[:, 1].max() < 1.16)

    def test_bundled_cc0_portrait_produces_a_detailed_finite_head(self):
        import numpy as np
        from landmarks import Model, SCULPTURE_SWATCHES, _portrait
        model = Model()
        self.assertTrue(_portrait(model, SCULPTURE_SWATCHES[0], SCULPTURE_SWATCHES[2]))
        self.assertGreater(len(model.v), 10_000)
        self.assertTrue(np.all(np.isfinite(model.v)))
        np.testing.assert_allclose(np.linalg.norm(model.n, axis=1), 1., atol=1e-6)
