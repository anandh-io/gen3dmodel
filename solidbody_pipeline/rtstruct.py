"""Resolve a linked RTSTRUCT tumor contour without changing the source node."""
import re


def _tumor_rank(name):
    normalized = re.sub(r"[\s_-]+", "", name).upper()
    return 0 if normalized == "GTVT" else 1 if normalized == "GTV" else None


def find_rtstruct_gtv(slicer, volume):
    """Prefer GTV_T/GTV-T over GTV, only on a linked RTSTRUCT for this CT."""
    if volume is None:
        return None
    ids = {volume.GetID()}
    original_id = volume.GetAttribute("CTInterpolation.SourceVolumeID")
    if original_id:
        ids.add(original_id)
    ct_nodes = [slicer.mrmlScene.GetNodeByID(ident) for ident in ids]
    ct_uids = set()
    for ct in ct_nodes:
        if ct is not None:
            ct_uids.update((ct.GetAttribute("DICOM.instanceUIDs") or "").split())
    hierarchy = slicer.vtkMRMLSubjectHierarchyNode.GetSubjectHierarchyNode(slicer.mrmlScene)
    candidates = []
    for node in slicer.util.getNodesByClass("vtkMRMLSegmentationNode"):
        if node.GetAttribute("SolidBody.InputVolumeID") or node.GetHideFromEditors():
            continue
        item = hierarchy.GetItemByDataNode(node) if hierarchy else 0
        modality = node.GetAttribute("DICOM.Modality") or (hierarchy.GetItemAttribute(item, "DICOM.Modality") if item else "")
        if modality != "RTSTRUCT" and "RTSTRUCT" not in node.GetName().upper():
            continue
        reference = node.GetNodeReference("referenceImageGeometryRef")
        linked = reference is not None and reference.GetID() in ids
        if reference is None and item and ct_uids:
            referenced = hierarchy.GetItemAttribute(item, slicer.vtkMRMLSubjectHierarchyConstants.GetDICOMReferencedInstanceUIDsAttributeName())
            linked = bool(ct_uids & set(re.split(r"[\s\\]+", referenced or "")))
        if not linked:
            continue
        segments = node.GetSegmentation()
        for index in range(segments.GetNumberOfSegments()):
            segment_id = segments.GetNthSegmentID(index)
            name = segments.GetSegment(segment_id).GetName()
            rank = _tumor_rank(name)
            if rank is not None:
                candidates.append((rank, node, segment_id, name))
    if not candidates:
        return None
    preferred = min(candidate[0] for candidate in candidates)
    matches = [candidate for candidate in candidates if candidate[0] == preferred]
    if len(matches) != 1:
        raise ValueError("Multiple linked RTSTRUCT tumor contours match this CT. Keep one unambiguous GTV_T or GTV source before running.")
    _, node, segment_id, name = matches[0]
    return node, segment_id, name


def rtstruct_gtv_mask(slicer, volume):
    import numpy as np
    source = find_rtstruct_gtv(slicer, volume)
    if source is None:
        raise ValueError("No linked RTSTRUCT GTV_T or GTV contour is available for the selected CT.")
    node, segment_id, name = source
    if node.GetParentTransformNode() is not None or volume.GetParentTransformNode() is not None:
        raise ValueError("Harden RTSTRUCT and CT transforms before importing GTV.")
    mask = slicer.util.arrayFromSegmentBinaryLabelmap(node, segment_id, volume).astype(bool)
    if not np.any(mask):
        raise ValueError("The selected RTSTRUCT tumor contour is empty on this CT grid.")
    return mask, {"node_id": node.GetID(), "segment_id": segment_id, "name": name}
