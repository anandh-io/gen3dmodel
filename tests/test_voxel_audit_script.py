"""Ensure the standalone checker reports unique gaps/overlaps accurately."""

import importlib.util
from pathlib import Path
import unittest


class VoxelAuditScriptTests(unittest.TestCase):
    def setUp(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("Run with PythonSlicer for NumPy")
        self.np = np
        path = Path(__file__).resolve().parents[1] / "tools/Check_Unused_Voxels.py"
        spec = importlib.util.spec_from_file_location("voxel_check", path)
        self.script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.script)

    def test_counts_unique_overlaps_and_gaps_inside_target(self):
        domain = self.np.zeros((2, 2, 3), dtype=bool)
        domain[0] = True
        a, b, c = [self.np.zeros_like(domain) for _ in range(3)]
        a[0, 0, :2] = True
        b[0, 0, 1:] = True
        c[0, 0, 1] = True  # Triple overlap counts as one affected voxel.
        a[1, 0, 0] = True  # Outside the target.
        unused, overlap, report = self.script.audit_masks(domain, iter([("Bone", a), ("Brain", b), ("OtherOrg", c)]))
        self.assertEqual(report["target_voxels"], 6)
        self.assertEqual(report["unused_voxels"], 3)
        self.assertEqual(report["overlapping_voxels"], 1)
        self.assertEqual(report["assigned_outside_voxels"], 1)
        self.assertEqual(int(unused.sum()), 3)
        self.assertEqual(int(overlap.sum()), 1)

    def test_exact_coverage_has_no_errors(self):
        domain = self.np.ones((2, 2, 2), dtype=bool)
        _, _, report = self.script.audit_masks(domain, [("Fat", domain)])
        for key in ("unused_voxels", "overlapping_voxels", "assigned_outside_voxels"):
            self.assertEqual(report[key], 0)


if __name__ == "__main__":
    unittest.main()
