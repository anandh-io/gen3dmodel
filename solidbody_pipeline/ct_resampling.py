"""Geometry-preserving CT interpolation and side-by-side Slicer display."""

import hashlib

import numpy as np
import slicer
import vtk
from scipy import ndimage

from .slicer_support import get_active_ct, synchronize_output_ct_display


OUTPUT_VOLUME_NAME = "CT_Interpolated_1mm"
TARGET_SPACING_XYZ_MM = (1.0, 1.0, 1.0)
PROVENANCE_VALUE = "linear-1mm-v2"
LAYOUT_ID = slicer.vtkMRMLLayoutNode.SlicerLayoutUserView
LAYOUT_ATTRIBUTE = "CTInterpolation.SideBySideLayout"
LAYOUT_XML = """<layout type="horizontal">
  <item>
    <view class="vtkMRMLSliceNode" singletontag="CTInterpolationOriginal">
      <property name="orientation" action="default">Axial</property>
      <property name="viewlabel" action="default">Original CT</property>
      <property name="viewcolor" action="default">0.6 0.5 0.5</property>
    </view>
  </item>
  <item>
    <view class="vtkMRMLSliceNode" singletontag="CTInterpolationOutput">
      <property name="orientation" action="default">Axial</property>
      <property name="viewlabel" action="default">Interpolated CT</property>
      <property name="viewcolor" action="default">0.5 0.6 0.5</property>
    </view>
  </item>
</layout>"""
PROVENANCE_ATTRIBUTE = "CTInterpolation.Pipeline"
SOURCE_ID_ATTRIBUTE = "CTInterpolation.SourceVolumeID"


def _matrix_to_array(matrix):
    return np.array(
        [
            [matrix.GetElement(row, column) for column in range(4)]
            for row in range(4)
        ],
        dtype=np.float64,
    )


def _array_digest(array):
    contiguous = np.ascontiguousarray(array)
    digest = hashlib.sha256()
    digest.update(str(contiguous.dtype).encode("ascii"))
    digest.update(repr(contiguous.shape).encode("ascii"))
    digest.update(memoryview(contiguous).cast("B"))
    return digest.hexdigest()


def _volume_snapshot(volume):
    image_data = volume.GetImageData()
    if image_data is None:
        raise RuntimeError("The selected CT volume has no image data.")
    ijk_to_ras = vtk.vtkMatrix4x4()
    volume.GetIJKToRASMatrix(ijk_to_ras)
    array = slicer.util.arrayFromVolume(volume)
    return {
        "array_digest": _array_digest(array),
        "dimensions": tuple(image_data.GetDimensions()),
        "scalar_type": image_data.GetScalarType(),
        "ijk_to_ras": tuple(
            tuple(float(value) for value in row)
            for row in _matrix_to_array(ijk_to_ras)
        ),
    }


def _segmentation_snapshot(segmentation_node):
    segmentation = segmentation_node.GetSegmentation()
    entries = []
    for index in range(segmentation.GetNumberOfSegments()):
        segment_id = segmentation.GetNthSegmentID(index)
        segment = segmentation.GetSegment(segment_id)
        labelmap = slicer.util.arrayFromSegmentBinaryLabelmap(
            segmentation_node, segment_id
        )
        if labelmap is None:
            raise RuntimeError(
                "Could not snapshot the binary labelmap for segment '%s'."
                % segment.GetName()
            )
        entries.append(
            (
                segment_id,
                segment.GetName(),
                tuple(segment.GetColor()),
                _array_digest(labelmap),
            )
        )
    reference_geometry = None
    if hasattr(segmentation_node, "GetReferenceImageGeometryParameter"):
        reference_geometry = segmentation_node.GetReferenceImageGeometryParameter()
    elif hasattr(segmentation, "GetReferenceImageGeometryParameter"):
        reference_geometry = segmentation.GetReferenceImageGeometryParameter()
    return reference_geometry, tuple(entries)


