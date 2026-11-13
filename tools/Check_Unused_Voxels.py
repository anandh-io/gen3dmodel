"""Run in Slicer's Python console to audit the current SolidBody segmentation.

The saved body envelope defines the target independently of the segment union,
so gaps are detectable. Source segmentation masks are never edited.
"""

import base64
import zlib
import numpy as np


SEGMENTATION_NAME = None  # Set an exact node name if several results are loaded.
SHOW_PROBLEM_OVERLAY = True  # Separate diagnostic segmentation, only if needed.
SKIN_THICKNESS_MM = 3.0  # Explicit fallback for older scenes; match the run's skin thickness.
EXCLUDED_SEGMENTS = {"Support", "RemovedBed_support", "Unused voxels", "Overlapping voxels"}


def audit_masks(domain, labelled_masks):
    used = np.zeros(domain.shape, dtype=bool)
    overlap = np.zeros(domain.shape, dtype=bool)
    per_class = {}
    for name, array in labelled_masks:
        mask = np.asarray(array, dtype=bool)
        if mask.shape != domain.shape:
            raise RuntimeError("Reference geometry mismatch for %s." % name)
        if name in per_class:
            raise RuntimeError("Duplicate class name: %s" % name)
        per_class[name] = int(np.count_nonzero(mask & domain))
        overlap |= used & mask
        used |= mask
    unused = domain & ~used
    overlapping = domain & overlap
    return unused, overlapping, {
        "target_voxels": int(np.count_nonzero(domain)),
        "unused_voxels": int(np.count_nonzero(unused)),
        "overlapping_voxels": int(np.count_nonzero(overlapping)),
        "assigned_outside_voxels": int(np.count_nonzero(used & ~domain)),
        "class_voxels_inside_target": per_class,
    }


