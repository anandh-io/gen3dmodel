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

    def test_airway_split_preserves_combined_cleanup_and_priority(self):
        np = self.np
        interior = np.ones((1, 1, 35), dtype=bool)
        skin = np.zeros_like(interior)
        cavity, predicted, bone = (skin.copy() for _ in range(3))
        cavity.flat[10:19] = True
        cavity.flat[24:26] = True
        predicted.flat[3:12] = True
        bone.flat[:8] = True

        def run(segments, locked=()):
            return self.partition(segments.__getitem__, segments.__setitem__, list(segments),
                                  list(segments), interior, skin, air_minimum_size_voxels=10,
                                  minimum_island_voxels=8, locked_names=locked)

        legacy = dict(Body=skin, Bone=bone, Air=cavity | predicted, Other=skin)
        split = dict(Body=skin, Bone=bone, Trachea=predicted, Air=cavity & ~predicted, Other=skin)
        run(legacy)
        result = run(split)
        np.testing.assert_array_equal(split["Trachea"], legacy["Air"] & predicted)
        np.testing.assert_array_equal(split["Air"], legacy["Air"] & ~predicted)
        self.assertEqual((split["Trachea"].sum(), split["Air"].sum()), (4, 7))
        self.assertEqual(result["overlap_voxels"], 0)
        self.assertEqual(result["unassigned_voxels"], 0)
        np.testing.assert_array_equal(split["Other"], legacy["Other"])
        originals = {key: split[key].copy() for key in ("Air", "Trachea")}
        run(split, locked=originals)
        for key, expected in originals.items():
            np.testing.assert_array_equal(split[key], expected)

    def test_air_and_trachea_each_survive_both_size_filters(self):
        skin = self.np.zeros((1, 1, 30), dtype=bool)
        for large, small in (("Air", "Trachea"), ("Trachea", "Air")):
            for air_limit, common_limit in ((8, 0), (0, 8), (5, 8), (1000, 1000)):
                with self.subTest(large=large, air_limit=air_limit, common_limit=common_limit):
                    masks = {key: skin.copy() for key in ("Body", "Air", "Trachea")}
                    masks[large].flat[:10] = True
                    masks[small].flat[12:15] = True
                    masks[small].flat[20] = True
                    report = self.partition(masks.get, masks.__setitem__, list(masks), list(masks),
                                            ~skin, skin, fill_gaps=False,
                                            air_minimum_size_voxels=air_limit,
                                            minimum_island_voxels=common_limit)
                    self.assertEqual(int(masks[large].sum()), 10)
                    self.assertEqual(self.np.flatnonzero(masks[small]).tolist(), [12, 13, 14])
                    audit = report["classes"]["Air"]
                    self.assertEqual(audit["small_air_voxels_removed"] + audit["common_small_voxels_removed"], 1)
                    self.assertEqual(report["overlap_voxels"], 0)

    def test_air_task_controls_both_distinct_labels(self):
        from solidbody_pipeline.config import SEGMENT_COLORS
        from solidbody_pipeline.task_selection import plan_tasks
        from solidbody_pipeline.totalsegmentator import group_total_label
        self.assertEqual(group_total_label("trachea"), "Trachea")
        self.assertNotEqual(SEGMENT_COLORS["Air"], SEGMENT_COLORS["Trachea"])
        prompts = []
        result = plan_tasks(["air"], ["Body", "Air", "Trachea"], [],
                            lambda task, names: prompts.append((task, names)))
        self.assertEqual(prompts, [("air", ["Air", "Trachea"])])
        self.assertEqual(result, ([], ["air"]))

    def test_zero_disables_filter_and_invalid_threshold_is_rejected(self):
        mask = self.np.ones((1, 1, 1), dtype=bool)
        result, islands, voxels = self.clean(mask, 0)
        self.np.testing.assert_array_equal(result, mask)
        self.assertEqual((islands, voxels), (0, 0))
        with self.assertRaises(ValueError):
            self.clean(mask, -1)


if __name__ == "__main__":
    unittest.main()
