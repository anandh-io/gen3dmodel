"""Exercise specialist aggregation: later-task labels cannot be checked early."""

import contextlib
import io
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch


class SpecialistTaskOrderTests(unittest.TestCase):
    def exercise(self, missing=None, empty_optional=False, distinct_eye_voxels=False, costal_cartilage=False, empty_teeth=False,
                 neck_masks=False):
        try:
            import numpy as np
            import vtk
            from scipy import ndimage
        except ImportError:
            self.skipTest("Run with PythonSlicer for NumPy, VTK and SciPy")
        from solidbody_pipeline import bone

        shape = (2, 3, 4)
        calls, outputs = [], {}

        def segment_node(labels):
            labels = list(labels)
            segmentation = SimpleNamespace(
                GetNumberOfSegments=lambda: len(labels),
                GetNthSegmentID=lambda index: labels[index],
                GetSegment=lambda ident: SimpleNamespace(GetName=lambda: "Standard anatomical display name"))
            return SimpleNamespace(GetSegmentation=lambda: segmentation)

        def predict(slicer, volume, task, labels, *args, **kwargs):
            calls.append(task)
            self.assertTrue(kwargs["higher_order_resampling"])
            if task == "craniofacial_structures":
                self.assertEqual(set(kwargs["required_nonzero_labels"]), {"skull"})
                self.assertTrue({"teeth_upper", "teeth_lower"}.issubset(labels))
            if task == "headneck_bones_vessels":
                self.assertTrue({"internal_carotid_artery_left", "internal_carotid_artery_right"}.issubset(labels))
                self.assertEqual(set(kwargs["required_nonzero_labels"]), {
                    "internal_jugular_vein_left", "internal_jugular_vein_right"})
            if task == "head_glands_cavities":
                self.assertTrue({"eye_left", "eye_right", "optic_nerve_left", "optic_nerve_right"}.issubset(labels))
            return segment_node(label for label in labels if label != missing)

        def add_segment(name, mask, color, visible=True):
            outputs[name] = mask.copy()
            return name

        eye_labels = ("eye_left", "eye_right", "eye_lens_left", "eye_lens_right",
                      "optic_nerve_left", "optic_nerve_right")
        def read_mask(node, label, volume):
            if neck_masks:
                mask = np.zeros(shape, dtype=np.uint8)
                # Separate raw labels plus one deliberate shared candidate.
                for index in {"thyroid_cartilage": [1, 2], "hyoid": [2, 3],
                              "cricoid_cartilage": [4],
                              "internal_carotid_artery_left": [5, 6, 7],
                              "internal_carotid_artery_right": [8, 9, 10],
                              "internal_jugular_vein_left": [5],
                              "common_carotid_artery_right": [10]}.get(label, [0]):
                    mask.flat[index] = 1
                return mask
            if empty_teeth and label in ("teeth_upper", "teeth_lower"):
                return np.zeros(shape, dtype=np.uint8)
            if costal_cartilage:
                mask = np.zeros(shape, dtype=np.uint8)
                mask.flat[-1 if label == "costal_cartilages" else 0] = 1
                return mask
            if distinct_eye_voxels and label in eye_labels:
                mask = np.zeros(shape, dtype=np.uint8)
                mask.flat[eye_labels.index(label)] = 1
                return mask
            if empty_optional and label.startswith("zygomatic_arch_"):
                return np.zeros(shape, dtype=np.uint8)
            return np.ones(shape, dtype=np.uint8)

        removed = []
        total_source = segment_node(["common_carotid_artery_right"] if neck_masks else
                                    ["costal_cartilages"] if costal_cartilage else [])
        slicer = SimpleNamespace(
            app=SimpleNamespace(processEvents=lambda: None),
            mrmlScene=SimpleNamespace(RemoveNode=removed.append),
            util=SimpleNamespace(arrayFromSegmentBinaryLabelmap=read_mask))
        mapping = SimpleNamespace(class_map={task: {} for task in (
            "craniofacial_structures", "headneck_bones_vessels", "head_glands_cavities")})
        with patch.object(bone, "run_moose_tasks", return_value={}), \
                patch.object(bone, "run_total_task", side_effect=predict), \
                patch.dict(sys.modules, {"totalsegmentator.map_to_binary": mapping}), \
                contextlib.redirect_stdout(io.StringIO()):
            try:
                result = bone.create_bone_from_totalsegmentator(
                    slicer, SimpleNamespace(), np.zeros(shape, dtype=np.int32), total_source,
                    lambda *args: None, None, add_segment, higher_order_resampling=True)
            finally:
                self.assertEqual(calls, ["craniofacial_structures", "headneck_bones_vessels", "head_glands_cavities"])
                self.assertFalse(any(node is total_source for node in removed), "Bone must not delete the general predictions needed by Tissues")
        return result, outputs

    def test_thyroid_cartilage_and_hyoid_survive_ownership(self):
        _, outputs = self.exercise(neck_masks=True)
        import numpy as np
        from solidbody_pipeline.config import INTERNAL_LABEL_NAMES, VOXEL_CLASS_PRIORITY, SEGMENT_COLORS
        from solidbody_pipeline.partition import partition_voxels

        names = ("ThyroidCartilage", "Hyoid", "CricoidCartilage")
        self.assertTrue(set(names).issubset(INTERNAL_LABEL_NAMES))
        self.assertEqual(len({SEGMENT_COLORS[k] for k in (*names, "Thyroid")}), 4)
        masks = {k: outputs[k] for k in names}
        self.assertEqual(np.flatnonzero(masks["ThyroidCartilage"]).tolist(), [1, 2])
        self.assertEqual(np.flatnonzero(masks["Hyoid"]).tolist(), [2, 3])
        skin = np.zeros_like(masks["Hyoid"])
        masks["Body"] = skin.copy()
        report = partition_voxels(masks.get, masks.__setitem__, list(masks), VOXEL_CLASS_PRIORITY,
                                  ~skin, skin, fill_gaps=False, minimum_island_voxels=1000)
        self.assertEqual(report["overlap_voxels"], 0)
        self.assertEqual(np.flatnonzero(masks["ThyroidCartilage"]).tolist(), [1, 2])
        self.assertEqual(np.flatnonzero(masks["Hyoid"]).tolist(), [3])

    def test_internal_carotids_are_separate_and_preserve_vessel_priority(self):
        _, outputs = self.exercise(neck_masks=True)
        import numpy as np
        from solidbody_pipeline.config import INTERNAL_LABEL_NAMES, VOXEL_CLASS_PRIORITY, SEGMENT_COLORS
        from solidbody_pipeline.partition import partition_voxels

        names = ("InternalCarotid_L", "InternalCarotid_R", "CommonCarotidArtery_R", "InternalJugular_L")
        self.assertTrue(set(names).issubset(INTERNAL_LABEL_NAMES))
        self.assertEqual(len({SEGMENT_COLORS[name] for name in names}), 4)
        masks = {name: outputs[name] for name in names}
        skin = np.zeros_like(masks["InternalCarotid_L"])
        masks["Body"] = skin.copy()
        for name, indices in zip(names, ([5, 6, 7], [8, 9, 10], [10], [5])):
            self.assertEqual(np.flatnonzero(masks[name]).tolist(), indices)
        report = partition_voxels(masks.get, masks.__setitem__, list(masks), VOXEL_CLASS_PRIORITY,
                                  ~skin, skin, fill_gaps=False, minimum_island_voxels=1)
        self.assertEqual(report["overlap_voxels"], 0)
        for name, indices in zip(names, ([6, 7], [8, 9], [10], [5])):
            self.assertEqual(np.flatnonzero(masks[name]).tolist(), indices)
        _, optional = self.exercise(neck_masks=True, missing="internal_carotid_artery_right")
        self.assertFalse(optional["InternalCarotid_R"].any())
        self.assertTrue(optional["InternalCarotid_L"].any())

    def test_existing_total_costal_cartilage_is_merged_into_bone(self):
        result, outputs = self.exercise(costal_cartilage=True)
        self.assertEqual(result, "Bone")
        self.assertTrue(outputs["Bone"].flat[-1])
        self.assertEqual(int(outputs["Bone"].sum()), 2)

    def test_all_specialists_run_before_combined_validation(self):
        result, outputs = self.exercise()
        self.assertEqual(result, "Bone")
        self.assertEqual(set(outputs), {"Bone", "Eye_L", "Eye_R", "Parotid_L", "Parotid_R", "JugularVein_L", "JugularVein_R"})
        self.assertTrue(all(mask.any() for mask in outputs.values()))

    def test_missing_required_labels_still_fail_after_tasks_run(self):
        for missing in ("skull", "eye_left", "optic_nerve_left", "optic_nerve_right", "parotid_gland_left", "internal_jugular_vein_left"):
            with self.subTest(missing=missing):
                expected = "left" if missing == "parotid_gland_left" else missing
                with self.assertRaisesRegex(RuntimeError, expected):
                    self.exercise(missing)

    def test_missing_teeth_do_not_reject_other_bone(self):
        for label in ("teeth_upper", "teeth_lower"):
            with self.subTest(label=label):
                result, outputs = self.exercise(missing=label)
                self.assertEqual(result, "Bone")
                self.assertTrue(outputs["Bone"].any())

    def test_empty_upper_and_lower_teeth_do_not_reject_valid_bone(self):
        result, outputs = self.exercise(empty_teeth=True)
        self.assertEqual(result, "Bone")
        self.assertTrue(outputs["Bone"].any())
        self.assertTrue(outputs["Eye_L"].any())
        self.assertTrue(outputs["JugularVein_L"].any())

    def test_empty_optional_zygomatic_components_do_not_block_other_structures(self):
        result, outputs = self.exercise(empty_optional=True)
        self.assertEqual(result, "Bone")
        self.assertTrue(all(mask.any() for mask in outputs.values()))

    def test_lenses_and_optic_nerves_survive_as_separate_small_segments(self):
        _, outputs = self.exercise(distinct_eye_voxels=True)
        import numpy as np
        from solidbody_pipeline.config import VOXEL_CLASS_PRIORITY
        from solidbody_pipeline.partition import partition_voxels

        names = ("Eye_L", "Eye_R", "EyeLens_L", "EyeLens_R", "OpticNerve_L", "OpticNerve_R")
        masks = {name: outputs[name] for name in names}
        for index, name in enumerate(names):
            self.assertEqual(np.flatnonzero(masks[name]).tolist(), [index])
        skin = np.zeros_like(masks["Eye_L"])
        masks["Body"] = skin.copy()
        interior = ~skin
        interior.flat[6] = False
        masks["OpticNerve_L"].flat[6] = True  # Outside the body.
        masks["OpticNerve_R"].flat[3] = True  # Shared candidate with the right lens.
        report = partition_voxels(masks.get, masks.__setitem__, list(masks), VOXEL_CLASS_PRIORITY,
                                  interior, skin, fill_gaps=False, minimum_island_voxels=1000)
        for index, name in enumerate(names[2:], start=2):
            self.assertEqual(np.flatnonzero(masks[name]).tolist(), [index])
            self.assertEqual(report["classes"][name]["common_small_voxels_removed"], 0)
        # Even a non-exempt class keeps its last valid component.
        for index, name in enumerate(names[:2]):
            self.assertEqual(np.flatnonzero(masks[name]).tolist(), [index])
        self.assertEqual(report["overlap_voxels"], 0)
        self.assertEqual(report["outside_voxels"], 0)


if __name__ == "__main__":
    unittest.main()
