"""Regression for the Slicer/VTK namespace error before inference starts."""

from types import SimpleNamespace
import unittest


class InputFingerprintTests(unittest.TestCase):
    def test_fingerprint_uses_vtk_without_requiring_slicer_vtk_alias(self):
        try:
            import numpy as np
            import vtk
        except ImportError:
            self.skipTest("Run with PythonSlicer for NumPy and VTK")
        from solidbody_pipeline import totalsegmentator as ts

        data = np.arange(24, dtype=np.int32).reshape(2, 3, 4)
        matrix = vtk.vtkMatrix4x4()
        matrix.SetElement(0, 0, 1.101562)
        matrix.SetElement(1, 1, 1.101562)
        matrix.SetElement(2, 2, 2.5)
        image = SimpleNamespace(GetMTime=lambda: 1, GetDimensions=lambda: (4, 3, 2))
        volume = SimpleNamespace(GetImageData=lambda: image, GetID=lambda: "test-native-ct",
                                 GetMTime=lambda: 1, GetSpacing=lambda: (1.101562, 1.101562, 2.5),
                                 GetIJKToRASMatrix=lambda destination: destination.DeepCopy(matrix))
        slicer = SimpleNamespace(util=SimpleNamespace(arrayFromVolume=lambda node: data))
        self.assertFalse(hasattr(slicer, "vtkMatrix4x4"))
        previous_cache = ts._INPUT_FINGERPRINTS
        ts._INPUT_FINGERPRINTS = {}
        try:
            first = ts._input_fingerprint(slicer, volume)
            self.assertEqual(len(first), 64)
            self.assertEqual(first, ts._input_fingerprint(slicer, volume))
            # Geometry participates in the fingerprint, preventing reuse of
            # predictions for a differently positioned reference volume.
            matrix.SetElement(0, 3, 10.0)
            volume.GetMTime = lambda: 2
            self.assertNotEqual(first, ts._input_fingerprint(slicer, volume))
            np.testing.assert_array_equal(data, np.arange(24, dtype=np.int32).reshape(2, 3, 4))
        finally:
            ts._INPUT_FINGERPRINTS = previous_cache


if __name__ == "__main__":
    unittest.main()
