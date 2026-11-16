"""Slicer-specific helpers shared by pipeline stages."""

import math
import time

import numpy as np
from scipy import ndimage
import vtk


CT_INTERPOLATED_VOLUMES = {
    "CT_Interpolated_1mm": {
        "spacing": (1.0, 1.0, 1.0),
        "provenance": "linear-1mm-v2",
    },
    "CT_Interpolated_0_5mm": {
        "spacing": (0.5, 0.5, 0.5),
        "provenance": "linear-0.5mm-v1",
    },
}
CT_INTERPOLATION_PROVENANCE = "CTInterpolation.Pipeline"
CT_INTERPOLATION_SOURCE_ID = "CTInterpolation.SourceVolumeID"
CT_VALIDATION_SAMPLE_LIMIT = 750000
CT_VALIDATION_SLAB_DEPTH = 4
CT_HU_PERCENTILES = (1, 5, 25, 50, 75, 95, 99)


def get_active_ct(slicer):
    """Use the Red slice background volume, or the only loaded scalar volume."""
    try:
        node = (
            slicer.app.layoutManager()
            .sliceWidget("Red")
            .sliceLogic()
            .GetBackgroundLayer()
            .GetVolumeNode()
        )
        if node is not None:
            return node
    except Exception:
        pass

    volumes = slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode")
    if len(volumes) == 1:
        return volumes[0]
    if not volumes:
        raise RuntimeError("Load the CT first, then run this script.")
    raise RuntimeError(
        "Several volumes are loaded. Set the CT as the Red slice background and rerun."
    )


def get_required_interpolated_ct(slicer):
    """Prefer the exact 1-mm output, then the validated legacy 0.5-mm output."""
    volumes = slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode")
    for name in CT_INTERPOLATED_VOLUMES:
        matches = [node for node in volumes if node.GetName() == name]
        if len(matches) > 1:
            raise RuntimeError(
                "Multiple scalar volumes are named %s. Resolve the duplicate "
                "node names before running segmentation." % name
            )
        if matches:
            return matches[0]
    raise RuntimeError(
        "Neither CT_Interpolated_1mm nor CT_Interpolated_0_5mm was found. "
        "Run the CT enhancement pipeline first."
    )


def get_pipeline_ct(slicer, target="original"):
    """Select an explicit reference grid, never silently use another resolution.

    '2.5' is an alias for the original acquisition, not 2.5-mm isotropic
    interpolation. Its acquired spacing is preserved on every axis.
    """
    if target not in ("original", "2.5", "1", "0.5"):
        raise ValueError("target must be 'original', '2.5', '1', or '0.5'.")
    volumes = slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode")
    if target in ("1", "0.5"):
        name = "CT_Interpolated_1mm" if target == "1" else "CT_Interpolated_0_5mm"
        matches = [node for node in volumes if node.GetName() == name]
        if len(matches) != 1:
            raise RuntimeError(
                "Expected exactly one %s; found %d. Create it with /ct-enhancement?target=%s or resolve duplicate names."
                % (name, len(matches), target)
            )
        return matches[0]

    def is_original(node):
        return (node is not None
                and node.IsA("vtkMRMLScalarVolumeNode")
                and not node.GetAttribute(CT_INTERPOLATION_PROVENANCE)
                and node.GetName() not in CT_INTERPOLATED_VOLUMES)

    try:
        active = get_active_ct(slicer)
    except RuntimeError:
        active = None
    if is_original(active):
        return active
    if active is not None:
        source_id = active.GetAttribute(CT_INTERPOLATION_SOURCE_ID)
        source = slicer.mrmlScene.GetNodeByID(source_id) if source_id else None
        if is_original(source):
            return source
    originals = [node for node in volumes if is_original(node)]
    if len(originals) == 1:
        return originals[0]
    raise RuntimeError(
        "Cannot uniquely identify the original CT. Set the original CT as the Red slice background and rerun with target=original (or target=2.5)."
    )