def _find_existing_output():
    matches = [
        node
        for node in slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode")
        if node.GetName() == OUTPUT_VOLUME_NAME
    ]
    name_conflicts = [
        node
        for node in slicer.util.getNodesByClass("vtkMRMLSegmentationNode")
        if node.GetName() == OUTPUT_VOLUME_NAME
    ]
    if name_conflicts:
        raise RuntimeError(
            "A segmentation node already uses the output name '%s'; it was "
            "left unchanged." % OUTPUT_VOLUME_NAME
        )
    if len(matches) > 1:
        raise RuntimeError(
            "More than one scalar volume is named '%s'; rename or remove the "
            "ambiguous nodes before running this script." % OUTPUT_VOLUME_NAME
        )
    return matches[0] if matches else None


def _select_original_ct():
    volume = get_active_ct(slicer)
    if not volume.GetAttribute(PROVENANCE_ATTRIBUTE):
        return volume

    source_id = volume.GetAttribute(SOURCE_ID_ATTRIBUTE)
    source_volume = slicer.mrmlScene.GetNodeByID(source_id) if source_id else None
    if (
        source_volume is not None
        and source_volume.IsA("vtkMRMLScalarVolumeNode")
        and not source_volume.GetAttribute(PROVENANCE_ATTRIBUTE)
    ):
        print(
            "The active volume %r is an interpolation output; using its "
            "referenced original CT %r instead."
            % (volume.GetName(), source_volume.GetName())
        )
        return source_volume
    raise RuntimeError(
        "The active volume is an interpolation output, and its original CT "
        "cannot be identified. Select the original CT and rerun."
    )


def _validate_output_ownership(output_volume, source_volume):
    if output_volume is source_volume:
        raise RuntimeError(
            "The selected original CT already uses the output node name '%s'."
            % OUTPUT_VOLUME_NAME
        )
    if output_volume is None:
        return
    if output_volume.GetAttribute(PROVENANCE_ATTRIBUTE) not in (
        "linear-v1",
        PROVENANCE_VALUE,
    ):
        image_data = output_volume.GetImageData()
        is_empty_placeholder = (
            (image_data is None or image_data.GetNumberOfPoints() == 0)
            and not output_volume.GetStorageNodeID()
            and not output_volume.GetTransformNodeID()
        )
        if is_empty_placeholder:
            print(
                "Reusing the empty, unlinked '%s' placeholder left by an "
                "incomplete interpolation run." % OUTPUT_VOLUME_NAME
            )
            return
        raise RuntimeError(
            "A volume named '%s' already exists but was not created by this "
            "interpolation pipeline. It was left unchanged."
            % OUTPUT_VOLUME_NAME
        )
    if output_volume.GetAttribute(SOURCE_ID_ATTRIBUTE) != source_volume.GetID():
        raise RuntimeError(
            "'%s' was created from a different source volume. It was left "
            "unchanged." % OUTPUT_VOLUME_NAME
        )


