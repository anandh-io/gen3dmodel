"""Check exclusive ownership, final coverage, and persisted-mask verification."""

import unittest


class VoxelPartitionTests(unittest.TestCase):
    def setUp(self):
        try:
            import numpy as np
            from solidbody_pipeline.partition import partition_voxels
        except ImportError:
            self.skipTest("Run with PythonSlicer for NumPy")
        self.np, self.partition = np, partition_voxels
        self.interior = np.zeros((5, 5, 5), dtype=bool)
        self.interior[1:4, 1:4, 1:4] = True
        self.skin = np.zeros_like(self.interior)
        self.skin[0, 1:4, 1:4] = True
        self.priority = ["Body", "Bone", "Brain", "Air", "OtherOrg", "Fat"]
        self.masks = {name: np.zeros_like(self.interior) for name in self.priority}
        self.masks["Body"] = self.skin.copy()
        self.masks["Bone"][2, 2, 2] = True
        self.masks["Brain"][2, 2, 2:4] = True
        self.masks["Air"][1, 1, 1] = True
        self.masks["OtherOrg"][2, 2, 2:4] = True
        self.masks["RemovedBed_support"] = self.np.ones_like(self.interior)

    def run_partition(self, fill=True, writer=None):
        def store(name, mask):
            self.masks[name] = mask.copy()
        return self.partition(lambda name: self.masks[name], writer or store,
                              list(reversed(self.masks)), self.priority,
                              self.interior, self.skin, fill_gaps=fill)

    def test_priority_wins_independent_of_insertion_order_and_no_holes_remain(self):
        report = self.run_partition()
        self.assertTrue(self.masks["Bone"][2, 2, 2])
        self.assertFalse(self.masks["Brain"][2, 2, 2])
        self.assertTrue(self.masks["Brain"][2, 2, 3])
        self.assertFalse(self.masks["OtherOrg"][2, 2, 3])
        counts = self.np.sum([self.masks[name] for name in self.priority], axis=0)
        self.np.testing.assert_array_equal(counts, (self.interior | self.skin).astype(int))
        self.assertEqual(report["overlap_voxels"], 0)
        self.assertEqual(report["unassigned_voxels"], 0)
        self.assertGreater(report["classes"]["Fat"]["residual_fill_added"], 0)
        self.assertFalse((self.masks["RemovedBed_support"] & (self.interior | self.skin)).any())

    def test_shell_wins_over_bone_and_bone_outside_body_is_retained(self):
        self.masks["Bone"][0, 2, 2] = True
        self.masks["Bone"][4, 4, 4] = True
        original = self.masks["Bone"].copy()
        report = self.run_partition()
        self.np.testing.assert_array_equal(self.masks["Bone"], original & ~self.skin)
        self.np.testing.assert_array_equal(self.masks["Body"], self.skin)
        self.assertEqual(report["shell_changed_voxels"], 0)
        self.assertEqual(report["outside_voxels"], 0)
        self.assertEqual(report["overlap_voxels"], 0)

    def test_damaged_shell_is_restored_and_excluded_from_every_other_class(self):
        self.masks["Body"][:] = False
        for name in ("Bone", "Brain", "Air", "OtherOrg", "Fat"):
            self.masks[name] |= self.skin
        self.run_partition()
        self.np.testing.assert_array_equal(self.masks["Body"], self.skin)
        for name in ("Bone", "Brain", "Air", "OtherOrg", "Fat"):
            self.assertFalse((self.masks[name] & self.skin).any())

    def test_rerun_is_idempotent(self):
        self.run_partition()
        before = {name: mask.copy() for name, mask in self.masks.items()}
        self.run_partition()
        for name in before:
            self.np.testing.assert_array_equal(before[name], self.masks[name])

    def test_internal_stage_removes_overlaps_without_premature_fat_fill(self):
        report = self.run_partition(fill=False)
        self.assertEqual(report["overlap_voxels"], 0)
        self.assertGreater(report["unassigned_voxels"], 0)
        self.assertFalse(self.masks["Fat"].any())

    def test_masks_are_clipped_to_their_own_domains(self):
        self.masks["Brain"][:] = True
        self.masks["Body"][:] = True
        self.run_partition()
        self.assertFalse((self.masks["Body"] & self.interior).any())
        self.assertFalse((self.masks["Brain"] & ~self.interior).any())

    def test_audit_checks_written_output_not_only_in_memory_candidates(self):
        with self.assertRaisesRegex(RuntimeError, "Voxel partition failed"):
            self.run_partition(writer=lambda name, mask: None)

    def test_unknown_or_duplicate_classes_are_rejected(self):
        self.masks["Unconfigured class"] = self.np.zeros_like(self.interior)
        with self.assertRaisesRegex(RuntimeError, "No voxel priority"):
            self.run_partition()
        with self.assertRaisesRegex(RuntimeError, "unique"):
            self.partition(lambda name: self.skin, lambda *args: None, ["Body", "Body"], self.priority,
                           self.interior, self.skin)


if __name__ == "__main__":
    unittest.main()