def validate_original_ct(slicer, volume):
    """Validate native CT data without casting or changing its acquisition grid."""
    if volume.GetTransformNodeID():
        raise RuntimeError("The original CT has a parent transform; harden/resolve it before segmentation.")
    image_data = volume.GetImageData()
    if image_data is None or image_data.GetPointData().GetScalars() is None:
        raise RuntimeError("The original CT has no scalar image data.")
    array = slicer.util.arrayFromVolume(volume)
    dimensions = tuple(image_data.GetDimensions())
    if array.ndim != 3 or tuple(array.shape) != tuple(reversed(dimensions)):
        raise RuntimeError("The original CT must be a scalar 3D image matching its geometry.")
    matrix = _volume_ijk_to_ras(volume)
    spacing = np.linalg.norm(matrix[:3, :3], axis=0)
    if not np.all(np.isfinite(matrix)) or np.any(~np.isfinite(spacing)) or np.any(spacing <= 0):
        raise RuntimeError("The original CT has invalid geometry.")
    direction = matrix[:3, :3] / spacing[np.newaxis, :]
    if not np.allclose(direction.T @ direction, np.eye(3), atol=1e-5):
        raise RuntimeError("The original CT orientation is not orthonormal.")
    modality = volume.GetAttribute("DICOM.Modality")
    if modality and modality.upper() != "CT":
        raise RuntimeError("The original volume is marked as %s, not CT." % modality)
    stats = _streaming_intensity_statistics(array, summary_only=True, progress=getattr(getattr(slicer, "app", None), "processEvents", None))
    if stats["nan_count"] or stats["infinite_count"]:
        raise RuntimeError("The original CT contains non-finite intensity values.")
    low, high = stats["minimum"], stats["maximum"]
    if low < -4096.0 or high > 100000.0 or low >= -200.0 or high <= 100.0 or high - low < 500.0:
        raise RuntimeError("The original intensity range is not plausible CT HU for this workflow: %.3f..%.3f." % (low, high))
    print("Validated native CT: %s (%s); dimensions=%s; spacing XYZ=%s mm; dtype=%s. No input resampling."
          % (volume.GetName(), volume.GetID(), dimensions, tuple(spacing), array.dtype))
    return array


def _volume_ijk_to_ras(volume):
    matrix = vtk.vtkMatrix4x4()
    volume.GetIJKToRASMatrix(matrix)
    return np.array(
        [
            [matrix.GetElement(row, column) for column in range(4)]
            for row in range(4)
        ],
        dtype=np.float64,
    )


def _volume_support_corners(matrix, dimensions):
    return np.asarray(
        [
            (matrix @ np.array((i, j, k, 1.0), dtype=np.float64))[:3]
            for i in (-0.5, dimensions[0] - 0.5)
            for j in (-0.5, dimensions[1] - 0.5)
            for k in (-0.5, dimensions[2] - 0.5)
        ],
        dtype=np.float64,
    )


def _streaming_intensity_statistics(array, summary_only=False, progress=None):
    if array.size == 0:
        raise RuntimeError("The selected CT contains no voxel data.")
    if array.dtype.kind not in "fiu":
        raise RuntimeError(
            "The selected CT has a non-numeric scalar type: %s." % array.dtype
        )

    if summary_only:
        # Native CT validation consumes only range and finite-value checks.
        # Do not compute unused percentiles, mean/std or Float64 voxel copies.
        low, high = float("inf"), float("-inf")
        nan_count = infinite_count = 0
        for z_start in range(0, array.shape[0], CT_VALIDATION_SLAB_DEPTH):
            slab = array[z_start:z_start + CT_VALIDATION_SLAB_DEPTH]
            if array.dtype.kind == "f":
                nan_count += int(np.count_nonzero(np.isnan(slab)))
                infinite_count += int(np.count_nonzero(np.isinf(slab)))
                finite = slab[np.isfinite(slab)]
            else:
                finite = slab
            if finite.size:
                low = min(low, float(finite.min()))
                high = max(high, float(finite.max()))
            if progress is not None:
                progress()
        return {"minimum": low, "maximum": high,
                "nan_count": nan_count, "infinite_count": infinite_count}

    sample_stride = max(
        1, int(math.ceil((array.size / float(CT_VALIDATION_SAMPLE_LIMIT)) ** (1.0 / 3.0)))
    )
    sample = np.asarray(array[::sample_stride, ::sample_stride, ::sample_stride]).reshape(-1)
    sample = sample[np.isfinite(sample)]
    if sample.size == 0:
        raise RuntimeError("The selected CT has no finite intensity samples.")
    percentiles = np.percentile(sample, CT_HU_PERCENTILES)

    total = 0.0
    total_squared = 0.0
    finite_count = 0
    nan_count = 0
    infinite_count = 0
    minimum = float("inf")
    maximum = float("-inf")
    minimum_count = 0
    maximum_count = 0
    for z_start in range(0, array.shape[0], CT_VALIDATION_SLAB_DEPTH):
        slab = array[z_start:z_start + CT_VALIDATION_SLAB_DEPTH]
        nan_count += int(np.count_nonzero(np.isnan(slab)))
        infinite_count += int(np.count_nonzero(np.isinf(slab)))
        finite_mask = np.isfinite(slab)
        finite = slab[finite_mask].astype(np.float64, copy=False)
        if finite.size == 0:
            continue
        slab_min = float(finite.min())
        slab_max = float(finite.max())
        minimum_count += int(np.count_nonzero(finite == minimum)) if slab_min == minimum else 0
        maximum_count += int(np.count_nonzero(finite == maximum)) if slab_max == maximum else 0
        if slab_min < minimum:
            minimum = slab_min
            minimum_count = int(np.count_nonzero(finite == minimum))
        if slab_max > maximum:
            maximum = slab_max
            maximum_count = int(np.count_nonzero(finite == maximum))
        total += float(finite.sum(dtype=np.float64))
        total_squared += float(np.square(finite).sum(dtype=np.float64))
        finite_count += int(finite.size)

    if finite_count == 0:
        raise RuntimeError("The selected CT contains no finite voxel values.")
    mean = total / finite_count
    variance = max(0.0, total_squared / finite_count - mean * mean)
    return {
        "minimum": minimum,
        "maximum": maximum,
        "mean": mean,
        "standard_deviation": math.sqrt(variance),
        "percentiles": {
            percentile: float(value)
            for percentile, value in zip(CT_HU_PERCENTILES, percentiles)
        },
        "nan_count": nan_count,
        "infinite_count": infinite_count,
        "minimum_count": minimum_count,
        "maximum_count": maximum_count,
        "finite_count": finite_count,
    }