def _make_output_geometry(source_volume):
    source_matrix_vtk = vtk.vtkMatrix4x4()
    source_volume.GetIJKToRASMatrix(source_matrix_vtk)
    source_matrix = _matrix_to_array(source_matrix_vtk)
    source_spacing = np.linalg.norm(source_matrix[:3, :3], axis=0)
    if np.any(~np.isfinite(source_spacing)) or np.any(source_spacing <= 0):
        raise RuntimeError("The CT has invalid voxel spacing.")

    direction = source_matrix[:3, :3] / source_spacing[np.newaxis, :]
    if not np.all(np.isfinite(source_matrix)) or not np.allclose(
        direction.T @ direction, np.eye(3), atol=1e-5
    ):
        raise RuntimeError(
            "The original CT has invalid or non-orthonormal IJK-to-RAS "
            "geometry; refusing to resample."
        )
    dimensions = source_volume.GetImageData().GetDimensions()
    output_dimensions = []
    for axis, (size, old_spacing, requested_spacing) in enumerate(
        zip(dimensions, source_spacing, TARGET_SPACING_XYZ_MM)
    ):
        if size < 1:
            raise RuntimeError("The CT has an invalid dimension on axis %d." % axis)
        output_dimensions.append(
            max(
                1,
                int(
                    np.ceil(
                        size * old_spacing / requested_spacing - 1e-10
                    )
                )
            )
        )

    output_matrix = np.eye(4, dtype=np.float64)
    output_matrix[:3, :3] = (
        direction * np.asarray(TARGET_SPACING_XYZ_MM)[np.newaxis, :]
    )
    center_shift_ijk = (
        np.asarray(TARGET_SPACING_XYZ_MM, dtype=np.float64) - source_spacing
    ) / 2.0
    output_matrix[:3, 3] = (
        source_matrix[:3, 3] + direction @ center_shift_ijk
    )
    return source_matrix, output_matrix, dimensions, tuple(output_dimensions)


def _resample_linear(source_array, source_matrix, output_matrix, output_dimensions):
    """Resample one output slice at a time to limit temporary coordinate memory."""
    inverse_source_matrix = np.linalg.inv(source_matrix)
    output_i, output_j = np.meshgrid(
        np.arange(output_dimensions[0], dtype=np.float64),
        np.arange(output_dimensions[1], dtype=np.float64),
        indexing="xy",
    )
    output_array = np.empty(
        (output_dimensions[2], output_dimensions[1], output_dimensions[0]),
        dtype=np.float32,
    )

    for output_k in range(output_dimensions[2]):
        ras_x = (
            output_matrix[0, 0] * output_i
            + output_matrix[0, 1] * output_j
            + output_matrix[0, 2] * output_k
            + output_matrix[0, 3]
        )
        ras_y = (
            output_matrix[1, 0] * output_i
            + output_matrix[1, 1] * output_j
            + output_matrix[1, 2] * output_k
            + output_matrix[1, 3]
        )
        ras_z = (
            output_matrix[2, 0] * output_i
            + output_matrix[2, 1] * output_j
            + output_matrix[2, 2] * output_k
            + output_matrix[2, 3]
        )
        source_i = (
            inverse_source_matrix[0, 0] * ras_x
            + inverse_source_matrix[0, 1] * ras_y
            + inverse_source_matrix[0, 2] * ras_z
            + inverse_source_matrix[0, 3]
        )
        source_j = (
            inverse_source_matrix[1, 0] * ras_x
            + inverse_source_matrix[1, 1] * ras_y
            + inverse_source_matrix[1, 2] * ras_z
            + inverse_source_matrix[1, 3]
        )
        source_k = (
            inverse_source_matrix[2, 0] * ras_x
            + inverse_source_matrix[2, 1] * ras_y
            + inverse_source_matrix[2, 2] * ras_z
            + inverse_source_matrix[2, 3]
        )
        coordinates_kji = np.stack((source_k, source_j, source_i))
        output_array[output_k] = ndimage.map_coordinates(
            source_array,
            coordinates_kji,
            order=1,
            mode="nearest",
            prefilter=False,
            output=np.float32,
        )
        if output_k % 8 == 0 or output_k == output_dimensions[2] - 1:
            print(
                "1-mm CT resampling: slice %d/%d (%.1f%%)."
                % (
                    output_k + 1,
                    output_dimensions[2],
                    100.0 * (output_k + 1) / output_dimensions[2],
                )
            )
            slicer.app.processEvents()
    return output_array


