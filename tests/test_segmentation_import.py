"""Regression: terminology-renamed display labels must not fail import audits."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch


class SegmentationImportTests(unittest.TestCase):
    def run_import(self, imported_labels, missing_teeth=False):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("Run with PythonSlicer for NumPy")
        from solidbody_pipeline import totalsegmentator as ts

        expected = ["skull", "teeth_upper", "teeth_lower"] if missing_teeth else ["kidney_left", "spinal_cord", "brain"]
        labels = list(imported_labels)
        segmentation = SimpleNamespace(
            GetNumberOfSegments=lambda: len(labels),
            GetNthSegmentID=lambda index: labels[index],
            GetSegment=lambda ident: SimpleNamespace(GetName=lambda: "Terminology display name for " + ident),
        )
        node = SimpleNamespace(
            CreateDefaultDisplayNodes=lambda: None,
            SetReferenceImageGeometryParameterFromVolumeNode=lambda volume: None,
            SetAttribute=lambda *args: None,
            GetSegmentation=lambda: segmentation,
        )
        removed = []
        def read(*args, **kwargs):
            if missing_teeth:
                self.assertEqual(kwargs["subset"], ["skull"])
        logic = SimpleNamespace(readSegmentationFolder=read)
        slicer = SimpleNamespace(
            mrmlScene=SimpleNamespace(
                GenerateUniqueName=lambda name: name,
                AddNewNodeByClass=lambda *args: node,
                RemoveNode=removed.append,
            ),
            util=SimpleNamespace(
                selectModule=lambda name: None,
                # Includes an empty mask, which is valid when that anatomy is
                # absent from the field of view and is not required nonempty.
                arrayFromSegmentBinaryLabelmap=lambda *args: np.zeros((2, 3, 4), dtype=np.uint8),
            ),
            app=SimpleNamespace(processEvents=lambda: None),
            modules=SimpleNamespace(totalsegmentator=SimpleNamespace(
                widgetRepresentation=lambda: SimpleNamespace(self=lambda: SimpleNamespace(logic=logic)))),
        )
        volume = SimpleNamespace(GetImageData=lambda: SimpleNamespace(GetDimensions=lambda: (4, 3, 2)),
                                 GetName=lambda: "CT", GetID=lambda: "ct-id")
        with patch.object(ts, "_expected_labels", return_value=expected), \
                patch.object(ts, "_run_cli_task", return_value=("existing-validated-cache", {"complete": True, "missing": ["teeth_upper", "teeth_lower"] if missing_teeth else []})) as run:
            result = ts.run_total_task(slicer, volume, "craniofacial_structures" if missing_teeth else "total", None, lambda *args: None, "normal", False,
                                       higher_order_resampling=True)
            self.assertTrue(run.call_args.kwargs["higher_order_resampling"])
        return result, node, removed

    def test_standard_display_names_and_empty_masks_are_accepted(self):
        result, node, removed = self.run_import(["kidney_left", "spinal_cord", "brain"])
        self.assertIs(result, node)
        self.assertEqual(removed, [])

    def test_missing_teeth_are_not_requested_from_slicer_importer(self):
        result, node, removed = self.run_import(["skull"], missing_teeth=True)
        self.assertIs(result, node)
        self.assertEqual(removed, [])

    def test_missing_machine_label_is_still_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "spinal_cord"):
            self.run_import(["kidney_left", "brain"])


if __name__ == "__main__":
    unittest.main()
