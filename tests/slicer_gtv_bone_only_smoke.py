"""Run only GTV and Bone with no existing Body; replace model inference only."""
from pathlib import Path
import sys
import traceback
from unittest.mock import patch
import numpy as np
import slicer
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from solidbody_pipeline import pipeline as p, bone
    ct = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode", "OnlyTwoCT")
    values = np.zeros((8,8,8), dtype=np.int16)
    slicer.util.updateVolumeFromArray(ct, values)
    source = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode", "RTSTRUCT: only two test")
    source.SetReferenceImageGeometryParameterFromVolumeNode(ct)
    tumor = np.zeros_like(values, dtype=np.uint8)
    tumor.flat[0] = 1
    ident = source.GetSegmentation().AddEmptySegment("GTV-T", "GTV-T")
    slicer.util.updateSegmentBinaryLabelmapFromArray(tumor, source, ident, ct)
    calls, errors = [], []
    def prediction(labels):
        node = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode")
        node.SetReferenceImageGeometryParameterFromVolumeNode(ct)
        for name in labels:
            segment_id = node.GetSegmentation().AddEmptySegment(name, name)
            mask = np.zeros_like(values, dtype=np.uint8)
            mask.flat[0:2] = 1
            slicer.util.updateSegmentBinaryLabelmapFromArray(mask, node, segment_id, ct)
        return node
    def total(*args, **kwargs):
        calls.append("total")
        return prediction(["vertebrae_C1", "brain"])
    def specialist(slicer_arg, volume, task, labels, *args, **kwargs):
        calls.append(task)
        return prediction(labels)
    with patch.object(p, "tasks", ["bone", "gtv"]), \
         patch.object(p, "get_pipeline_ct", return_value=ct), patch.object(p, "validate_original_ct", return_value=values), \
         patch.object(p, "run_total_task", side_effect=total), patch.object(bone, "run_total_task", side_effect=specialist), \
         patch.object(slicer.util, "infoDisplay"), patch.object(slicer.util, "errorDisplay", side_effect=lambda message: errors.append(message)):
        p.run_pipeline()
    assert not errors, errors
    outputs = [node for node in slicer.util.getNodesByClass("vtkMRMLSegmentationNode") if node.GetAttribute("SolidBody.InputVolumeID") == ct.GetID()]
    assert len(outputs) == 1
    output = outputs[0]
    seg = output.GetSegmentation()
    names = {seg.GetNthSegment(i).GetName() for i in range(seg.GetNumberOfSegments())}
    assert names == {"GTV", "Bone"}, names
    gtvmask = slicer.util.arrayFromSegmentBinaryLabelmap(output, seg.GetSegmentIdBySegmentName("GTV"), ct)
    bonemask = slicer.util.arrayFromSegmentBinaryLabelmap(output, seg.GetSegmentIdBySegmentName("Bone"), ct)
    np.testing.assert_array_equal(gtvmask, tumor)
    assert bonemask.flat[1] and not bonemask.flat[0]
    assert source.GetSegmentation().GetNumberOfSegments() == 1
    assert calls == ["total", "craniofacial_structures", "headneck_bones_vessels", "head_glands_cavities"]
    print("GTV_AND_BONE_ONLY_WITHOUT_BODY_PASSED", flush=True)
    slicer.app.exit(0)
except BaseException:
    traceback.print_exc()
    slicer.app.exit(1)
