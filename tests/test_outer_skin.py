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

    def test_posterior_face_is_covered_and_shell_encloses_body(self):
        mask = self.np.zeros((15, 15, 15), dtype=bool)
        mask[5:10, 5:10, 5:10] = True
        shell = self.body.create_fixed_voxel_skin_shell(mask, 1)
        self.assertTrue(shell[5:10, 4, 5:10].all())
        self.assertTrue(shell[7, 7, 10])
        self.assertTrue(shell[4, 7, 7])
        from scipy import ndimage as ndi
        enclosed = ndi.binary_fill_holes(shell) & ~shell
        self.np.testing.assert_array_equal(enclosed, mask)

    def test_closed_one_voxel_skin_for_tapered_body_without_back_opening(self):
        mask = self.np.zeros((25, 25, 25), dtype=bool)
        for k in range(5, 20):
            half_width = 3 + (k - 5) // 4
            mask[k, 7:18, 12 - half_width:13 + half_width] = True
        shell = self.body.create_fixed_voxel_skin_shell(mask, 1)
        from scipy import ndimage as ndi
        self.np.testing.assert_array_equal(ndi.binary_fill_holes(shell) & ~shell, mask)
        self.assertTrue(shell[5:20, 6, 12].all())
        self.assertFalse(shell[5:20, 5, 12].any())

    def test_voxel_layer_count_validation(self):
        mask = self.np.zeros((3, 3, 3), dtype=bool)
        for layers in (0, -1, 1.5, True):
            with self.assertRaises(ValueError):
                self.body.create_fixed_voxel_skin_shell(mask, layers)

    def test_open_mouth_passage_is_sealed_before_skin_generation(self):
        for axis in range(3):
            with self.subTest(axis=axis):
                mask = self.np.zeros((41, 41, 41), dtype=bool)
                mask[5:36, 5:36, 5:36] = True
                mask[12:29, 12:29, 12:29] = False
                mask[18:23, :14, 18:23] = False
                mask = self.np.swapaxes(mask, 1, axis)
                before = mask.copy()
                envelope = self.body.build_external_body_envelope(mask, (1, 1, 1), 4.0)
                shell = self.body.create_fixed_voxel_skin_shell(envelope, 1)
                self.assertTrue(envelope[12:29, 12:29, 12:29].all())
                self.assertFalse(shell[12:29, 12:29, 12:29].any())
                self.assertFalse((mask & ~envelope).any())
                self.np.testing.assert_array_equal(mask, before)
                from scipy import ndimage as ndi
                self.np.testing.assert_array_equal(ndi.binary_fill_holes(shell) & ~shell, envelope)

    def test_envelope_preserves_back_and_voxels_at_ct_edges(self):
        mask = self.np.zeros((15, 15, 15), dtype=bool)
        mask[:12, :13, :11] = True
        envelope = self.body.build_external_body_envelope(mask, (1.101562, 1.101562, 2.5), 4.0)
        self.assertFalse((mask & ~envelope).any())
        self.assertTrue(envelope[0, 0, 0])
        empty = self.body.build_external_body_envelope(self.np.zeros_like(mask), (1, 1, 1), 4.0)
        self.assertFalse(empty.any())


if __name__ == "__main__":
    unittest.main()
