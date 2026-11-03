"""Body-mask operations used by the outer-body pipeline stage."""

import numpy as np
from scipy import ndimage as ndi
import base64
import zlib


def create_fixed_voxel_skin_shell(solid_body_mask, layers=1, ijk_to_ras=None, cut_plane_ras_y=None):
    """External voxel layers, excluding enclosed cavities and a manual cut cap."""
    if not isinstance(layers, (int, np.integer)) or isinstance(layers, bool) or layers < 1:
        raise ValueError("Skin layer count must be a positive integer.")
    envelope = ndi.binary_fill_holes(fill_axial_holes(solid_body_mask))
    shell = ndi.binary_dilation(
        envelope, structure=ndi.generate_binary_structure(3, 3), iterations=int(layers)
    ) & ~envelope
    if cut_plane_ras_y is not None and np.isfinite(cut_plane_ras_y):
        if ijk_to_ras is None:
            raise ValueError("The reference affine is required to exclude the posterior cut face.")
        ii = np.arange(shell.shape[2], dtype=np.float64)[None, :]
        jj = np.arange(shell.shape[1], dtype=np.float64)[:, None]
        for k in range(shell.shape[0]):
            ras_y = (ijk_to_ras.GetElement(1, 0) * ii + ijk_to_ras.GetElement(1, 1) * jj
                     + ijk_to_ras.GetElement(1, 2) * k + ijk_to_ras.GetElement(1, 3))
            shell[k] &= ras_y >= float(cut_plane_ras_y) - 1e-4
    return shell


def create_outer_skin_shell(solid_body_mask, spacing_xyz, thickness_mm):
    """Dilate outward in physical millimeters, without consuming body voxels."""
    spacing_kji = np.asarray(spacing_xyz[::-1], dtype=np.float64)
    if spacing_kji.shape != (3,) or not np.all(np.isfinite(spacing_kji)) or np.any(spacing_kji <= 0):
        raise ValueError("Skin shell requires three positive finite voxel spacings.")
    if not np.isfinite(thickness_mm) or thickness_mm <= 0:
        raise ValueError("Skin shell thickness must be positive and finite.")
    extent = np.ceil(thickness_mm / spacing_kji).astype(int)
    k, j, i = np.ogrid[-extent[0]:extent[0] + 1, -extent[1]:extent[1] + 1, -extent[2]:extent[2] + 1]
    kernel = ((k * spacing_kji[0]) ** 2 + (j * spacing_kji[1]) ** 2
              + (i * spacing_kji[2]) ** 2 <= thickness_mm ** 2)
    return ndi.binary_dilation(solid_body_mask, structure=kernel, border_value=0) & ~solid_body_mask


def pack_body_envelope(mask):
    """Store the exact tissue envelope compactly for safe scene resumption."""
    return base64.b64encode(zlib.compress(np.packbits(mask, axis=None).tobytes())).decode("ascii")


def unpack_body_envelope(encoded, shape):
    """Restore an envelope, bounding decompression to the reference geometry."""
    if not encoded:
        raise RuntimeError("The saved outward skin has no reference body envelope; start a fresh result.")
    voxel_count = int(np.prod(shape))
    byte_count = (voxel_count + 7) // 8
    try:
        decoder = zlib.decompressobj()
        packed = decoder.decompress(base64.b64decode(encoded, validate=True), byte_count + 1)
        if len(packed) != byte_count or not decoder.eof or decoder.unused_data:
            raise ValueError("Saved envelope size differs from the reference grid")
        return np.unpackbits(np.frombuffer(packed, dtype=np.uint8), count=voxel_count).reshape(shape).astype(bool)
    except (ValueError, zlib.error) as exc:
        raise RuntimeError("Cannot restore the saved body envelope: %s" % exc) from exc


def create_manual_outer_body(ct, ijk_to_ras, hu_min, cut_depth_mm):
    """Create the thresholded, posterior-cut outer body used by the manual mode."""
    candidate = ct > hu_min
    body_mask, cut_plane_ras_y = posterior_cut_body(
        candidate, ijk_to_ras, cut_depth_mm
    )
    body_mask, component_count = largest_island(body_mask)
    if component_count == 0:
        raise RuntimeError("No body island remains after the posterior cut.")
    removed_mask = candidate & ~body_mask
    return body_mask, removed_mask, cut_plane_ras_y