def _sample_corresponding_hu(source_array, output_array, source_matrix, output_matrix):
    source_dimensions = (
        source_array.shape[2],
        source_array.shape[1],
        source_array.shape[0],
    )
    source_ijk = np.asarray(
        [
            (i, j, k)
            for i in (
                0.2 * (source_dimensions[0] - 1),
                0.5 * (source_dimensions[0] - 1),
                0.8 * (source_dimensions[0] - 1),
            )
            for j in (
                0.2 * (source_dimensions[1] - 1),
                0.5 * (source_dimensions[1] - 1),
                0.8 * (source_dimensions[1] - 1),
            )
            for k in (
                0.2 * (source_dimensions[2] - 1),
                0.5 * (source_dimensions[2] - 1),
                0.8 * (source_dimensions[2] - 1),
            )
        ],
        dtype=np.float64,
    )
    homogeneous_ijk = np.column_stack(
        (source_ijk, np.ones(source_ijk.shape[0], dtype=np.float64))
    )
    ras = (source_matrix @ homogeneous_ijk.T).T[:, :3]
    source_samples = ndimage.map_coordinates(
        source_array,
        np.vstack((source_ijk[:, 2], source_ijk[:, 1], source_ijk[:, 0])),
        order=1,
        mode="nearest",
        prefilter=False,
        output=np.float64,
    )
    output_ijk = (
        np.linalg.inv(output_matrix)
        @ np.column_stack((ras, np.ones(ras.shape[0], dtype=np.float64))).T
    ).T[:, :3]
    output_samples = ndimage.map_coordinates(
        output_array,
        np.vstack((output_ijk[:, 2], output_ijk[:, 1], output_ijk[:, 0])),
        order=1,
        mode="nearest",
        prefilter=False,
        output=np.float64,
    )
    return ras, source_samples, output_samples


