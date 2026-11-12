"""Diagnose temporary prediction lifetime without touching patient data."""
import slicer
import numpy as np
ct = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode")
slicer.util.updateVolumeFromArray(ct, np.zeros((4, 4, 4), dtype=np.int16))
node = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode")
node.SetReferenceImageGeometryParameterFromVolumeNode(ct)
segment_id = node.GetSegmentation().AddEmptySegment("brain", "brain")
slicer.util.updateSegmentBinaryLabelmapFromArray(np.ones((4,4,4), dtype=np.uint8), node, segment_id, ct)
segments = node.GetSegmentation()
print("PREDICTION_BEFORE_REMOVAL", segments.GetNumberOfSegments(), flush=True)
slicer.mrmlScene.RemoveNode(node)
print("PREDICTION_AFTER_REMOVAL", segments.GetNumberOfSegments(), flush=True)
try:
    mask = slicer.util.arrayFromSegmentBinaryLabelmap(node, segment_id, ct)
    print("PREDICTION_READ_AFTER_REMOVAL", int(mask.sum()), flush=True)
except Exception as error:
    print("PREDICTION_READ_ERROR", str(error), flush=True)
slicer.app.exit(0)
