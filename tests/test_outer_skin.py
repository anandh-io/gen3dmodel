"""Check outward shell geometry in mm and exact envelope restoration."""

import unittest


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


if __name__ == "__main__":
    unittest.main()