def synchronize_output_ct_display(
    source_volume, output_volume, lock_window_level=False
):
    """Match the output display to the current source display without changing source."""
    source_display = source_volume.GetDisplayNode()
    output_display = output_volume.GetDisplayNode()
    if source_display is None or output_display is None:
        raise RuntimeError(
            "The source or interpolated CT has no display node; display "
            "settings cannot be validated."
        )
    color_node_id = source_display.GetColorNodeID()
    if color_node_id:
        output_display.SetAndObserveColorNodeID(color_node_id)
    else:
        source_lut = source_display.GetLookupTable()
        output_lut = output_display.GetLookupTable()
        if source_lut is None or output_lut is None:
            raise RuntimeError("Could not synchronize the CT grayscale lookup table.")
        output_lut.DeepCopy(source_lut)
        output_display.Modified()
    window = float(source_display.GetWindow())
    level = float(source_display.GetLevel())
    auto_window_level = bool(source_display.GetAutoWindowLevel())
    output_auto_window_level = (
        False if lock_window_level else auto_window_level
    )
    output_display.SetAutoWindowLevel(False)
    output_display.SetWindow(window)
    output_display.SetLevel(level)
    output_display.SetAutoWindowLevel(output_auto_window_level)
    if (
        output_display.GetColorNodeID() != color_node_id
        or float(output_display.GetWindow()) != window
        or float(output_display.GetLevel()) != level
        or bool(output_display.GetAutoWindowLevel()) != output_auto_window_level
    ):
        raise RuntimeError(
            "The interpolated CT display does not match the original CT."
        )
    print(
        "Display comparison settings: window=%g, level=%g, color node=%r, "
        "auto-window-level=%s."
        % (window, level, color_node_id, auto_window_level)
    )
    if lock_window_level and auto_window_level:
        print(
            "The output auto-window-level mode is disabled to keep its "
            "window/level identical to the original CT for comparison."
        )


