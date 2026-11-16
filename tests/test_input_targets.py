"""Test reference selection with multiple loaded volumes, without a Slicer GUI."""

import ast
import math
from pathlib import Path
from types import SimpleNamespace
import unittest


def helpers():
    path = Path(__file__).resolve().parents[1] / "solidbody_pipeline" / "slicer_support.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    selected = [node for node in tree.body if isinstance(node, ast.Assign)
                and all(isinstance(t, ast.Name) and t.id.startswith("CT_") for t in node.targets)
                or isinstance(node, ast.FunctionDef)
                and node.name in ("get_pipeline_ct", "validate_original_ct", "_streaming_intensity_statistics")]
    namespace = {"math": math}
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(path), "exec"), namespace)
    return namespace


class Volume:
    def __init__(self, name, ident, attributes=None):
        self.name, self.ident, self.attributes = name, ident, attributes or {}

    def GetName(self):
        return self.name

    def GetID(self):
        return self.ident

    def IsA(self, kind):
        return kind == "vtkMRMLScalarVolumeNode"

    def GetAttribute(self, key):
        return self.attributes.get(key)


class TargetSelectionTests(unittest.TestCase):
    def setUp(self):
        self.ns = helpers()
        self.original = Volume("CT", "native")
        self.one = Volume("CT_Interpolated_1mm", "one", {"CTInterpolation.Pipeline": "linear-1mm-v2", "CTInterpolation.SourceVolumeID": "native"})
        self.half = Volume("CT_Interpolated_0_5mm", "half", {"CTInterpolation.Pipeline": "linear-0.5mm-v1", "CTInterpolation.SourceVolumeID": "native"})
        self.volumes = [self.original, self.one, self.half]
        self.ns["get_active_ct"] = lambda slicer: self.half
        self.slicer = SimpleNamespace(
            util=SimpleNamespace(getNodesByClass=lambda kind: self.volumes),
            mrmlScene=SimpleNamespace(GetNodeByID=lambda ident: next((v for v in self.volumes if v.ident == ident), None)))

    def select(self, target):
        return self.ns["get_pipeline_ct"](self.slicer, target)

    def test_explicit_interpolated_grid_ignores_active_volume(self):
        self.assertIs(self.select("1"), self.one)
        self.assertIs(self.select("0.5"), self.half)

    def test_original_resolves_provenance_and_preserves_native_volume(self):
        self.assertIs(self.select("original"), self.original)
        self.assertIs(self.select("2.5"), self.original)

    def test_no_silent_resolution_fallback(self):
        self.volumes.remove(self.one)
        with self.assertRaisesRegex(RuntimeError, "CT_Interpolated_1mm"):
            self.select("1")

    def test_duplicate_and_ambiguous_originals_are_rejected(self):
        self.volumes.append(Volume("CT_Interpolated_1mm", "duplicate"))
        with self.assertRaises(RuntimeError):
            self.select("1")
        self.ns["get_active_ct"] = lambda slicer: None
        self.volumes.append(Volume("Another CT", "another"))
        with self.assertRaisesRegex(RuntimeError, "uniquely"):
            self.select("original")

    def test_invalid_target(self):
        with self.assertRaises(ValueError):
            self.select("3")

    def test_native_summary_keeps_exact_range_and_nonfinite_checks(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("NumPy required")
        self.ns["np"] = np
        for dtype in (np.int16, np.float32):
            values = np.arange(240, dtype=dtype).reshape(6, 8, 5) - 100
            full = self.ns["_streaming_intensity_statistics"](values)
            calls = []
            summary = self.ns["_streaming_intensity_statistics"](values, summary_only=True, progress=lambda: calls.append(True))
            for key in ("minimum", "maximum", "nan_count", "infinite_count"):
                self.assertEqual(summary[key], full[key])
            self.assertTrue(calls)
        values = np.array([[[float("nan"), float("inf"), -1000, 800]]], dtype=np.float32)
        summary = self.ns["_streaming_intensity_statistics"](values, summary_only=True)
        self.assertEqual(summary, {"minimum": -1000, "maximum": 800, "nan_count": 1, "infinite_count": 1})

    def test_native_validation_keeps_integer_values_and_anisotropic_spacing(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("NumPy is required; run with PythonSlicer")
        data = np.array([[[-1000, 0], [200, 1000]], [[-800, 50], [300, 900]]], dtype=np.int32)
        original = data.copy()
        self.original.GetTransformNodeID = lambda: None
        image = SimpleNamespace(GetDimensions=lambda: (2, 2, 2), GetPointData=lambda: SimpleNamespace(GetScalars=lambda: True))
        self.original.GetImageData = lambda: image
        self.slicer.util.arrayFromVolume = lambda volume: data
        matrix = np.diag([1.101562, 1.101562, 2.5, 1])
        self.ns.update(np=np, _volume_ijk_to_ras=lambda volume: matrix)
        result = self.ns["validate_original_ct"](self.slicer, self.original)
        self.assertIs(result, data)
        np.testing.assert_array_equal(result, original)
        self.assertEqual(result.dtype, np.int32)
        self.original.attributes["DICOM.Modality"] = "MR"
        with self.assertRaisesRegex(RuntimeError, "not CT"):
            self.ns["validate_original_ct"](self.slicer, self.original)


if __name__ == "__main__":
    unittest.main()
