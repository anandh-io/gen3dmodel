"""Run with Slicer --no-main-window --python-script on an empty synthetic scene."""
from pathlib import Path
import sys
import traceback
from unittest.mock import patch

import numpy as np
import slicer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from solidbody_pipeline import pipeline as p


def check_resume():
    ct = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode", "SyntheticCT")
    data = np.zeros((36, 42, 48), dtype=np.int16)
    slicer.util.updateVolumeFromArray(ct, data)
    ct.SetSpacing(1.1, 1.1, 2.5)
    interior = np.zeros(data.shape, dtype=bool)
    interior[4:-4, 4:-4, 4:-4] = True
    shell = p.create_fixed_voxel_skin_shell(interior)
    tumor = np.zeros_like(shell)
    tumor[10:22, 10:22, 10:22] = True
    outside = np.zeros_like(shell)
    outside[0:2, :, :] = True
    # Simulate a bed touching the boundary before the shell grows outward.
    # Stop at Body so the full partition cannot mask a missing checkpoint fix.
    with patch.object(p, "get_pipeline_ct", return_value=ct), \
            patch.object(p, "validate_original_ct", return_value=data), \
            patch.object(p, "tasks", ["body", "tissues"]), \
            patch.object(p, "create_auto_v2_outer_body", return_value=(interior, outside | shell, 0.0)), \
            patch.object(p, "apply_segment_editor_effect"), \
            patch.object(p, "confirm_continue_stop", return_value=False), \
            patch.object(slicer.util, "infoDisplay"), \
            patch.object(slicer.util, "errorDisplay", side_effect=AssertionError):
        p.run_pipeline(outer_body=2)
    node, = slicer.util.getNodesByClass("vtkMRMLSegmentationNode")
    assert node.GetAttribute("SolidBody.PipelineStage") == "hollow_complete"

    def put(name, mask):
        segments = node.GetSegmentation()
        ident = segments.GetSegmentIdBySegmentName(name) or segments.AddEmptySegment(name, name)
        slicer.util.updateSegmentBinaryLabelmapFromArray(mask.astype(np.uint8), node, ident, ct)

    def read(name):
        ident = node.GetSegmentation().GetSegmentIdBySegmentName(name)
        return slicer.util.arrayFromSegmentBinaryLabelmap(node, ident, ct).astype(bool)

    np.testing.assert_array_equal(read("Body"), shell)
    np.testing.assert_array_equal(read("Support"), outside)

    # Recreate a legacy checkpoint that still contains skin and internal voxels.
    put("Support", outside | shell | tumor)
    node.CreateClosedSurfaceRepresentation()
    with patch.object(p, "get_pipeline_ct", return_value=ct), \
            patch.object(p, "validate_original_ct", return_value=data), \
            patch.object(p, "tasks", ["gtv"]), \
            patch.object(p, "rtstruct_gtv_mask", return_value=(tumor, {})), \
            patch.object(slicer.util, "confirmYesNoDisplay", return_value=True), \
            patch.object(slicer.util, "infoDisplay"), \
            patch.object(slicer.util, "errorDisplay", side_effect=AssertionError):
        # A later failure must roll back even the early cleanup.
        original = read("Support")
        def fail_after_cleanup(*args, **kwargs):
            np.testing.assert_array_equal(read("Support"), outside)
            raise RuntimeError("Simulated later failure")
        with patch.object(p, "partition_voxels", side_effect=fail_after_cleanup):
            try:
                p.run_pipeline(outer_body=2)
            except RuntimeError as exc:
                assert str(exc) == "Simulated later failure", exc
            else:
                raise AssertionError("Simulated failure did not propagate")
        np.testing.assert_array_equal(read("Support"), original)
        np.testing.assert_array_equal(read("Body"), shell)
        assert not node.GetSegmentation().GetSegmentIdBySegmentName("GTV")

        for expected in (outside, np.zeros_like(shell)):
            put("Support", expected | shell | tumor)
            p.run_pipeline(outer_body=2)
            np.testing.assert_array_equal(read("Body"), shell)
            np.testing.assert_array_equal(read("GTV"), tumor)
            np.testing.assert_array_equal(read("Support"), expected)
            assert len(slicer.util.getNodesByClass("vtkMRMLSegmentationNode")) == 1


try:
    check_resume()
    print("GEN3D_SUPPORT_RESUME_PASSED", flush=True)
    slicer.app.exit(0)
except BaseException:
    traceback.print_exc()
    slicer.app.exit(1)
