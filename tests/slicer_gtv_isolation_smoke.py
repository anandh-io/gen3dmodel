from pathlib import Path
import sys
import traceback
import numpy as np
import vtk
import slicer
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    slicer.util.mainWindow().hide()
    from solidbody_pipeline.rtstruct import rtstruct_gtv_mask
    ct = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode", "GTVIsolationCT")
    slicer.util.updateVolumeFromArray(ct, np.zeros((24, 40, 40), dtype=np.int16))
    ct.SetSpacing(1, 1, 2.5)
    ct.SetOrigin(-20, -20, -30)
    source = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode", "RTSTRUCT isolation")
    source.SetAttribute("DICOM.Modality", "RTSTRUCT")
    source.SetReferenceImageGeometryParameterFromVolumeNode(ct)
    source.GetSegmentation().SetSourceRepresentationName("Closed surface")
    for index, name in enumerate(("GTV-T", "Unrelated1", "Unrelated2", "Unrelated3")):
        sphere = vtk.vtkSphereSource()
        sphere.SetCenter(index * 3, 0, 0)
        sphere.SetRadius(4)
        sphere.SetThetaResolution(24)
        sphere.SetPhiResolution(24)
        sphere.Update()
        segment = slicer.vtkSegment()
        segment.SetName(name)
        surface = vtk.vtkPolyData()
        surface.DeepCopy(sphere.GetOutput())
        segment.AddRepresentation("Closed surface", surface)
        source.GetSegmentation().AddSegment(segment, name)
    baseline = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode", "Baseline full RTSTRUCT")
    baseline.SetHideFromEditors(True)
    baseline.GetSegmentation().DeepCopy(source.GetSegmentation())
    before_mtime = source.GetSegmentation().GetMTime()
    actual, provenance = rtstruct_gtv_mask(slicer, ct)
    assert actual.any() and provenance["segment_id"] == "GTV-T"
    assert source.GetSegmentation().GetMTime() == before_mtime
    assert all(source.GetSegmentation().GetSegment(name).GetRepresentation("Binary labelmap") is None for name in ("GTV-T", "Unrelated1", "Unrelated2", "Unrelated3"))
    expected = slicer.util.arrayFromSegmentBinaryLabelmap(baseline, "GTV-T", ct).astype(bool)
    np.testing.assert_array_equal(actual, expected)
    converted = [baseline.GetSegmentation().GetNthSegment(i).GetName() for i in range(4) if baseline.GetSegmentation().GetNthSegment(i).GetRepresentation("Binary labelmap") is not None]
    print("OLD_EXPORT_CONVERTED_SEGMENTS", converted, flush=True)
    assert len(converted) == 4, converted
    assert not [node for node in slicer.util.getNodesByClass("vtkMRMLSegmentationNode") if node.GetName() == "Gen3DModel temporary GTV conversion"]
    # Verify already-binary inputs also preserve exact output.
    source.GetSegmentation().DeepCopy(baseline.GetSegmentation())
    actual_binary, _ = rtstruct_gtv_mask(slicer, ct)
    np.testing.assert_array_equal(actual_binary, expected)
    # Actual RTSTRUCT-style planar contours, including non-default conversion settings.
    source.GetSegmentation().RemoveAllSegments()
    source.GetSegmentation().SetSourceRepresentationName("Planar contour")
    for index, name in enumerate(("GTV-T", "UnrelatedPlanar")):
        points = vtk.vtkPoints()
        lines = vtk.vtkCellArray()
        for z in (-5, 0, 5):
            ids = []
            for angle in np.linspace(0, 2 * np.pi, 33)[:-1]:
                ids.append(points.InsertNextPoint(4 * np.cos(angle) + index * 8, 4 * np.sin(angle), z))
            lines.InsertNextCell(len(ids) + 1)
            for ident in ids + ids[:1]:
                lines.InsertCellPoint(ident)
        contours = vtk.vtkPolyData()
        contours.SetPoints(points)
        contours.SetLines(lines)
        segment = slicer.vtkSegment()
        segment.SetName(name)
        segment.AddRepresentation("Planar contour", contours)
        source.GetSegmentation().AddSegment(segment, name)
    source.GetSegmentation().SetConversionParameter("Oversampling factor", "2")
    baseline.GetSegmentation().DeepCopy(source.GetSegmentation())
    before_mtime = source.GetSegmentation().GetMTime()
    actual_planar, _ = rtstruct_gtv_mask(slicer, ct)
    expected_planar = slicer.util.arrayFromSegmentBinaryLabelmap(baseline, "GTV-T", ct).astype(bool)
    np.testing.assert_array_equal(actual_planar, expected_planar)
    assert source.GetSegmentation().GetMTime() == before_mtime
    assert source.GetSegmentation().GetSegment("UnrelatedPlanar").GetRepresentation("Binary labelmap") is None
    print("PLANAR_RTSTRUCT_CONVERSION_MASK_EQUIVALENCE_PASSED", flush=True)
    print("GTV_SINGLE_SEGMENT_CONVERSION_MASK_EQUIVALENCE_SOURCE_UNCHANGED_PASSED", flush=True)
    slicer.app.exit(0)
except BaseException:
    traceback.print_exc()
    slicer.app.exit(1)
