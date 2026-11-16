"""Small synthetic comparison; does not load or modify patient data."""
from pathlib import Path
import sys
import time
import json
import traceback
import numpy as np
import slicer
import vtk
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    slicer.util.mainWindow().hide()
    from solidbody_pipeline.body import fill_auto_v2_body, largest_auto_v2_island
    ct = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode", "CPUProfileSynthetic")
    k, j, i = np.ogrid[:64, :128, :128]
    mask = ((k - 32) / 25) ** 2 + ((j - 64) / 42) ** 2 + ((i - 64) / 42) ** 2 < 1
    values = np.where(mask, 0, -1000).astype(np.int16)
    slicer.util.updateVolumeFromArray(ct, values)
    ct.SetSpacing(1.1, 1.1, 2.5)
    editor = slicer.modules.segmenteditor.widgetRepresentation().self().editor
    results = []
    masks = []
    for early_surface in (False, True):
        node = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode")
        node.CreateDefaultDisplayNodes()
        node.SetReferenceImageGeometryParameterFromVolumeNode(ct)
        ident = node.GetSegmentation().AddEmptySegment("Body", "Body")
        slicer.util.updateSegmentBinaryLabelmapFromArray(mask.astype(np.uint8), node, ident, ct)
        editor.setSegmentationNode(node)
        editor.setSourceVolumeNode(ct)
        editor.setCurrentSegmentID(ident)
        params = editor.mrmlSegmentEditorNode()
        params.SetOverwriteMode(slicer.vtkMRMLSegmentEditorNode.OverwriteNone)
        params.SetMaskMode(slicer.vtkMRMLSegmentationNode.EditAllowedEverywhere)
        params.SetMasterVolumeIntensityMask(False)
        timings = {}
        def timed(name, callback):
            start = time.perf_counter()
            value = callback()
            timings[name] = round(time.perf_counter() - start, 4)
            return value
        if early_surface:
            timed("initial_surface", node.CreateClosedSurfaceRepresentation)
        def effect(name, settings):
            editor.setActiveEffectByName(name)
            e = editor.activeEffect()
            for key, value in settings.items():
                e.setParameter(key, value)
            e.self().onApply()
            editor.setActiveEffectByName(None)
        timed("opening", lambda: effect("Smoothing", {"SmoothingMethod": "MORPHOLOGICAL_OPENING", "KernelSizeMm": 3, "ApplyToAllVisibleSegments": 0}))
        def fill():
            prepared = fill_auto_v2_body(slicer.util.arrayFromSegmentBinaryLabelmap(node, ident, ct).astype(bool))
            slicer.util.updateSegmentBinaryLabelmapFromArray(prepared.astype(np.uint8), node, ident, ct)
        timed("fill_before_joint", fill)
        timed("joint_smoothing", lambda: effect("Smoothing", {"SmoothingMethod": "JOINT_TAUBIN", "JointTaubinSmoothingFactor": 0.5}))
        timed("fill_after_joint", fill)
        timed("hollow", lambda: effect("Hollow", {"ShellMode": "INSIDE_SURFACE", "ShellThicknessMm": 3, "ApplyToAllVisibleSegments": 0}))
        node.GetSegmentation().SetConversionParameter("Smoothing factor", "0.6")
        timed("final_surface", node.CreateClosedSurfaceRepresentation)
        masks.append(slicer.util.arrayFromSegmentBinaryLabelmap(node, ident, ct).copy())
        results.append({"early_surface": early_surface, "seconds": timings, "total_seconds": round(sum(timings.values()), 4)})
        editor.setSegmentationNode(None)
        display = node.GetDisplayNode()
        slicer.mrmlScene.RemoveNode(node)
        slicer.mrmlScene.RemoveNode(display)
    print("CPU_PROFILE " + json.dumps({"shape_kji": list(mask.shape), "vtk_smp_backend": vtk.vtkSMPTools.GetBackend(), "vtk_estimated_threads": vtk.vtkSMPTools.GetEstimatedNumberOfThreads(), "runs": results, "binary_masks_equal": bool(np.array_equal(*masks))}), flush=True)
    slicer.app.exit(0)
except BaseException:
    traceback.print_exc()
    slicer.app.exit(1)
