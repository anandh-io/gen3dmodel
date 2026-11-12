"""Verify actual Bone extraction preserves the real general-prediction node."""
from pathlib import Path
import sys
import traceback
from unittest.mock import patch
import slicer
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from solidbody_pipeline import bone
    ct = slicer.mrmlScene.AddNewNodeByClass('vtkMRMLScalarVolumeNode')
    values = np.zeros((8,8,8),dtype=np.int16)
    slicer.util.updateVolumeFromArray(ct,values)
    def make(labels):
        node=slicer.mrmlScene.AddNewNodeByClass('vtkMRMLSegmentationNode')
        node.SetReferenceImageGeometryParameterFromVolumeNode(ct)
        for i,name in enumerate(labels):
            ident=node.GetSegmentation().AddEmptySegment(name,name)
            mask=np.zeros_like(values,dtype=np.uint8)
            mask.flat[i]=1
            slicer.util.updateSegmentBinaryLabelmapFromArray(mask,node,ident,ct)
        return node
    total=make(['brain','vertebrae_C1'])
    before=slicer.util.arrayFromSegmentBinaryLabelmap(total,'brain',ct).copy()
    def predict(slicer_arg, volume, task, labels, *args, **kwargs):
        return make(labels)
    with patch.object(bone,'run_total_task',side_effect=predict):
        bone.create_bone_from_totalsegmentator(slicer,ct,values,total,lambda *args:None,None,
            lambda name,*args,**kwargs:name)
    assert total.GetScene() is slicer.mrmlScene
    assert total.GetSegmentation().GetNumberOfSegments()==2
    np.testing.assert_array_equal(before,slicer.util.arrayFromSegmentBinaryLabelmap(total,'brain',ct))
    # General Tissues can now be assembled after actual Bone extraction.
    tissues=make([])
    ident=tissues.GetSegmentation().AddEmptySegment('Brain','Brain')
    slicer.util.updateSegmentBinaryLabelmapFromArray(before,tissues,ident,ct)
    slicer.mrmlScene.RemoveNode(total)
    assert slicer.util.arrayFromSegmentBinaryLabelmap(tissues,ident,ct).sum()==1
    print('BONE_THEN_TISSUE_SOURCE_LIFETIME_PASSED',flush=True)
    slicer.app.exit(0)
except BaseException:
    traceback.print_exc()
    slicer.app.exit(1)
