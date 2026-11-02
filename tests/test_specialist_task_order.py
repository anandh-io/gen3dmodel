"""Exercise specialist aggregation: later-task labels cannot be checked early."""

import contextlib
import io
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch


class SpecialistTaskOrderTests(unittest.TestCase):
    def exercise(self, missing=None, empty_optional=False):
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
            if task == "headneck_bones_vessels":
                self.assertEqual(set(kwargs["required_nonzero_labels"]), {
                    "internal_jugular_vein_left", "internal_jugular_vein_right"})
            return segment_node(label for label in labels if label != missing)

        def add_segment(name, mask, color, visible=True):
            outputs[name] = mask.copy()
            return name

        slicer = SimpleNamespace(
            app=SimpleNamespace(processEvents=lambda: None),
            mrmlScene=SimpleNamespace(RemoveNode=lambda node: None),
            util=SimpleNamespace(arrayFromSegmentBinaryLabelmap=lambda *args:
                np.zeros(shape, dtype=np.uint8) if empty_optional and args[1].startswith("zygomatic_arch_")
                else np.ones(shape, dtype=np.uint8)))
        mapping = SimpleNamespace(class_map={task: {} for task in (
            "craniofacial_structures", "headneck_bones_vessels", "head_glands_cavities")})
        with patch.object(bone, "run_total_task", side_effect=predict), \
                patch.object(bone, "BONE_POSTERIOR_CUT_RAS_Y_MM", None), \
                patch.object(bone, "BONE_SMOOTHING_KERNEL_MM", 0.0), \
                patch.dict(sys.modules, {"totalsegmentator.map_to_binary": mapping}), \
                contextlib.redirect_stdout(io.StringIO()):
            try:
                result = bone.create_bone_from_totalsegmentator(
                    slicer, SimpleNamespace(), np.zeros(shape, dtype=np.int32), segment_node([]),
                    lambda *args: None, None, add_segment, higher_order_resampling=True)
            finally:
                self.assertEqual(calls, ["craniofacial_structures", "headneck_bones_vessels", "head_glands_cavities"])
        return result, outputs

    def test_all_specialists_run_before_combined_validation(self):
        result, outputs = self.exercise()
        self.assertEqual(result, "Bone")
        self.assertEqual(set(outputs), {"Bone", "Eyes", "Parotid", "Internal jugular vein"})
        self.assertTrue(all(mask.any() for mask in outputs.values()))

    def test_missing_required_labels_still_fail_after_tasks_run(self):
        for missing in ("teeth_upper", "eye_left", "parotid_gland_left", "internal_jugular_vein_left"):
            with self.subTest(missing=missing):
                expected = "left" if missing == "parotid_gland_left" else missing
                with self.assertRaisesRegex(RuntimeError, expected):
                    self.exercise(missing)

    def test_empty_optional_zygomatic_components_do_not_block_other_structures(self):
        result, outputs = self.exercise(empty_optional=True)
        self.assertEqual(result, "Bone")
        self.assertTrue(all(mask.any() for mask in outputs.values()))


if __name__ == "__main__":
    unittest.main()