def _validate_geometry(
    source_matrix, output_matrix, source_dimensions, output_dimensions
):
    source_spacing = np.linalg.norm(source_matrix[:3, :3], axis=0)
    output_spacing = np.linalg.norm(output_matrix[:3, :3], axis=0)
    source_directions = source_matrix[:3, :3] / np.linalg.norm(
        source_matrix[:3, :3], axis=0
    )[np.newaxis, :]
    output_directions = output_matrix[:3, :3] / np.linalg.norm(
        output_matrix[:3, :3], axis=0
    )[np.newaxis, :]
    if not np.allclose(source_directions, output_directions, atol=1e-6):
        raise RuntimeError("The output orientation does not match the CT.")
    if not np.allclose(output_spacing, TARGET_SPACING_XYZ_MM, atol=1e-6):
        raise RuntimeError("The output spacing is not exactly 1 mm isotropic.")

    expected_origin = source_matrix[:3, 3] + source_directions @ (
        np.asarray(TARGET_SPACING_XYZ_MM, dtype=np.float64) - source_spacing
    ) / 2.0
    if not np.allclose(output_matrix[:3, 3], expected_origin, atol=1e-5):
        raise RuntimeError(
            "The output origin does not preserve the source voxel-support bounds."
        )

    expected_dimensions = tuple(
        max(
            1,
            int(
                np.ceil(
                    source_dimensions[axis]
                    * source_spacing[axis]
                    / TARGET_SPACING_XYZ_MM[axis]
                    - 1e-10
                )
            ),
        )
        for axis in range(3)
    )
    if tuple(output_dimensions) != expected_dimensions:
        raise RuntimeError(
            "Output dimensions %s do not match the physical-extent calculation %s."
            % (tuple(output_dimensions), expected_dimensions)
        )

    source_corners = []
    for i in (-0.5, source_dimensions[0] - 0.5):
        for j in (-0.5, source_dimensions[1] - 0.5):
            for k in (-0.5, source_dimensions[2] - 0.5):
                source_corners.append(source_matrix @ np.array((i, j, k, 1.0)))
    inverse_output = np.linalg.inv(output_matrix)
    for source_corner in source_corners:
        output_ijk = inverse_output @ source_corner
        if any(
            output_ijk[axis] < -0.5 - 1e-5
            or output_ijk[axis] > output_dimensions[axis] - 0.5 + 1e-5
            for axis in range(3)
        ):
            raise RuntimeError(
                "The output grid does not cover the original physical bounds."
            )


def _physical_bounds(matrix, dimensions):
    corners = np.asarray(
        [
            (matrix @ np.array((i, j, k, 1.0)))[:3]
            for i in (-0.5, dimensions[0] - 0.5)
            for j in (-0.5, dimensions[1] - 0.5)
            for k in (-0.5, dimensions[2] - 0.5)
        ],
        dtype=np.float64,
    )
    return corners.min(axis=0), corners.max(axis=0)


def _intensity_statistics(array):
    if array.size == 0:
        raise RuntimeError("Cannot calculate statistics for an empty CT array.")
    minimum = float("inf")
    maximum = float("-inf")
    total = 0.0
    voxel_count = 0
    for z_start in range(0, array.shape[0], 16):
        slab = array[z_start:z_start + 16]
        if not np.all(np.isfinite(slab)):
            raise RuntimeError("The CT array contains NaN or infinite intensity values.")
        minimum = min(minimum, float(np.min(slab)))
        maximum = max(maximum, float(np.max(slab)))
        total += float(np.sum(slab, dtype=np.float64))
        voxel_count += int(slab.size)
    return minimum, maximum, total / voxel_count


def _copy_display_settings(source_volume, output_volume):
    synchronize_output_ct_display(
        source_volume, output_volume, lock_window_level=True
    )


