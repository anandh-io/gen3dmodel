"""Real native effects, body-only execution and later Fat resumption."""
from pathlib import Path
import sys
import traceback
from unittest.mock import patch
import numpy as np
import slicer
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    if slicer.util.mainWindow() is not None:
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
    body_id = node.GetSegmentation().GetSegmentIdBySegmentName("BodyShell")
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
    support_id = node.GetSegmentation().GetSegmentIdBySegmentName("Support")
    support_reference = np.zeros_like(solid)
    support_reference[0:2, 0:2, 0:2] = True
    slicer.util.updateSegmentBinaryLabelmapFromArray(support_reference.astype(np.uint8), node, support_id, ct)
    node.CreateClosedSurfaceRepresentation()
    old_support_surface = node.GetSegmentation().GetSegment(support_id).GetRepresentation("Closed surface")
    old_support_surface.Initialize()
    node.GetDisplayNode().SetSegmentVisibility3D(support_id, False)
    # Inject raw predictions and specialist outputs at disjoint interior points.
    coords = [tuple(x) for x in np.argwhere(solid)[::max(1, int(solid.sum()) // 30)][:20]]
    source_names = ("brain", "spinal_cord", "liver", "heart", "kidney_left", "autochthon_left", "thyroid_gland", "lung_upper_lobe_left")
    raw_masks = {}
    def predict(*args, **kwargs):
        raw = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode")
        raw.SetReferenceImageGeometryParameterFromVolumeNode(ct)
        for index, name in enumerate(source_names):
            ident = raw.GetSegmentation().AddEmptySegment(name, name)
            mask = np.zeros_like(solid)
            mask[coords[index]] = True
            raw_masks[name] = mask
            slicer.util.updateSegmentBinaryLabelmapFromArray(mask.astype(np.uint8), raw, ident, ct)
        return raw
    def specialist(slicer_arg, volume, ct_array, total, update, label, add, **kwargs):
        bone_id = None
        for index, name in enumerate(("Bone", "Eye_L", "Eye_R", "Parotid_L", "Parotid_R", "JugularVein_L", "JugularVein_R"), 8):
            mask = np.zeros_like(solid)
            mask[coords[index]] = True
            ident = add(name, mask, (0.5, 0.5, 0.5))
            if name == "Bone":
                bone_id = ident
        return bone_id
    with patch.object(p, "confirm_continue_stop", return_value=True), patch.object(p, "get_pipeline_ct", return_value=ct), patch.object(p, "validate_original_ct", return_value=values), patch.object(p, "POSTERIOR_CUT_DEPTH_MM", 0), patch.object(p, "tasks", ["bone", "tissues", "fat"]), patch.object(p, "run_total_task", side_effect=predict), patch.object(p, "create_bone_from_totalsegmentator", side_effect=specialist), patch.object(slicer.util, "errorDisplay", side_effect=lambda message,*a,**kw: errors.append(message)), patch.object(slicer.util, "infoDisplay"):
        p.run_pipeline(outer_body=2)
    assert not errors, errors
    def read(name):
        ident = node.GetSegmentation().GetSegmentIdBySegmentName(name)
        return slicer.util.arrayFromSegmentBinaryLabelmap(node, ident, ct).astype(bool)
    assert read("Brain")[coords[0]] and read("SpinalCord")[coords[1]]
    assert all(read("OtherOrgans")[coords[i]] for i in (2, 3, 4)), "OtherOrgans union failed"
    assert read("JugularVein_L")[coords[13]] and read("JugularVein_R")[coords[14]], "Jugular side split failed"
    assert not read("OtherOrgans")[coords[5]], "Discarded muscle was included in OtherOrgans"
    assert read("OtherTissue")[coords[5]], "Residual fill did not cover discarded muscle region"
    assert read("Thyroid")[coords[6]] and read("Lung")[coords[7]]
    seg = node.GetSegmentation()
    names = {seg.GetNthSegment(i).GetName() for i in range(seg.GetNumberOfSegments())}
    assert not names & {"Fat", "OtherOrg", "Spinal cord", "Deep back muscle", "Thyroid gland", "Internal jugular vein", "Liver", "Heart", "RemovedBed_support"}, names
    support_id = seg.GetSegmentIdBySegmentName("Support")
    assert support_id
    assert node.GetDisplayNode().GetSegmentVisibility3D(support_id)
    support_surface = seg.GetSegment(support_id).GetRepresentation("Closed surface")
    assert support_surface is not None and support_surface.GetNumberOfPoints() > 0
    node.GetDisplayNode().SetSegmentVisibility(support_id, True)
    assert node.GetDisplayNode().GetSegmentVisibility(support_id)
    assert node.GetDisplayNode().GetSegmentVisibility3D(support_id)
    np.testing.assert_array_equal(read("Support"), support_reference)
    from solidbody_pipeline.config import SEGMENT_COLORS
    for index in range(seg.GetNumberOfSegments()):
        segment = seg.GetNthSegment(index)
        np.testing.assert_allclose(segment.GetColor(), SEGMENT_COLORS[segment.GetName()])
    np.testing.assert_array_equal(read("BodyShell"), shell)
    print("HAN3D_CLASSES_SIDE_SPLIT_SUPPORT_AND_RESIDUAL_PASSED", flush=True)
    slicer.app.exit(0)
except BaseException:
    traceback.print_exc()
    slicer.app.exit(1)