def validate_interpolated_ct(slicer, volume):
    """Validate a supported interpolated CT geometry and HU data."""
    volume_name = volume.GetName()
    volume_config = CT_INTERPOLATED_VOLUMES.get(volume_name)
    if volume_config is None:
        raise RuntimeError(
            "Segmentation input must be named CT_Interpolated_1mm or "
            "CT_Interpolated_0_5mm."
        )
    expected_spacing = np.asarray(volume_config["spacing"], dtype=np.float64)
    expected_provenance = volume_config["provenance"]
    if volume.GetTransformNodeID():
        raise RuntimeError(
            "The selected interpolated CT has a parent transform; refusing to "
            "segment unvalidated transformed geometry."
        )
    image_data = volume.GetImageData()
    if image_data is None or image_data.GetPointData().GetScalars() is None:
        raise RuntimeError("%s has no scalar image data." % volume_name)

    output_array = slicer.util.arrayFromVolume(volume)
    output_dimensions = tuple(image_data.GetDimensions())
    if tuple(output_array.shape) != tuple(reversed(output_dimensions)):
        raise RuntimeError(
            "The interpolated CT array shape does not match its image dimensions."
        )
    if output_array.dtype != np.dtype(np.float32):
        raise RuntimeError(
            "%s must retain Float32 intensity data; observed %s."
            % (volume_name, output_array.dtype)
        )
    output_matrix = _volume_ijk_to_ras(volume)
    output_spacing = np.linalg.norm(output_matrix[:3, :3], axis=0)
    if (
        not np.all(np.isfinite(output_matrix))
        or np.any(~np.isfinite(output_spacing))
        or np.any(output_spacing <= 0)
    ):
        raise RuntimeError("The interpolated CT has invalid IJK-to-RAS geometry.")
    output_direction = output_matrix[:3, :3] / output_spacing[np.newaxis, :]
    if not np.allclose(output_spacing, expected_spacing, atol=1e-4):
        raise RuntimeError(
            "%s spacing must be %s mm; observed %s."
            % (volume_name, tuple(expected_spacing), tuple(output_spacing))
        )
    if not np.allclose(output_direction.T @ output_direction, np.eye(3), atol=1e-5):
        raise RuntimeError("The interpolated CT orientation is not orthonormal.")

    if volume.GetAttribute(CT_INTERPOLATION_PROVENANCE) != expected_provenance:
        raise RuntimeError(
            "%s does not have the expected interpolation provenance; "
            "refusing to use an unverified volume." % volume_name
        )
    source_id = volume.GetAttribute(CT_INTERPOLATION_SOURCE_ID)
    source_volume = slicer.mrmlScene.GetNodeByID(source_id) if source_id else None
    if (
        source_volume is None
        or not source_volume.IsA("vtkMRMLScalarVolumeNode")
        or source_volume is volume
    ):
        raise RuntimeError(
            "The original CT referenced by %s is not available; physical "
            "alignment cannot be verified." % volume_name
        )
    if source_volume.GetAttribute(CT_INTERPOLATION_PROVENANCE):
        raise RuntimeError(
            "The interpolated CT references another interpolated volume instead of "
            "the original CT; refusing to chain resampling geometries."
        )
    if source_volume.GetTransformNodeID():
        raise RuntimeError(
            "The referenced original CT has a parent transform; alignment "
            "cannot be verified safely."
        )
    source_image_data = source_volume.GetImageData()
    if source_image_data is None or source_image_data.GetPointData().GetScalars() is None:
        raise RuntimeError("The referenced original CT has no scalar image data.")
    source_array = slicer.util.arrayFromVolume(source_volume)
    source_dimensions = tuple(source_image_data.GetDimensions())
    if tuple(source_array.shape) != tuple(reversed(source_dimensions)):
        raise RuntimeError("The original CT array shape disagrees with its geometry.")
    source_matrix = _volume_ijk_to_ras(source_volume)
    source_spacing = np.linalg.norm(source_matrix[:3, :3], axis=0)
    if (
        not np.all(np.isfinite(source_matrix))
        or np.any(~np.isfinite(source_spacing))
        or np.any(source_spacing <= 0)
    ):
        raise RuntimeError("The referenced original CT has invalid geometry.")
    source_direction = source_matrix[:3, :3] / source_spacing[np.newaxis, :]
    if not np.allclose(source_direction, output_direction, atol=1e-5):
        raise RuntimeError(
            "The interpolated CT orientation does not match its referenced "
            "original CT."
        )

    target_spacing = float(expected_spacing[0])
    expected_dimensions = tuple(
        max(
            1,
            int(
                math.ceil(
                    source_dimensions[axis] * source_spacing[axis] / target_spacing - 1e-10
                )
            ),
        )
        for axis in range(3)
    )
    if output_dimensions != expected_dimensions:
        raise RuntimeError(
            "%s dimensions %s do not match the source-derived dimensions %s."
            % (volume_name, output_dimensions, expected_dimensions)
        )
    expected_origin = source_matrix[:3, 3] + source_direction @ (
        expected_spacing - source_spacing
    ) / 2.0
    if not np.allclose(output_matrix[:3, 3], expected_origin, atol=1e-4):
        raise RuntimeError(
            "The interpolated CT origin does not match its source-derived physical grid."
        )

    source_corners = _volume_support_corners(source_matrix, source_dimensions)
    inverse_output = np.linalg.inv(output_matrix)
    output_corner_ijk = (
        inverse_output
        @ np.column_stack(
            (source_corners, np.ones(source_corners.shape[0], dtype=np.float64))
        ).T
    ).T[:, :3]
    for axis in range(3):
        if np.any(output_corner_ijk[:, axis] < -0.5 - 1e-4) or np.any(
            output_corner_ijk[:, axis] > output_dimensions[axis] - 0.5 + 1e-4
        ):
            raise RuntimeError(
                "The interpolated CT does not cover the original CT's physical bounds."
            )

    output_stats = _streaming_intensity_statistics(output_array)
    source_stats = _streaming_intensity_statistics(source_array)
    if output_stats["nan_count"] or output_stats["infinite_count"]:
        raise RuntimeError(
            "%s contains %d NaN and %d infinite values."
            % (volume_name, output_stats["nan_count"], output_stats["infinite_count"])
        )
    if source_stats["nan_count"] or source_stats["infinite_count"]:
        raise RuntimeError(
            "The referenced original CT contains non-finite scalar values."
        )
    hu_minimum, hu_maximum = source_stats["minimum"], source_stats["maximum"]
    modality = source_volume.GetAttribute("DICOM.Modality")
    if modality and modality.upper() != "CT":
        raise RuntimeError(
            "The referenced source volume is marked as modality %s, not CT."
            % modality
        )
    if (
        hu_minimum < -4096.0
        or hu_maximum > 100000.0
        or hu_minimum >= -200.0
        or hu_maximum <= 100.0
        or hu_maximum - hu_minimum < 500.0
    ):
        raise RuntimeError(
            "The source intensity range is not plausible for this head-and-neck "
            "CT HU workflow (observed %.3f..%.3f)."
            % (hu_minimum, hu_maximum)
        )
    hu_tolerance = max(0.01, abs(hu_maximum - hu_minimum) * 1e-6)
    if (
        output_stats["minimum"] < hu_minimum - hu_tolerance
        or output_stats["maximum"] > hu_maximum + hu_tolerance
    ):
        raise RuntimeError(
            "Interpolated CT values fall outside the original CT HU range "
            "(source %.3f..%.3f; output %.3f..%.3f); possible scaling or "
            "clipping detected."
            % (
                hu_minimum,
                hu_maximum,
                output_stats["minimum"],
                output_stats["maximum"],
            )
        )
    percentile_differences = {
        percentile: abs(
            output_stats["percentiles"][percentile]
            - source_stats["percentiles"][percentile]
        )
        for percentile in CT_HU_PERCENTILES
    }
    if max(percentile_differences.values()) > 250.0:
        raise RuntimeError(
            "The interpolated CT percentile distribution differs excessively "
            "from the original HU distribution: %s."
            % percentile_differences
        )

    ras_samples, source_hu, output_hu = _sample_corresponding_hu(
        source_array, output_array, source_matrix, output_matrix
    )
    if not np.all(np.isfinite(source_hu)) or not np.all(np.isfinite(output_hu)):
        raise RuntimeError("Representative physical-coordinate HU samples are non-finite.")
    sample_errors = np.abs(
        output_hu.astype(np.float64) - source_hu.astype(np.float64)
    )
    if float(sample_errors.mean()) > 150.0 or float(sample_errors.max()) > 500.0:
        raise RuntimeError(
            "Representative HU samples at corresponding physical RAS "
            "locations differ excessively (mean absolute difference %.1f HU, "
            "maximum %.1f HU)."
            % (float(sample_errors.mean()), float(sample_errors.max()))
        )

    synchronize_output_ct_display(source_volume, volume)
    print("Selected input volume: %s (%s)" % (volume.GetName(), volume.GetID()))
    print("Dimensions IJK: %s" % (output_dimensions,))
    print("Spacing XYZ (mm): %s" % (tuple(output_spacing),))
    print("Origin RAS (mm): %s" % (tuple(output_matrix[:3, 3]),))
    print("IJK-to-RAS orientation:\n%s" % output_matrix)
    print(
        "HU statistics (exact min/max/mean/std; sampled percentiles): "
        "min=%.3f max=%.3f mean=%.3f std=%.3f; percentiles=%s; "
        "NaN=%d Inf=%d; voxels at min=%d max=%d."
        % (
            output_stats["minimum"],
            output_stats["maximum"],
            output_stats["mean"],
            output_stats["standard_deviation"],
            output_stats["percentiles"],
            output_stats["nan_count"],
            output_stats["infinite_count"],
            output_stats["minimum_count"],
            output_stats["maximum_count"],
        )
    )
    print(
        "Source CT HU statistics: min=%.3f max=%.3f mean=%.3f std=%.3f; "
        "sampled percentiles=%s."
        % (
            source_stats["minimum"],
            source_stats["maximum"],
            source_stats["mean"],
            source_stats["standard_deviation"],
            source_stats["percentiles"],
        )
    )
    print("Physical RAS HU comparison (source -> %s output):" % volume_name)
    for coordinate, source_value, output_value in zip(
        ras_samples, source_hu, output_hu
    ):
        print(
            "  RAS=(%.2f, %.2f, %.2f) mm: %.2f -> %.2f HU (delta %.2f)"
            % (
                coordinate[0],
                coordinate[1],
                coordinate[2],
                source_value,
                output_value,
                output_value - source_value,
            )
        )
    print(
        "Validation result: PASS (%g-mm geometry, physical coverage/alignment, "
        "finite HU values, source-range consistency, and RAS samples)."
        % target_spacing
    )
    print("Reference volume for every segmentation result: %s (%s)." % (
        volume.GetName(), volume.GetID()
    ))
    return output_array


def apply_segment_editor_effect(slicer, update_progress, effect_name, parameters):
    """Apply one configured Segment Editor effect to the active editor."""
    editor = slicer.modules.segmenteditor.widgetRepresentation().self().editor
    operation = parameters.get("SmoothingMethod", parameters.get("Operation", effect_name))
    update_progress("Applying %s: %s..." % (effect_name, operation.replace("_", " ").lower()))
    editor.setActiveEffectByName(effect_name)
    effect = editor.activeEffect()
    if effect is None:
        raise RuntimeError("Could not activate Segment Editor effect: " + effect_name)
    for parameter_name, parameter_value in parameters.items():
        effect.setParameter(parameter_name, parameter_value)
    slicer.app.processEvents()
    getattr(update_progress, "check_cancelled", lambda: None)()
    started = time.monotonic()
    effect.self().onApply()
    print("Gen3DModel effect: %s/%s took %.3f s" % (effect_name, operation, time.monotonic() - started), flush=True)
    slicer.app.processEvents()
    getattr(update_progress, "check_cancelled", lambda: None)()
