import json
from pathlib import Path
import tempfile
import unittest

class OptionalTeethTests(unittest.TestCase):
    def setUp(self):
        try:
            import nibabel as nib
            import numpy as np
        except ImportError:
            self.skipTest("Run with PythonSlicer")
        from solidbody_pipeline import totalsegmentator as ts
        self.nib, self.np, self.ts = nib, np, ts
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = self.root / "craniofacial_structures"
        self.output.mkdir()
        self.expected = ["skull", "teeth_lower", "teeth_upper"]
        self.affine = np.eye(4)
        nib.save(nib.Nifti1Image(np.ones((3, 3, 3), dtype=np.uint8), self.affine), self.output / "skull.nii.gz")

    def audit(self):
        return self.ts._audit_output_directory(str(self.output), self.expected, (3, 3, 3), self.affine, self.ts._OPTIONAL_MISSING_LABELS["craniofacial_structures"])

    def test_missing_teeth_accepted_but_missing_skull_rejected(self):
        audit = self.audit()
        self.assertTrue(audit["complete"])
        self.assertEqual(audit["optional_missing"], ["teeth_lower", "teeth_upper"])
        (self.output / "skull.nii.gz").unlink()
        self.assertFalse(self.audit()["complete"])

    def test_corrupt_present_teeth_remain_rejected(self):
        (self.output / "teeth_lower.nii.gz").write_bytes(b"corrupt")
        audit = self.audit()
        self.assertFalse(audit["complete"])
        self.assertTrue(audit["invalid"])

    def test_existing_successful_inference_with_absent_teeth_is_reused(self):
        manifest = {"exit_code": 0, "completed": False, "expected": self.expected, "versions": {}, "settings": {"required_nonzero_labels": self.expected}}
        (self.output / "task_audit.json").write_text(json.dumps(manifest))
        cached, audit = self.ts._task_cache_directory(str(self.root), "craniofacial_structures", self.expected, (3, 3, 3), self.affine, {}, {"required_nonzero_labels": ["skull"]})
        self.assertEqual(cached, str(self.output))
        self.assertTrue(audit["completed"])
        self.assertEqual(audit["required_zero_voxel"], [])
