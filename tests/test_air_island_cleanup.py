"""Air-only 200-voxel cutoff, applied after higher-priority voxel ownership."""

import unittest


class AirIslandCleanupTests(unittest.TestCase):
    def setUp(self):
        try:
            import numpy as np
            from solidbody_pipeline.air_fat import remove_small_air_islands
            from solidbody_pipeline.partition import partition_voxels
        except ImportError:
            self.skipTest("Run with PythonSlicer for NumPy/SciPy")
        self.np, self.clean, self.partition = np, remove_small_air_islands, partition_voxels

    def test_199_removed_200_and_201_retained(self):
        mask = self.np.zeros((3, 3, 610), dtype=bool)
        mask[1, 1, :199] = True
        mask[1, 1, 200:400] = True
        mask[1, 1, 401:602] = True
        before = mask.copy()
        cleaned, islands, voxels = self.clean(mask, 200)
        self.assertEqual((islands, voxels), (1, 199))
        self.assertFalse(cleaned[1, 1, :199].any())
        self.assertTrue(cleaned[1, 1, 200:400].all())
        self.assertTrue(cleaned[1, 1, 401:602].all())
        self.np.testing.assert_array_equal(mask, before)

    def test_filter_runs_after_priority_and_refills_removed_air_without_gaps(self):
        interior = self.np.ones((1, 1, 605), dtype=bool)
        skin = self.np.zeros_like(interior)
        masks = {name: skin.copy() for name in ("Body", "Bone", "Brain", "Air", "Other")}
        masks["Air"][0, 0, :400] = True
        masks["Air"][0, 0, 401:601] = True
        masks["Bone"][0, 0, 199:201] = True  # Splits 400 Air voxels into two 199-voxel pieces.
        masks["Brain"][0, 0, 603] = True  # Small non-Air structures must survive.
        def write(name, value):
            masks[name] = value.copy()
        report = self.partition(lambda name: masks[name], write, list(masks), list(masks),
                                interior, skin, air_minimum_size_voxels=200)
        self.assertEqual(int(masks["Air"].sum()), 200)
        self.assertEqual(int(masks["Bone"].sum()), 2)
        self.assertEqual(int(masks["Brain"].sum()), 1)
        self.assertEqual(report["classes"]["Air"]["small_air_islands_removed"], 2)
        self.assertEqual(report["classes"]["Air"]["small_air_voxels_removed"], 398)
        self.assertTrue(masks["Other"][0, 0, :199].all())
        counts = self.np.sum(list(masks.values()), axis=0)
        self.np.testing.assert_array_equal(counts, interior.astype(int))
        self.assertEqual(report["overlap_voxels"], 0)
        self.assertEqual(report["unassigned_voxels"], 0)

    def test_zero_disables_filter_and_invalid_threshold_is_rejected(self):
        mask = self.np.ones((1, 1, 1), dtype=bool)
        result, islands, voxels = self.clean(mask, 0)
        self.np.testing.assert_array_equal(result, mask)
        self.assertEqual((islands, voxels), (0, 0))
        with self.assertRaises(ValueError):
            self.clean(mask, -1)


if __name__ == "__main__":
    unittest.main()