def create_totalsegmentator_outer_body(
    slicer, volume, array_shape, update_progress, quality,
    higher_order_resampling=False,
):
    """Create an outer-body mask from TotalSegmentator's CT body task."""
    print(
        "TotalSegmentator body task input/reference volume: %s (%s)."
        % (volume.GetName(), volume.GetID())
    )
    update_progress("Creating the outer body with TotalSegmentator...")
    try:
        slicer.util.selectModule("TotalSegmentator")
        widget = slicer.modules.totalsegmentator.widgetRepresentation().self()
    except Exception as exc:
        raise RuntimeError(
            "TotalSegmentator is not available. Install and load its Slicer "
            "extension, then rerun. Details: %s" % exc
        )

    temp_name = slicer.mrmlScene.GenerateUniqueName("SolidBody_TotSeg_temp")

    temp_segmentation = slicer.mrmlScene.AddNewNodeByClass(
        "vtkMRMLSegmentationNode", temp_name
    )
    temp_segmentation.CreateDefaultDisplayNodes()
    temp_segmentation.SetReferenceImageGeometryParameterFromVolumeNode(volume)
    temp_segmentation.SetAttribute("SolidBody.TemporaryOwner", "TotalSegmentator body task")
    try:
        widget.ui.inputVolumeSelector.setCurrentNode(volume)
        task_index = widget.ui.taskComboBox.findData("body")
        if task_index < 0:
            raise RuntimeError(
                "This TotalSegmentator version does not provide the CT body task."
            )
        widget.ui.taskComboBox.setCurrentIndex(task_index)
        widget.ui.fastRadioButton.checked = quality == "fast"
        widget.ui.fasterRadioButton.checked = quality == "faster"
        widget.ui.higherOrderResamplingCheckBox.checked = higher_order_resampling
        widget.ui.outputSegmentationSelector.setCurrentNode(temp_segmentation)
        slicer.app.processEvents()
        widget.onApplyButton()
        slicer.app.processEvents()

        segmentation = temp_segmentation.GetSegmentation()
        trunk_ids = []
        extremity_ids = []
        whole_body_ids = []
        available_names = []
        for index in range(segmentation.GetNumberOfSegments()):
            segment_id = segmentation.GetNthSegmentID(index)
            name = segmentation.GetSegment(segment_id).GetName()
            available_names.append(name)
            key = name.strip().lower().replace(" ", "_")
            if key == "body_trunc":
                trunk_ids.append(segment_id)
            elif key in ("extremity", "extremities", "body_extremities"):
                extremity_ids.append(segment_id)
            elif key in ("body", "body_mask"):
                whole_body_ids.append(segment_id)

        if not trunk_ids and not whole_body_ids:
            raise RuntimeError(
                "TotalSegmentator returned no body_trunc/body segment. Returned: %s"
                % ", ".join(available_names)
            )

        body_mask = np.zeros(array_shape, dtype=bool)
        selected_ids = trunk_ids + extremity_ids
        if not trunk_ids:
            selected_ids = whole_body_ids
        for segment_id in selected_ids:
            segment_mask = slicer.util.arrayFromSegmentBinaryLabelmap(
                temp_segmentation, segment_id, volume
            )
            if segment_mask is not None:
                if segment_mask.shape != array_shape:
                    raise RuntimeError(
                        "TotalSegmentator body label geometry does not match the CT."
                    )
                body_mask |= segment_mask.astype(bool)

        if not np.any(body_mask):
            raise RuntimeError("The TotalSegmentator body mask is empty.")
        return body_mask
    finally:
        slicer.mrmlScene.RemoveNode(temp_segmentation)


def posterior_cut_body(candidate, ijk_to_ras, cut_depth_mm):
    """Cut the posterior slab from a threshold mask using the RAS Y axis."""
    if not np.any(candidate):
        raise RuntimeError(
            "No voxels exceed the threshold. Check that the selected volume is the CT."
        )

    posterior_y_min = np.inf
    for k in range(candidate.shape[0]):
        j_indices, i_indices = np.nonzero(candidate[k])
        if i_indices.size:
            ras_y = (
                ijk_to_ras.GetElement(1, 0) * i_indices
                + ijk_to_ras.GetElement(1, 1) * j_indices
                + ijk_to_ras.GetElement(1, 2) * k
                + ijk_to_ras.GetElement(1, 3)
            )
            posterior_y_min = min(posterior_y_min, float(ras_y.min()))

    cut_plane_ras_y = posterior_y_min + float(cut_depth_mm)
    body_mask = candidate.copy()
    i_grid = np.arange(candidate.shape[2], dtype=np.float32)[None, :]
    j_grid = np.arange(candidate.shape[1], dtype=np.float32)[:, None]
    for k in range(candidate.shape[0]):
        ras_y = (
            ijk_to_ras.GetElement(1, 0) * i_grid
            + ijk_to_ras.GetElement(1, 1) * j_grid
            + ijk_to_ras.GetElement(1, 2) * k
            + ijk_to_ras.GetElement(1, 3)
        )
        body_mask[k] &= ras_y >= cut_plane_ras_y

    if not np.any(body_mask):
        raise RuntimeError(
            "The posterior cut removed the whole threshold mask. Lower "
            "POSTERIOR_CUT_DEPTH_MM and rerun."
        )
    return body_mask, cut_plane_ras_y


def largest_island(mask):
    """Return a boolean mask containing only the largest connected island."""
    labels, component_count = ndi.label(mask)
    if component_count == 0:
        return np.zeros(mask.shape, dtype=bool), 0
    sizes = np.bincount(labels.ravel())
    sizes[0] = 0
    return labels == int(np.argmax(sizes)), component_count


def fill_axial_holes(mask):
    """Fill holes independently on each axial slice."""
    filled = np.empty(mask.shape, dtype=bool)
    for slice_index in range(mask.shape[0]):
        filled[slice_index] = ndi.binary_fill_holes(mask[slice_index])
    return filled