def _compare_corresponding_ras_samples(
    source_array, output_array, source_matrix, output_matrix, source_dimensions
):
    source_ijk = np.asarray(
        [
            (0.25 * (source_dimensions[0] - 1), 0.25 * (source_dimensions[1] - 1), 0.25 * (source_dimensions[2] - 1)),
            (0.50 * (source_dimensions[0] - 1), 0.50 * (source_dimensions[1] - 1), 0.50 * (source_dimensions[2] - 1)),
            (0.75 * (source_dimensions[0] - 1), 0.75 * (source_dimensions[1] - 1), 0.75 * (source_dimensions[2] - 1)),
        ],
        dtype=np.float64,
    )
    ras_points = (
        source_matrix
        @ np.column_stack(
            (source_ijk, np.ones(source_ijk.shape[0], dtype=np.float64))
        ).T
    ).T
    output_ijk = (
        np.linalg.inv(output_matrix) @ ras_points.T
    ).T[:, :3]
    round_trip_ras = (
        output_matrix
        @ np.column_stack(
            (output_ijk, np.ones(output_ijk.shape[0], dtype=np.float64))
        ).T
    ).T
    if not np.allclose(round_trip_ras, ras_points, atol=1e-5):
        raise RuntimeError(
            "Corresponding RAS sample coordinates do not round-trip through "
            "the output geometry."
        )

    source_values = ndimage.map_coordinates(
        source_array,
        np.vstack((source_ijk[:, 2], source_ijk[:, 1], source_ijk[:, 0])),
        order=1,
        mode="nearest",
        prefilter=False,
        output=np.float64,
    )
    output_values = ndimage.map_coordinates(
        output_array,
        np.vstack((output_ijk[:, 2], output_ijk[:, 1], output_ijk[:, 0])),
        order=1,
        mode="nearest",
        prefilter=False,
        output=np.float64,
    )
    print("Corresponding-location HU samples (same physical RAS coordinates):")
    for ras, source_value, output_value in zip(
        ras_points[:, :3], source_values, output_values
    ):
        print(
            "  RAS=(%.2f, %.2f, %.2f) mm: source=%.2f HU, output=%.2f HU, "
            "difference=%.2f HU"
            % (
                ras[0],
                ras[1],
                ras[2],
                source_value,
                output_value,
                output_value - source_value,
            )
        )


def _find_solidbody_segmentation():
    matches = [
        node
        for node in slicer.util.getNodesByClass("vtkMRMLSegmentationNode")
        if node.GetName() == "SolidBody"
    ]
    if len(matches) > 1:
        raise RuntimeError(
            "More than one segmentation node is named 'SolidBody'; resolve "
            "the ambiguity before running this script."
        )
    return matches[0] if matches else None


def _configure_comparison_views(source_volume, output_volume, segmentation_node):
    layout_node = slicer.mrmlScene.GetFirstNodeByClass("vtkMRMLLayoutNode")
    if layout_node is None:
        raise RuntimeError("Could not find the Slicer layout node.")
    if layout_node.GetAttribute(LAYOUT_ATTRIBUTE) != "1":
        layout_node.AddLayoutDescription(LAYOUT_ID, LAYOUT_XML)
        layout_node.SetAttribute(LAYOUT_ATTRIBUTE, "1")

    layout_manager = slicer.app.layoutManager()
    layout_manager.setLayout(LAYOUT_ID)
    original_widget = layout_manager.sliceWidget("CTInterpolationOriginal")
    output_widget = layout_manager.sliceWidget("CTInterpolationOutput")
    if original_widget is None or output_widget is None:
        raise RuntimeError("Could not create both CT comparison slice views.")

    source_center_ijk = np.append(
        (np.asarray(source_volume.GetImageData().GetDimensions()) - 1) / 2.0,
        1.0,
    )
    source_matrix_vtk = vtk.vtkMatrix4x4()
    source_volume.GetIJKToRASMatrix(source_matrix_vtk)
    source_center_ras = _matrix_to_array(source_matrix_vtk) @ source_center_ijk
    shared_axial_offset = float(source_center_ras[2])

    for widget, volume in (
        (original_widget, source_volume),
        (output_widget, output_volume),
    ):
        slice_node = widget.mrmlSliceNode()
        slice_node.SetOrientation("Axial")
        composite_node = widget.mrmlSliceCompositeNode()
        composite_node.SetBackgroundVolumeID(volume.GetID())
        composite_node.SetLinkedControl(True)
        widget.sliceLogic().FitSliceToAll()
        widget.sliceLogic().SetSliceOffset(shared_axial_offset)

    if segmentation_node is not None:
        display_node = segmentation_node.GetDisplayNode()
        if display_node is None:
            raise RuntimeError(
                "The SolidBody segmentation has no display node for overlay."
            )
        # Display-only change: segment labelmaps and geometry are not modified.
        display_node.SetVisibility2D(True)