def check_unused_voxels(segmentation_name=SEGMENTATION_NAME, show_overlay=SHOW_PROBLEM_OVERLAY):
    import slicer
    import vtk

    candidates = [node for node in slicer.util.getNodesByClass("vtkMRMLSegmentationNode")
                  if node.GetAttribute("SolidBody.SolidEnvelope")]
    if segmentation_name:
        candidates = [node for node in candidates if node.GetName() == segmentation_name]
    else:
        try:
            editor = slicer.modules.segmenteditor.widgetRepresentation().self().editor
            active = editor.segmentationNode()
            if active in candidates:
                candidates = [active]
        except Exception:
            pass
    if len(candidates) != 1:
        names = [node.GetName() for node in candidates]
        raise RuntimeError("Select one SolidBody result in Segment Editor, or set SEGMENTATION_NAME to its exact name. Candidates: %s. The result must contain a saved SolidBody envelope." % names)
    node = candidates[0]
    volume = slicer.mrmlScene.GetNodeByID(node.GetAttribute("SolidBody.InputVolumeID"))
    if volume is None or volume.GetImageData() is None:
        raise RuntimeError("The result's original reference CT must be loaded.")
    if node.GetTransformNodeID() or volume.GetTransformNodeID():
        raise RuntimeError("Resolve parent transforms before checking the saved envelope.")
    shape = tuple(reversed(volume.GetImageData().GetDimensions()))
    if node.GetAttribute("SolidBody.EnvelopeShape") != repr(shape):
        raise RuntimeError("Saved envelope dimensions do not match the reference CT.")
    count = int(np.prod(shape))
    decoder = zlib.decompressobj()
    packed = decoder.decompress(base64.b64decode(node.GetAttribute("SolidBody.SolidEnvelope"), validate=True), (count + 7) // 8 + 1)
    if len(packed) != (count + 7) // 8 or not decoder.eof or decoder.unused_data:
        raise RuntimeError("The saved reference envelope is invalid.")
    interior = np.unpackbits(np.frombuffer(packed, dtype=np.uint8), count=count).reshape(shape).astype(bool)
    segmentation = node.GetSegmentation()
    body_id = segmentation.GetSegmentIdBySegmentName("Body")
    if not body_id:
        raise RuntimeError("The Body skin segment is missing.")
    # Independently rebuild the intended outward shell rather than trusting a
    # potentially edited/incomplete Body mask to define the audit target.
    if node.GetAttribute("SolidBody.SkinMode") == "voxels":
        saved_skin = node.GetAttribute("SolidBody.SkinEnvelope")
        if not saved_skin:
            raise RuntimeError("The voxel skin result has no saved skin reference.")
        skin_decoder = zlib.decompressobj()
        skin_bytes = skin_decoder.decompress(base64.b64decode(saved_skin, validate=True), (count + 7) // 8 + 1)
        if len(skin_bytes) != (count + 7) // 8 or not skin_decoder.eof or skin_decoder.unused_data:
            raise RuntimeError("The saved voxel skin reference is invalid.")
        skin = np.unpackbits(np.frombuffer(skin_bytes, dtype=np.uint8), count=count).reshape(shape).astype(bool)
        domain = interior | skin
        target_description = "saved body envelope plus %s-voxel external skin" % node.GetAttribute("SolidBody.SkinLayerVoxels")
    else:
        thickness_text = node.GetAttribute("SolidBody.SkinThicknessMm")
        if not thickness_text:
            thickness_text = str(SKIN_THICKNESS_MM)
            print("Older result: using configured SKIN_THICKNESS_MM=%s. This must match the thickness used for that run." % thickness_text)
        spacing = np.asarray(volume.GetSpacing()[::-1], dtype=float)
        thickness = float(thickness_text)
        if not np.isfinite(thickness) or thickness <= 0 or np.any(~np.isfinite(spacing)) or np.any(spacing <= 0):
            raise RuntimeError("Invalid skin thickness or CT spacing.")
        from scipy import ndimage as ndi
        extent = np.ceil(thickness / spacing).astype(int)
        k, j, i = np.ogrid[-extent[0]:extent[0] + 1, -extent[1]:extent[1] + 1, -extent[2]:extent[2] + 1]
        kernel = ((k * spacing[0]) ** 2 + (j * spacing[1]) ** 2 + (i * spacing[2]) ** 2 <= thickness ** 2)
        domain = ndi.binary_dilation(interior, structure=kernel, border_value=0)
        target_description = "saved body envelope plus %.3g-mm outward skin" % thickness

    def masks():
        for index in range(segmentation.GetNumberOfSegments()):
            segment_id = segmentation.GetNthSegmentID(index)
            name = segmentation.GetSegment(segment_id).GetName()
            if name in EXCLUDED_SEGMENTS:
                continue
            yield name, slicer.util.arrayFromSegmentBinaryLabelmap(node, segment_id, volume)
            slicer.app.processEvents()

    unused, overlapping, report = audit_masks(domain, masks())
    matrix = vtk.vtkMatrix4x4()
    volume.GetIJKToRASMatrix(matrix)
    linear = np.array([[matrix.GetElement(row, col) for col in range(3)] for row in range(3)])
    voxel_mm3 = abs(float(np.linalg.det(linear)))
    print("\nVoxel audit: %s | Reference CT: %s" % (node.GetName(), volume.GetName()))
    print("Target: %s." % target_description)
    print("Total target voxels: %d" % report["target_voxels"])
    for label, key in (("UNUSED", "unused_voxels"), ("OVERLAPPING", "overlapping_voxels"), ("ASSIGNED OUTSIDE TARGET", "assigned_outside_voxels")):
        print("%s: %d voxels (%.3f mL)" % (label, report[key], report[key] * voxel_mm3 / 1000.0))
    passed = not any(report[key] for key in ("unused_voxels", "overlapping_voxels", "assigned_outside_voxels"))
    print("RESULT: %s" % ("PASS - exactly one class per target voxel" if passed else "FAIL - review voxel counts/overlays"))
    if show_overlay and (unused.any() or overlapping.any()):
        overlay = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode", slicer.mrmlScene.GenerateUniqueName("VoxelAudit"))
        overlay.CreateDefaultDisplayNodes()
        overlay.SetReferenceImageGeometryParameterFromVolumeNode(volume)
        for name, mask, color in (("Unused voxels", unused, (1, 0, 1)), ("Overlapping voxels", overlapping, (1, 0, 0))):
            if mask.any():
                segment_id = overlay.GetSegmentation().AddEmptySegment(name, name, color)
                slicer.util.updateSegmentBinaryLabelmapFromArray(mask.astype(np.uint8), overlay, segment_id, volume)
        overlay.GetDisplayNode().SetOpacity2DFill(0.8)
        print("Diagnostic overlay: %s (magenta=unused; red=overlap). Source masks unchanged." % overlay.GetName())
    return report


if __name__ == "__main__":
    VOXEL_AUDIT_REPORT = check_unused_voxels()
