"""Check outward shell geometry in mm and exact envelope restoration."""

import unittest
from types import SimpleNamespace


class OuterSkinTests(unittest.TestCase):
    def setUp(self):
        try:
            import numpy as np
            from solidbody_pipeline import body
        except ImportError:
            self.skipTest("Run with PythonSlicer for NumPy/SciPy")
        self.np, self.body = np, body

    def test_skin_is_outside_and_does_not_consume_body_voxels(self):
        mask = self.np.zeros((15, 15, 15), dtype=bool)
        mask[5:10, 5:10, 5:10] = True
        original = mask.copy()
        shell = self.body.create_outer_skin_shell(mask, (1, 1, 1), 3)
        self.assertTrue(shell.any())
        self.assertFalse((shell & mask).any())
        self.assertTrue(shell[7, 7, 2])
        self.assertFalse(shell[7, 7, 1])
        self.np.testing.assert_array_equal(mask, original)

    def test_physical_thickness_for_native_1mm_and_half_mm_grids(self):
        mask = self.np.zeros((31, 31, 31), dtype=bool)
        mask[15, 15, 15] = True
        for spacing, reach_x, reach_z in (((1.101562, 1.101562, 2.5), 2, 1),
                                        ((1, 1, 1), 3, 3), ((0.5, 0.5, 0.5), 6, 6)):
            with self.subTest(spacing=spacing):
                shell = self.body.create_outer_skin_shell(mask, spacing, 3)
                self.assertFalse(shell[15, 15, 15])
                self.assertTrue(shell[15, 15, 15 + reach_x])
                self.assertFalse(shell[15, 15, 16 + reach_x])
                self.assertTrue(shell[15 + reach_z, 15, 15])
                self.assertFalse(shell[16 + reach_z, 15, 15])

    def test_saved_envelope_roundtrip_when_shell_is_clipped_by_image_edges(self):
        mask = self.np.zeros((7, 9, 11), dtype=bool)
        mask[:5, :6, :7] = True
        encoded = self.body.pack_body_envelope(mask)
        restored = self.body.unpack_body_envelope(encoded, mask.shape)
        self.np.testing.assert_array_equal(restored, mask)
        self.assertEqual(restored.dtype, bool)
        with self.assertRaises(RuntimeError):
            self.body.unpack_body_envelope(encoded, (1, 2, 3))
        with self.assertRaises(RuntimeError):
            self.body.unpack_body_envelope("invalid", mask.shape)

    def test_invalid_thickness_and_spacing_are_rejected(self):
        mask = self.np.zeros((5, 5, 5), dtype=bool)
        for spacing, thickness in (((1, 1, 0), 3), ((1, 1, 1), 0), ((1, 1, 1), float("nan"))):
            with self.assertRaises(ValueError):
                self.body.create_outer_skin_shell(mask, spacing, thickness)

    def test_fixed_voxel_layer_is_exactly_one_external_ring(self):
        mask = self.np.zeros((15, 15, 15), dtype=bool)
        mask[5:10, 5:10, 5:10] = True
        shell = self.body.create_fixed_voxel_skin_shell(mask, 1)
        for point in ((4, 7, 7), (7, 4, 7), (7, 7, 4), (4, 4, 4)):
            self.assertTrue(shell[point])
        for point in ((3, 7, 7), (7, 3, 7), (7, 7, 3), (7, 7, 7)):
            self.assertFalse(shell[point])
        self.assertFalse((shell & mask).any())
        two_layers = self.body.create_fixed_voxel_skin_shell(mask, 2)
        self.assertTrue(two_layers[3, 7, 7])
        self.assertFalse(two_layers[2, 7, 7])

    def test_fixed_layer_does_not_line_an_internal_cavity(self):
        mask = self.np.zeros((15, 15, 15), dtype=bool)
        mask[3:12, 3:12, 3:12] = True
        mask[6:9, 6:9, 6:9] = False
        shell = self.body.create_fixed_voxel_skin_shell(mask, 1)
        self.assertFalse(shell[6:9, 6:9, 6:9].any())
        self.assertTrue(shell[2, 7, 7])

    def test_artificial_cut_face_is_excluded_using_ras_geometry(self):
        mask = self.np.zeros((15, 15, 15), dtype=bool)
        mask[5:10, 5:10, 5:10] = True
        # RAS Y corresponds to I, not array J: exercises orientation handling.
        matrix = SimpleNamespace(GetElement=lambda row, column: 1 if (row, column) == (1, 0) else 0)
        shell = self.body.create_fixed_voxel_skin_shell(mask, 1, matrix, 5.0)
        self.assertFalse(shell[:, :, :5].any())
        self.assertTrue(shell[7, 7, 10])
        self.assertTrue(shell[4, 7, 7])

    def test_voxel_layer_count_validation(self):
        mask = self.np.zeros((3, 3, 3), dtype=bool)
        for layers in (0, -1, 1.5, True):
            with self.assertRaises(ValueError):
                self.body.create_fixed_voxel_skin_shell(mask, layers)


if __name__ == "__main__":
    unittest.main()
