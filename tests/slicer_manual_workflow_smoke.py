"""Real Slicer masks, manual edits, selected-stage execution and rollback.

Model inference is replaced with synthetic predictions; no patient data is used.
"""
from pathlib import Path
import sys
import traceback
from unittest.mock import patch
import numpy as np
import slicer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from solidbody_pipeline import pipeline as p
    from solidbody_pipeline.body import pack_body_envelope, create_fixed_voxel_skin_shell
    from solidbody_pipeline.config import TS_GROUP_NAMES, SKIN_LAYER_VOXELS, SKIN_OPENING_CLOSE_RADIUS_MM
    ct = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode", "ManualWorkflowCT")
    values = np.zeros((14, 14, 14), dtype=np.int16)
    slicer.util.updateVolumeFromArray(ct, values)
    interior = np.zeros_like(values, dtype=bool)
    interior[2:12, 2:12, 2:12] = True
    shell = create_fixed_voxel_skin_shell(interior, SKIN_LAYER_VOXELS)
    node = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode", "ManualWorkflow")
    node.CreateDefaultDisplayNodes()
    node.SetReferenceImageGeometryParameterFromVolumeNode(ct)
    def put(name, mask, target=node):
        seg = target.GetSegmentation()
        ident = seg.GetSegmentIdBySegmentName(name) or seg.AddEmptySegment(name, name)
        slicer.util.updateSegmentBinaryLabelmapFromArray(mask.astype(np.uint8), target, ident, ct)
        return ident
    put("Body", shell)
    put("Support", np.zeros_like(shell))
    bone = np.zeros_like(shell)
    bone[3, 3, 3] = bone[3, 3, 4] = True  # Includes a synthetic manual correction.
    put("Bone", bone)
    attrs = {"InputVolumeID": ct.GetID(), "PipelineVersion": "grouped11-original-external-envelope-v1",
             "PipelineStage": "internal_complete", "SkinLayerVoxels": str(SKIN_LAYER_VOXELS),
             "SkinCloseRadiusMm": str(SKIN_OPENING_CLOSE_RADIUS_MM), "OuterBodyMode": "manual",
             "PipelineSpeed": "normal", "HigherOrderResampling": "false", "EnvelopeShape": repr(values.shape),
             "SolidEnvelope": pack_body_envelope(interior), "SkinEnvelope": pack_body_envelope(shell)}
    for name, value in attrs.items():
        node.SetAttribute("SolidBody." + name, value)
    errors, messages = [], []
    def predict(*args, **kwargs):
        temporary = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode")
        temporary.SetReferenceImageGeometryParameterFromVolumeNode(ct)
        for index, name in enumerate(TS_GROUP_NAMES):
            mask = np.zeros_like(shell)
            mask[5, 5, index + 2] = True
            put(name, mask, temporary)
        return temporary
    def specialists(slicer_arg, volume, ct_array, total, update, label, add, **kwargs):
        # The Bone callback must preserve the existing Bone during Tissues-only.
        add("Bone", np.ones_like(shell), (1, 1, 1))
        for index, name in enumerate(("Eyes", "Parotid", "CS")):
            mask = np.zeros_like(shell)
            mask[7, 7, index + 3] = True
            add(name, mask, (1, 1, 1))
        return node.GetSegmentation().GetSegmentIdBySegmentName("Bone")
    def read(name):
        return slicer.util.arrayFromSegmentBinaryLabelmap(node, node.GetSegmentation().GetSegmentIdBySegmentName(name), ct).copy()
    with patch.object(p, "get_pipeline_ct", return_value=ct), patch.object(p, "validate_original_ct", return_value=values), \
         patch.object(p, "run_total_task", side_effect=predict), patch.object(p, "group_total_label", side_effect=lambda name: name), \
         patch.object(p, "create_bone_from_totalsegmentator", side_effect=specialists), \
         patch.object(p, "confirm_continue_stop", return_value=True), \
         patch.object(slicer.util, "infoDisplay", side_effect=lambda message, *args: messages.append(message)), \
         patch.object(slicer.util, "errorDisplay", side_effect=lambda message, *args: errors.append(message)), \
         patch.object(slicer.util, "confirmYesNoDisplay", return_value=True):
        with patch.object(p, "tasks", ["tissues"]):
            p.run_pipeline()
        assert not errors, errors
        np.testing.assert_array_equal(read("Bone"), bone)
        brain = read("Brain")
        brain[9, 9, 9] = 1  # A correction made after tissue generation.
        put("Brain", brain)
        node.GetDisplayNode().SetSegmentVisibility(node.GetSegmentation().GetSegmentIdBySegmentName("Brain"), False)
        before = {node.GetSegmentation().GetNthSegment(i).GetName(): read(node.GetSegmentation().GetNthSegment(i).GetName())
                  for i in range(node.GetSegmentation().GetNumberOfSegments())}
        with patch.object(p, "tasks", ["fat"]):
            p.run_pipeline()
        assert not errors, errors
        for name, original in before.items():
            np.testing.assert_array_equal(read(name), original)
        assert not node.GetDisplayNode().GetSegmentVisibility(node.GetSegmentation().GetSegmentIdBySegmentName("Brain"))
        # Existing Body/Fat, pending Air: skip Body and refill selected Fat last.
        air = np.zeros_like(shell)
        air[8, 8, 8] = True
        def new_air(**kwargs):
            # Deferred Other may remain until its checkpoint, but must not block Air.
            assert not kwargs["occupied_mask"][8, 8, 8]
            return air.copy(), 1
        with patch.object(p, "tasks", ["body", "air", "fat"]), \
             patch.object(slicer.util, "confirmYesNoDisplay", return_value=False), \
             patch.object(p, "create_air_mask", side_effect=new_air), \
             patch.object(p, "trim_lateral_air", side_effect=lambda mask, *args: mask), \
             patch.object(p, "AIR_MIN_ISLAND_VOXELS", 0):
            p.run_pipeline()
        assert not errors, errors
        assert read("Air")[8, 8, 8]
        assert not read("Other")[8, 8, 8]
        for name, original in before.items():
            np.testing.assert_array_equal(read(name), original)
        rtstruct = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode", "RTSTRUCT: tumor test")
        rtstruct.SetReferenceImageGeometryParameterFromVolumeNode(ct)
        tumor = np.zeros_like(shell)
        tumor[10,10,10] = True
        put("GTV-T", tumor, rtstruct)
        with patch.object(p, "tasks", ["gtv", "fat"]):
            p.run_pipeline()
        assert not errors, errors
        np.testing.assert_array_equal(read("GTV"), tumor)
        assert not read("Other")[10,10,10]
        np.testing.assert_array_equal(slicer.util.arrayFromSegmentBinaryLabelmap(rtstruct, "GTV-T", ct), tumor)
        fat_before = read("Other")
        with patch.object(p, "tasks", ["bone"]), patch.object(p, "run_total_task", side_effect=RuntimeError("synthetic inference failure")):
            p.run_pipeline()
        assert errors and "synthetic inference failure" in errors[-1]
        np.testing.assert_array_equal(read("Bone"), bone)
        np.testing.assert_array_equal(read("Brain"), brain)
        np.testing.assert_array_equal(read("Other"), fat_before)
        assert not node.GetDisplayNode().GetSegmentVisibility(node.GetSegmentation().GetSegmentIdBySegmentName("Brain"))
    print("MANUAL_WORKFLOW_AND_ROLLBACK_SMOKE_PASSED", flush=True)
    slicer.app.exit(0)
except BaseException:
    traceback.print_exc()
    slicer.app.exit(1)