def run_ct_interpolation():
    source_volume = _select_original_ct()
    if source_volume.GetTransformNodeID():
        raise RuntimeError(
            "The selected CT has a parent transform. This pipeline currently "
            "requires an untransformed volume to guarantee physical alignment."
        )

    output_volume = _find_existing_output()
    _validate_output_ownership(output_volume, source_volume)
    source_snapshot = _volume_snapshot(source_volume)
    segmentation_node = _find_solidbody_segmentation()
    segmentation_snapshot = (
        _segmentation_snapshot(segmentation_node)
        if segmentation_node is not None
        else None
    )

    source_array = slicer.util.arrayFromVolume(source_volume)
    source_matrix, output_matrix, source_dimensions, output_dimensions = (
        _make_output_geometry(source_volume)
    )
    if tuple(source_array.shape) != tuple(reversed(source_dimensions)):
        raise RuntimeError(
            "The CT array shape does not match its image geometry dimensions."
        )
    source_statistics = _intensity_statistics(source_array)
    _validate_geometry(
        source_matrix, output_matrix, source_dimensions, output_dimensions
    )
    print("CT interpolation source: %s (%s)" % (source_volume.GetName(), source_volume.GetID()))
    print("Original dimensions IJK: %s" % (tuple(source_dimensions),))
    print(
        "Original spacing XYZ (mm): %s"
        % (tuple(np.linalg.norm(source_matrix[:3, :3], axis=0)),)
    )
    print("Original IJK-to-RAS:\n%s" % source_matrix)
    source_bounds_min, source_bounds_max = _physical_bounds(
        source_matrix, source_dimensions
    )
    output_bounds_min, output_bounds_max = _physical_bounds(
        output_matrix, output_dimensions
    )
    print(
        "Original voxel-support RAS extent min/max: %s / %s"
        % (tuple(source_bounds_min), tuple(source_bounds_max))
    )
    print("Output dimensions IJK: %s" % (tuple(output_dimensions),))
    print("Requested output spacing XYZ (mm): %s" % (TARGET_SPACING_XYZ_MM,))
    print("Output IJK-to-RAS:\n%s" % output_matrix)
    print(
        "Output origin is offset by half the source/target voxel-width "
        "difference along each axis so the lower physical support bounds "
        "remain aligned; source locations are mapped through RAS."
    )
    print(
        "Output voxel-support RAS extent min/max: %s / %s"
        % (tuple(output_bounds_min), tuple(output_bounds_max))
    )
    print(
        "Original intensity range/mean: min=%.3f max=%.3f mean=%.3f HU."
        % source_statistics
    )
    print("Interpolation method: linear trilinear interpolation in physical RAS coordinates.")
    try:
        output_array = _resample_linear(
            source_array, source_matrix, output_matrix, output_dimensions
        )
    except MemoryError as exc:
        raise MemoryError(
            "Insufficient memory to create the 1-mm interpolated CT. "
            "The original CT was not modified."
        ) from exc

    output_statistics = _intensity_statistics(output_array)
    intensity_tolerance = max(
        0.01,
        abs(source_statistics[1] - source_statistics[0]) * 1e-6,
    )
    if (
        output_statistics[0] < source_statistics[0] - intensity_tolerance
        or output_statistics[1] > source_statistics[1] + intensity_tolerance
    ):
        raise RuntimeError(
            "Linear interpolation produced values outside the original CT "
            "intensity range; refusing to create the output."
        )
    _compare_corresponding_ras_samples(
        source_array,
        output_array,
        source_matrix,
        output_matrix,
        source_dimensions,
    )

    output_matrix_vtk = vtk.vtkMatrix4x4()
    for row in range(4):
        for column in range(4):
            output_matrix_vtk.SetElement(
                row, column, float(output_matrix[row, column])
            )

    if output_volume is None:
        output_volume = slicer.mrmlScene.AddNewNodeByClass(
            "vtkMRMLScalarVolumeNode", OUTPUT_VOLUME_NAME
        )
    if output_volume.GetDisplayNode() is None:
        output_volume.CreateDefaultDisplayNodes()
    output_volume.SetAttribute(PROVENANCE_ATTRIBUTE, PROVENANCE_VALUE)
    output_volume.SetAttribute(SOURCE_ID_ATTRIBUTE, source_volume.GetID())
    slicer.util.updateVolumeFromArray(output_volume, output_array)
    del output_array
    output_volume.SetIJKToRASMatrix(output_matrix_vtk)
    output_volume.SetName(OUTPUT_VOLUME_NAME)
    output_volume.SetAttribute(
        "CTInterpolation.TargetSpacingXYZmm",
        ",".join("%.6f" % value for value in TARGET_SPACING_XYZ_MM),
    )
    actual_output_matrix_vtk = vtk.vtkMatrix4x4()
    output_volume.GetIJKToRASMatrix(actual_output_matrix_vtk)
    actual_output_matrix = _matrix_to_array(actual_output_matrix_vtk)
    actual_dimensions = output_volume.GetImageData().GetDimensions()
    if tuple(actual_dimensions) != tuple(output_dimensions):
        raise RuntimeError("Slicer created an output with unexpected dimensions.")
    if output_volume.GetImageData().GetScalarType() != vtk.VTK_FLOAT:
        raise RuntimeError("The interpolated CT is not stored as Float32.")
    if not np.allclose(actual_output_matrix, output_matrix, atol=1e-5):
        raise RuntimeError("Slicer did not preserve the requested output geometry.")
    _validate_geometry(
        source_matrix,
        actual_output_matrix,
        source_dimensions,
        actual_dimensions,
    )

    _configure_comparison_views(
        source_volume, output_volume, segmentation_node
    )
    _copy_display_settings(source_volume, output_volume)

    if _volume_snapshot(source_volume) != source_snapshot:
        raise RuntimeError("The original CT changed during interpolation.")
    if (
        segmentation_node is not None
        and _segmentation_snapshot(segmentation_node) != segmentation_snapshot
    ):
        raise RuntimeError(
            "The SolidBody segmentation data changed during interpolation."
        )

    actual_spacing = np.linalg.norm(actual_output_matrix[:3, :3], axis=0)
    print("Created %s using linear interpolation." % OUTPUT_VOLUME_NAME)
    print("New dimensions IJK: %s" % (tuple(actual_dimensions),))
    print("New spacing XYZ (mm): %s" % (tuple(actual_spacing),))
    print("New origin RAS (mm): %s" % (tuple(actual_output_matrix[:3, 3]),))
    print(
        "New intensity range/mean: min=%.3f max=%.3f mean=%.3f HU."
        % output_statistics
    )
    print(
        "Output covers the original physical voxel-support bounds: PASS."
    )
    print(
        "Intensity values are finite and remain within source HU range: PASS."
    )
    print("Original CT voxel data and geometry verified unchanged.")
    if segmentation_node is None:
        print(
            "No segmentation node named 'SolidBody' was found; no overlay was "
            "configured."
        )
    else:
        print("SolidBody labelmaps and segment metadata verified unchanged.")
    print(
        "Interpolation increases sampling density; it does not create new "
        "anatomical information."
    )
    return output_volume
