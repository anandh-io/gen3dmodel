"""Real native effects, body-only execution and later Fat resumption."""
from pathlib import Path
import sys
import traceback
from unittest.mock import patch
import numpy as np
import slicer
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    slicer.util.mainWindow().hide()
    from solidbody_pipeline import pipeline as p
    from solidbody_pipeline.body import unpack_body_envelope
    ct = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode", "AutoV2SmokeCT")
    values = np.full((30, 40, 40), -1000, dtype=np.int16)
    values[4:26, 7:33, 7:33] = 0
    values[:, 15:23, 15:23] = -1000  # Open-ended internal cavity.
    slicer.util.updateVolumeFromArray(ct, values)
    ct.SetSpacing(1.1, 1.1, 2.5)
    editor = slicer.modules.segmenteditor.widgetRepresentation().self().editor
    parameters = editor.mrmlSegmentEditorNode()
    parameters.SetMasterVolumeIntensityMask(True)
    parameters.SetMasterVolumeIntensityMaskRange(1000, 2000)
    errors = []
    effects = []
    actual_effect = p.apply_segment_editor_effect
    def effect(*args):
        effects.append((args[2], args[3].copy()))
        return actual_effect(*args)
    with patch.object(p, "confirm_continue_stop", return_value=True), patch.object(p, "get_pipeline_ct", return_value=ct), patch.object(p, "validate_original_ct", return_value=values), patch.object(p, "POSTERIOR_CUT_DEPTH_MM", 0), patch.object(p, "tasks", ["body"]), patch.object(p, "apply_segment_editor_effect", side_effect=effect), patch.object(slicer.util, "errorDisplay", side_effect=lambda message,*a,**kw: errors.append(message)), patch.object(slicer.util, "infoDisplay"):
        p.run_pipeline(outer_body=2)
    assert not errors, errors
    nodes = [n for n in slicer.util.getNodesByClass("vtkMRMLSegmentationNode") if n.GetAttribute("SolidBody.OuterBodyMode") == "auto-v2"]
    assert len(nodes) == 1, len(nodes)
    node = nodes[0]
    body_id = node.GetSegmentation().GetSegmentIdBySegmentName("Body")
    shell = slicer.util.arrayFromSegmentBinaryLabelmap(node, body_id, ct).astype(bool)
    solid = unpack_body_envelope(node.GetAttribute("SolidBody.SolidEnvelope"), values.shape)
    assert shell.any() and not np.any(shell & solid)
    assert node.GetDisplayNode().GetOpacity3D() == 1.0
    assert abs(node.GetDisplayNode().GetOpacity2DFill() - 0.35) < 1e-6
    assert not parameters.GetMasterVolumeIntensityMask()
    assert solid[15, 18, 18], "Internal slice cavity was not filled"
    assert [e[1].get("SmoothingMethod", e[0]) for e in effects] == ["MORPHOLOGICAL_OPENING", "JOINT_TAUBIN", "Hollow"], effects
    assert effects[-1][1]["ShellMode"] == "INSIDE_SURFACE"
    assert node.GetAttribute("SolidBody.SkinMode") == "millimeters"
    assert node.GetSegmentation().GetConversionParameter("Smoothing factor") == "0.6"
    # Simulate an old Bone result with an exterior artifact and an interior correction.
    bone = np.zeros_like(solid)
    inside_index = tuple(np.argwhere(solid)[len(np.argwhere(solid)) // 2])
    bone[inside_index] = True
    bone[0, 0, 0] = True
    bone_id = node.GetSegmentation().AddEmptySegment("Bone", "Bone")
    slicer.util.updateSegmentBinaryLabelmapFromArray(bone.astype(np.uint8), node, bone_id, ct)
    with patch.object(p, "confirm_continue_stop", return_value=True), patch.object(p, "get_pipeline_ct", return_value=ct), patch.object(p, "validate_original_ct", return_value=values), patch.object(p, "POSTERIOR_CUT_DEPTH_MM", 0), patch.object(p, "tasks", ["fat"]), patch.object(slicer.util, "errorDisplay", side_effect=lambda message,*a,**kw: errors.append(message)), patch.object(slicer.util, "infoDisplay"):
        p.run_pipeline(outer_body=2)
    assert not errors, errors
    np.testing.assert_array_equal(slicer.util.arrayFromSegmentBinaryLabelmap(node, body_id, ct).astype(bool), shell)
    np.testing.assert_array_equal(slicer.util.arrayFromVolume(ct), values)
    assert node.GetSegmentation().GetSegmentIdBySegmentName("Other")
    actual_bone = slicer.util.arrayFromSegmentBinaryLabelmap(node, bone_id, ct).astype(bool)
    np.testing.assert_array_equal(actual_bone, bone & solid)
    assert actual_bone[inside_index] and not actual_bone[0, 0, 0]
    print("AUTO_V2_NATIVE_EFFECTS_AND_FAT_RESUMPTION_PASSED", flush=True)
    slicer.app.exit(0)
except BaseException:
    traceback.print_exc()
    slicer.app.exit(1)
