"""Body-mask operations used by the outer-body pipeline stage."""

import numpy as np
from scipy import ndimage as ndi
import base64
import zlib


def build_external_body_envelope(mask, spacing_xyz, close_radius_mm, update=None):
    """Seal narrow entrances before filling, so skin does not follow airways.

    Work in all three planes: axial hole filling alone leaves passages open
    through the nose/mouth. Union with each input slice preserves the existing
    body/back boundary. Padding prevents closing from eroding image edges.
    """
    spacing = np.asarray(spacing_xyz[::-1], dtype=float)
    if spacing.shape != (3,) or np.any(~np.isfinite(spacing)) or np.any(spacing <= 0):
        raise ValueError("External envelope requires positive finite spacing.")
    if not np.isfinite(close_radius_mm) or close_radius_mm < 0:
        raise ValueError("External envelope closing radius must be nonnegative and finite.")
    envelope = np.asarray(mask, dtype=bool).copy()
    for axis, title in ((2, "sagittal"), (1, "coronal"), (0, "axial")):
        plane_spacing = np.delete(spacing, axis)
        extent = np.ceil(close_radius_mm / plane_spacing).astype(int)
        padding = tuple((int(n) + 1, int(n) + 1) for n in extent)
        slices = np.moveaxis(envelope, axis, 0)
        for index, plane in enumerate(slices):
            if not plane.any():
                continue
            padded = np.pad(plane, padding)
            # Physical-radius closing with plane-sized distance buffers; avoid
            # large 3D kernels or whole-volume float distance maps at 0.5 mm.
            dilated = ndi.distance_transform_edt(~padded, sampling=plane_spacing) <= close_radius_mm
            closed = ndi.distance_transform_edt(dilated, sampling=plane_spacing) > close_radius_mm
            closed |= padded
            filled = ndi.binary_fill_holes(closed)
            slices[index] = filled[
                padding[0][0]:padding[0][0] + plane.shape[0],
                padding[1][0]:padding[1][0] + plane.shape[1],
            ]
            if update and (index % 20 == 0 or index == len(slices) - 1):
                update("Sealing external body envelope: %s slice %d/%d..." % (title, index + 1, len(slices)))
    return ndi.binary_fill_holes(envelope)


def create_fixed_voxel_skin_shell(solid_body_mask, layers=1):
    """Closed external voxel layers around the retained body, excluding cavities."""
    if not isinstance(layers, (int, np.integer)) or isinstance(layers, bool) or layers < 1:
        raise ValueError("Skin layer count must be a positive integer.")
    envelope = ndi.binary_fill_holes(fill_axial_holes(solid_body_mask))
    shell = ndi.binary_dilation(
        envelope, structure=ndi.generate_binary_structure(3, 3), iterations=int(layers)
    ) & ~envelope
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
        getattr(update_progress, "check_cancelled", lambda: None)()
        widget.onApplyButton()
        slicer.app.processEvents()
        getattr(update_progress, "check_cancelled", lambda: None)()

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


def fill_auto_v2_body(mask):
    """Fill enclosed acquired-slice cavities without morphological closing."""
    filled = largest_auto_v2_island(mask)
    for k in range(filled.shape[0]):
        filled[k] = ndi.binary_fill_holes(filled[k])
    filled = ndi.binary_fill_holes(filled)
    return largest_auto_v2_island(filled)


def carve_open_mouth_air(ct, body_mask, ijk_to_ras, max_hu=-150.0,
                         superior_length_mm=245.0, lateral_half_width_mm=100.0):
    """Carve CT-visible oral/nasal air out of the external body envelope.

    The mouth must remain an open cavity for bolus placement. This is limited
    to low-HU air in the superior head/neck region and a broad central
    left/right corridor. No morphology or connected-component cleanup is
    applied, so valid small cavity details are preserved.
    """
    body_mask = np.asarray(body_mask, dtype=bool)
    if body_mask.shape != ct.shape or not body_mask.any():
        return body_mask, 0
    body_k, body_j, body_i = np.nonzero(body_mask)
    linear = np.array([[ijk_to_ras.GetElement(row, col) for col in range(3)] for row in range(3)], dtype=float)
    offset = np.array([ijk_to_ras.GetElement(row, 3) for row in range(3)], dtype=float)
    xyz = linear @ np.vstack((body_i, body_j, body_k)) + offset[:, None]
    center_x = float(np.median(xyz[0]))
    superior_z = float(np.max(xyz[2]))
    cutoff_z = superior_z - max(0.0, float(superior_length_mm))
    low_hu = np.asarray(ct) <= float(max_hu)
    # Restrict the carve to the anterior oral level. Carving every superior
    # low-HU voxel would expose sinuses, nasal cavities, and the trachea in
    # the external skin; those remain internal Air outputs instead.
    mouth_top = superior_z - min(float(superior_length_mm), 190.0)
    mouth_bottom = superior_z - 40.0
    air = np.zeros_like(body_mask, dtype=bool)
    jj, ii = np.indices(body_mask.shape[1:], dtype=np.float32)
    for k in range(body_mask.shape[0]):
        x = linear[0, 0] * ii + linear[0, 1] * jj + linear[0, 2] * k + offset[0]
        z = linear[2, 0] * ii + linear[2, 1] * jj + linear[2, 2] * k + offset[2]
        air[k] = (body_mask[k] & low_hu[k] & (z >= max(cutoff_z, mouth_top))
                  & (z <= mouth_bottom)
                  & (np.abs(x - center_x) <= float(lateral_half_width_mm)))
    labels, count = ndi.label(air, structure=ndi.generate_binary_structure(3, 1))
    if not count:
        return body_mask, 0
    # Keep the largest oral-level air component. This avoids turning every
    # sinus/ear pocket into a second opening in the outer skin.
    sizes = np.bincount(labels.ravel())
    sizes[0] = 0
    selected = labels == int(np.argmax(sizes))
    carved = int(np.count_nonzero(selected))
    return body_mask & ~selected, carved


def cut_shell_opening(shell, opening_mask, radius_voxels=4):
    """Remove only the external shell voxels at the selected mouth opening."""
    if not np.any(opening_mask):
        return shell
    bridge = ndi.binary_dilation(
        np.asarray(opening_mask, dtype=bool),
        structure=np.ones((3, 3, 3), dtype=bool),
        iterations=max(1, int(radius_voxels)),
    )
    return np.asarray(shell, dtype=bool) & ~bridge


def largest_auto_v2_island(mask):
    """Retain diagonal connections in thin Auto-v2 shell masks."""
    labels, count = ndi.label(mask, structure=np.ones((3, 3, 3), dtype=np.uint8))
    if not count:
        raise RuntimeError("Auto-v2 produced an empty body or shell.")
    sizes = np.bincount(labels.ravel())
    sizes[0] = 0
    return labels == int(sizes.argmax())


def create_auto_v2_outer_body(ct, ijk_to_ras, hu_min, cut_depth_mm):
    """Keep the original posterior reference before filtering threshold islands."""
    candidate = ct > hu_min
    cut_mask, cut_plane = posterior_cut_body(candidate, ijk_to_ras, cut_depth_mm)
    body = largest_auto_v2_island(candidate) & cut_mask
    body = largest_auto_v2_island(body)
    return body, candidate & ~body, cut_plane
