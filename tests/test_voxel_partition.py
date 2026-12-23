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
        self.priority = ["Body", "Bone", "Brain", "Air", "CS", "Other"]
        self.masks = {name: np.zeros_like(self.interior) for name in self.priority}
        self.masks["Body"] = self.skin.copy()
        self.masks["Bone"][2, 2, 2] = True
        self.masks["Brain"][2, 2, 2:4] = True
        self.masks["Air"][1, 1, 1] = True
        self.masks["CS"][2, 2, 2:4] = True
        self.masks["Support"] = self.np.ones_like(self.interior)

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
        self.assertFalse(self.masks["CS"][2, 2, 3])
        counts = self.np.sum([self.masks[name] for name in self.priority], axis=0)
        self.np.testing.assert_array_equal(counts, (self.interior | self.skin).astype(int))
        self.assertEqual(report["overlap_voxels"], 0)
        self.assertEqual(report["unassigned_voxels"], 0)
        self.assertGreater(report["classes"]["Other"]["residual_fill_added"], 0)
        self.assertFalse((self.masks["Support"] & (self.interior | self.skin)).any())

    def test_manual_segments_survive_tissue_and_bone_replacement(self):
        from solidbody_pipeline.config import INTERNAL_LABEL_NAMES, MANUAL_LABELS
        from solidbody_pipeline.task_selection import bone_outputs
        self.assertTrue(set(MANUAL_LABELS).isdisjoint(INTERNAL_LABEL_NAMES))
        self.assertTrue(set(MANUAL_LABELS).isdisjoint(bone_outputs(INTERNAL_LABEL_NAMES)))
        for name in MANUAL_LABELS:
            self.masks[name] = self.np.zeros_like(self.interior)
        self.masks["Cochlea_L"][2, 2, 2] = True
        self.masks["OpticChiasm"][2, 2, 3] = True
        report = self.run_partition()
        self.assertTrue(self.masks["Cochlea_L"][2, 2, 2])
        self.assertTrue(self.masks["OpticChiasm"][2, 2, 3])
        self.assertFalse(self.masks["Bone"][2, 2, 2])
        self.assertFalse(self.masks["Brain"][2, 2, 3])
        self.assertFalse(self.masks["Cochlea_R"].any())
        self.assertFalse(self.masks["CavernousSinus"].any())
        self.assertEqual(report["overlap_voxels"], 0)

    def test_brainstem_precedes_general_masks_and_retains_small_components(self):
        from solidbody_pipeline.config import INTERNAL_LABEL_NAMES, VOXEL_CLASS_PRIORITY
        from solidbody_pipeline.task_selection import bone_outputs

        self.assertIn("Brainstem", INTERNAL_LABEL_NAMES)
        self.assertNotIn("Brainstem", bone_outputs(INTERNAL_LABEL_NAMES))
        self.assertLess(VOXEL_CLASS_PRIORITY.index("Brainstem"), VOXEL_CLASS_PRIORITY.index("Brain"))
        stem = self.np.zeros_like(self.interior)
        stem[1, 1, 1] = stem[3, 3, 3] = True
        brain = self.interior.copy()
        brain[3] = False
        cord = self.interior & ~brain
        masks = {"Body": self.skin.copy(), "Brain": brain, "SpinalCord": cord, "Brainstem": stem}
        # Simulate a user-supplied order with the specialist mask last.
        report = self.partition(masks.__getitem__, masks.__setitem__, list(masks), list(masks),
                                self.interior, self.skin, minimum_island_voxels=3)
        self.np.testing.assert_array_equal(masks["Brainstem"], stem)
        self.np.testing.assert_array_equal(masks["Brain"], brain & ~stem)
        self.np.testing.assert_array_equal(masks["SpinalCord"], cord & ~stem)
        self.assertEqual(report["overlap_voxels"], 0)
        self.assertEqual(report["unassigned_voxels"], 0)

    def test_shell_wins_and_bone_outside_body_is_removed(self):
        self.masks["Bone"][0, 2, 2] = True
        self.masks["Bone"][4, 4, 4] = True
        original = self.masks["Bone"].copy()
        report = self.run_partition()
        self.np.testing.assert_array_equal(self.masks["Bone"], original & self.interior & ~self.skin)
        self.np.testing.assert_array_equal(self.masks["Body"], self.skin)
        self.assertEqual(report["shell_changed_voxels"], 0)
        self.assertEqual(report["outside_voxels"], 0)
        self.assertEqual(report["overlap_voxels"], 0)

    def test_damaged_shell_is_restored_and_excluded_from_every_other_class(self):
        self.masks["Body"][:] = False
        for name in ("Bone", "Brain", "Air", "CS", "Other"):
            self.masks[name] |= self.skin
        self.run_partition()
        self.np.testing.assert_array_equal(self.masks["Body"], self.skin)
        for name in ("Bone", "Brain", "Air", "CS", "Other"):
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
        self.assertFalse(self.masks["Other"].any())

    def test_masks_are_clipped_to_their_own_domains(self):
        self.masks["Brain"][:] = True
        self.masks["Body"][:] = True
        self.run_partition()
        self.assertFalse((self.masks["Body"] & self.interior).any())
        self.assertFalse((self.masks["Brain"] & ~self.interior).any())

    def test_audit_checks_written_output_not_only_in_memory_candidates(self):
        with self.assertRaisesRegex(RuntimeError, "Voxel partition failed"):
            self.run_partition(writer=lambda name, mask: None)

    def test_support_cleanup_preserves_outside_and_skips_clean_writes(self):
        from solidbody_pipeline.partition import reconcile_support
        writes = []
        def write(mask):
            writes.append(mask.copy())
            self.masks["Support"] = mask.copy()
        def read():
            return self.masks["Support"]
        expected = read() & ~(self.skin | self.interior)
        for count in (36, 0):
            cleaned, removed = reconcile_support(read(), self.interior, self.skin, write, read)
            self.np.testing.assert_array_equal(cleaned, expected)
            self.assertEqual(removed, count)
        self.assertEqual(len(writes), 1)

    def test_failed_support_write_is_detected_immediately(self):
        from solidbody_pipeline.partition import reconcile_support
        with self.assertRaisesRegex(RuntimeError, "Support cleanup failed verification"):
            reconcile_support(self.masks["Support"], self.interior, self.skin,
                              lambda mask: None, lambda: self.masks["Support"])

    def test_thyroid_retains_small_components_after_priority_and_clipping(self):
        from solidbody_pipeline.config import VOXEL_CLASS_PRIORITY
        np = self.np
        skin = np.zeros((1, 1, 1400), dtype=bool)
        interior = ~skin
        interior.flat[-1] = False
        thyroid = skin.copy()
        for start, size in ((0, 828), (830, 520), (1352, 20), (1374, 7)):
            thyroid.flat[start:start + size] = True
        expected = thyroid.copy()
        cartilage = skin.copy()
        cartilage.flat[1385] = True
        thyroid.flat[1385] = True
        thyroid.flat[-1] = True
        masks = {"Body": skin.copy(), "ThyroidCartilage": cartilage, "Thyroid": thyroid}
        report = self.partition(masks.get, masks.__setitem__, list(masks), VOXEL_CLASS_PRIORITY,
                                interior, skin, fill_gaps=False, minimum_island_voxels=1000)
        np.testing.assert_array_equal(masks["Thyroid"], expected)
        self.assertEqual(report["classes"]["Thyroid"]["voxels"], 1375)
        self.assertEqual(report["classes"]["Thyroid"]["common_small_voxels_removed"], 0)
        self.assertEqual(report["overlap_voxels"], 0)
        self.assertEqual(report["outside_voxels"], 0)

    def test_glands_vessels_nerves_and_oesophagus_keep_small_fragments(self):
        from solidbody_pipeline.config import VOXEL_CLASS_PRIORITY
        names = ["Oesophagus", "pulmonary_vein", "aorta", "brachiocephalic_trunk",
                 "superior_vena_cava", "inferior_vena_cava",
                 "brachiocephalic_vein_left", "brachiocephalic_vein_right"]
        names += [base + suffix for base in ("Submandibular", "Parotid", "InternalJugular",
                  "InternalCarotid", "CommonCarotidArtery", "SubclavianArtery", "OpticNerve")
                  for suffix in ("_L", "_R")]
        skin = self.np.zeros((1, len(names), 1100), dtype=bool)
        masks = {"Body": skin.copy()}
        for i, name in enumerate(names):
            masks[name] = skin.copy()
            masks[name][0, i, :1000] = True
            masks[name][0, i, -2:] = True
        report = self.partition(masks.get, masks.__setitem__, list(masks), VOXEL_CLASS_PRIORITY,
                                ~skin, skin, fill_gaps=False, minimum_island_voxels=1000)
        for name in names:
            self.assertEqual(report["classes"][name]["common_small_voxels_removed"], 0, name)
            self.assertEqual(int(masks[name].sum()), 1002, name)

    def test_cleanup_retains_largest_eligible_component_without_reclaiming_voxels(self):
        skin = self.np.zeros((1, 1, 30), dtype=bool)
        masks = {name: skin.copy() for name in ("Body", "Skull", "Brain", "Lung", "Air")}
        masks["Skull"].flat[:5] = True
        masks["Brain"].flat[:7] = True
        masks["Brain"].flat[9:13] = True
        masks["Brain"].flat[14:17] = True
        masks["Brain"].flat[20:] = True
        masks["Lung"].flat[:3] = True  # Already owned by Skull.
        interior = ~skin
        interior.flat[20:] = False
        report = self.partition(masks.get, masks.__setitem__, list(masks), list(masks),
                                interior, skin, fill_gaps=False, minimum_island_voxels=1000)
        self.assertEqual(self.np.flatnonzero(masks["Brain"]).tolist(), [9, 10, 11, 12])
        self.assertEqual(report["classes"]["Brain"]["common_small_voxels_removed"], 5)
        self.assertEqual(report["classes"]["Brain"]["common_small_islands_removed"], 2)
        self.assertFalse(masks["Lung"].any() or masks["Air"].any())
        self.assertEqual(report["overlap_voxels"], 0)
        self.assertEqual(report["outside_voxels"], 0)

    def test_small_shell_components_are_preserved_during_island_cleanup(self):
        self.partition(self.masks.get, self.masks.__setitem__, list(self.masks), self.priority,
                       self.interior, self.skin, fill_gaps=False, minimum_island_voxels=1000)
        self.np.testing.assert_array_equal(self.masks["Body"], self.skin)

    def test_cartilage_does_not_hide_later_readback_conflicts(self):
        self.priority.extend(["costal_cartilages", "sternum", "rib_left_1"])
        for name in self.priority[-3:]:
            self.masks[name] = self.np.zeros_like(self.skin)
        self.masks["sternum"][1, 2, 2] = True
        self.masks["rib_left_1"][1, 2, 2] = True
        def write(name, mask):
            if name != "rib_left_1":
                self.masks[name] = mask.copy()
        with self.assertRaisesRegex(RuntimeError, "rib_left_1=1") as error:
            self.run_partition(fill=False, writer=write)
        self.assertNotIn("unassigned", str(error.exception))

    def test_unknown_or_duplicate_classes_are_rejected(self):
        self.masks["Unconfigured class"] = self.np.zeros_like(self.interior)
        with self.assertRaisesRegex(RuntimeError, "No voxel priority"):
            self.run_partition()
        with self.assertRaisesRegex(RuntimeError, "unique"):
            self.partition(lambda name: self.skin, lambda *args: None, ["Body", "Body"], self.priority,
                           self.interior, self.skin)

    def test_optional_gtv_claims_voxels_after_shell_and_before_bone(self):
        self.masks["GTV"] = self.np.zeros_like(self.skin)
        self.masks["GTV"][0, 2, 2] = True  # Shell must win here.
        self.masks["GTV"][2, 2, 2] = True  # GTV must win over Bone and Brain.
        self.masks["GTV"][4, 4, 4] = True  # Body-bound output must be clipped; source RTSTRUCT is unchanged.
        report = self.run_partition()
        self.assertFalse(self.masks["GTV"][0, 2, 2])
        self.assertTrue(self.masks["Body"][0, 2, 2])
        self.assertTrue(self.masks["GTV"][2, 2, 2])
        self.assertFalse(self.masks["GTV"][4, 4, 4])
        self.assertFalse(self.masks["Bone"][2, 2, 2])
        self.assertFalse(self.masks["Brain"][2, 2, 2])
        self.assertEqual(report["effective_priority"][:3], ["Body", "GTV", "Bone"])
        self.assertEqual(report["overlap_voxels"], 0)

    def test_manual_bone_and_tissues_are_unchanged_when_filling_fat(self):
        # Manual corrections already resolved the overlaps.
        self.masks["Brain"] &= ~self.masks["Bone"]
        self.masks["CS"][:] = False
        locked = ["Body", "Bone", "Brain", "Air", "CS"]
        before = {name: self.masks[name].copy() for name in locked}
        def write(name, mask):
            self.assertNotIn(name, locked)
            self.masks[name] = mask.copy()
        report = self.partition(lambda name: self.masks[name], write, list(self.masks),
                                self.priority, self.interior, self.skin, locked_names=locked)
        for name in locked:
            self.np.testing.assert_array_equal(before[name], self.masks[name])
        self.assertEqual(report["unassigned_voxels"], 0)
        self.assertEqual(report["overlap_voxels"], 0)

    def test_protected_outside_artifact_removed_but_inside_edits_preserved(self):
        self.masks["Brain"] &= ~self.masks["Bone"]
        self.masks["CS"][:] = False
        self.masks["Bone"][4, 4, 4] = True
        expected = self.masks["Bone"] & self.interior
        report = self.partition(lambda name: self.masks[name],
            lambda name, mask: self.masks.__setitem__(name, mask.copy()),
            list(self.masks), self.priority, self.interior, self.skin,
            fill_gaps=False, locked_names=["Body", "Bone"])
        self.np.testing.assert_array_equal(self.masks["Bone"], expected)
        self.assertEqual(report["outside_voxels"], 0)
        self.assertEqual(report["classes"]["Bone"]["outside_candidates_removed"], 1)

    def test_selected_tissues_respect_manually_corrected_bone(self):
        self.masks["CS"][:] = False
        before = self.masks["Bone"].copy()
        self.partition(lambda name: self.masks[name], lambda name, mask: self.masks.__setitem__(name, mask.copy()),
                       list(self.masks), self.priority, self.interior, self.skin,
                       fill_gaps=False, locked_names=["Body", "Bone"])
        self.np.testing.assert_array_equal(before, self.masks["Bone"])
        self.assertFalse((self.masks["Brain"] & before).any())

    def test_overlapping_manual_edits_are_reported_before_any_writes(self):
        writes = []
        with self.assertRaisesRegex(RuntimeError, "Protected manual segments overlap"):
            self.partition(lambda name: self.masks[name], lambda *args: writes.append(args), list(self.masks),
                           self.priority, self.interior, self.skin, fill_gaps=False,
                           locked_names=["Body", "Bone", "Brain"])
        self.assertEqual(writes, [])

    def test_higher_priority_update_cannot_silently_erase_protected_tissue(self):
        self.masks["CS"][:] = False
        before = self.masks["Brain"].copy()
        with self.assertRaisesRegex(RuntimeError, "Updating Bone conflicts with protected Brain"):
            self.partition(lambda name: self.masks[name], lambda name, mask: self.masks.__setitem__(name, mask.copy()),
                           list(self.masks), self.priority, self.interior, self.skin,
                           fill_gaps=False, locked_names=["Body", "Brain"])
        self.np.testing.assert_array_equal(before, self.masks["Brain"])


if __name__ == "__main__":
    unittest.main()
