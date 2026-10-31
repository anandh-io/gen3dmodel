"""Geometry-preserving CT interpolation and side-by-side Slicer display."""

import hashlib

import numpy as np
import slicer
import vtk
from scipy import ndimage

from .slicer_support import get_active_ct


OUTPUT_VOLUME_NAME = "CT_Interpolated_1mm"
TARGET_SPACING_XYZ_MM = (1.1, 1.1, 1.0)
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


def _validate_output_ownership(output_volume, source_volume):
    if output_volume is source_volume:
        raise RuntimeError(
            "The selected original CT already uses the output node name '%s'."
            % OUTPUT_VOLUME_NAME
        )
    if output_volume is None:
        return
    if output_volume.GetAttribute(PROVENANCE_ATTRIBUTE) != "linear-v1":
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
    dimensions = source_volume.GetImageData().GetDimensions()
    output_dimensions = []
    output_spacing = []
    for axis, (size, old_spacing, requested_spacing) in enumerate(
        zip(dimensions, source_spacing, TARGET_SPACING_XYZ_MM)
    ):
        if size < 1:
            raise RuntimeError("The CT has an invalid dimension on axis %d." % axis)
        if size == 1:
            output_dimensions.append(1)
            output_spacing.append(float(requested_spacing))
            continue
        center_to_center_extent = (size - 1) * old_spacing
        new_size = max(
            2,
            int(round(center_to_center_extent / requested_spacing)) + 1,
        )
        output_dimensions.append(new_size)
        # Preserve both end-voxel centers while staying close to target spacing.
        output_spacing.append(center_to_center_extent / (new_size - 1))

    output_matrix = np.eye(4, dtype=np.float64)
    output_matrix[:3, :3] = direction * np.asarray(output_spacing)[np.newaxis, :]
    output_matrix[:3, 3] = source_matrix[:3, 3]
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
    return output_array


def _validate_geometry(
    source_matrix, output_matrix, source_dimensions, output_dimensions
):
    if not np.allclose(source_matrix[:3, 3], output_matrix[:3, 3], atol=1e-5):
        raise RuntimeError("The output volume origin does not match the CT origin.")

    source_directions = source_matrix[:3, :3] / np.linalg.norm(
        source_matrix[:3, :3], axis=0
    )[np.newaxis, :]
    output_directions = output_matrix[:3, :3] / np.linalg.norm(
        output_matrix[:3, :3], axis=0
    )[np.newaxis, :]
    if not np.allclose(source_directions, output_directions, atol=1e-6):
        raise RuntimeError("The output orientation does not match the CT.")

    source_last = np.asarray(source_dimensions, dtype=np.float64) - 1
    output_last = np.asarray(output_dimensions, dtype=np.float64) - 1
    for i in (0.0, source_last[0]):
        for j in (0.0, source_last[1]):
            for k in (0.0, source_last[2]):
                source_ijk = np.array((i, j, k, 1.0))
                output_ijk = np.array(
                    (
                        0.0 if i == 0 else output_last[0],
                        0.0 if j == 0 else output_last[1],
                        0.0 if k == 0 else output_last[2],
                        1.0,
                    )
                )
                source_ras = source_matrix @ source_ijk
                output_ras = output_matrix @ output_ijk
                if not np.allclose(source_ras, output_ras, atol=1e-4):
                    raise RuntimeError(
                        "The output physical bounds do not match the CT voxel "
                        "center bounds."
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
    source_volume = get_active_ct(slicer)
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
    _validate_geometry(
        source_matrix, output_matrix, source_dimensions, output_dimensions
    )
    output_array = _resample_linear(
        source_array, source_matrix, output_matrix, output_dimensions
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
    output_volume.SetAttribute(PROVENANCE_ATTRIBUTE, "linear-v1")
    output_volume.SetAttribute(SOURCE_ID_ATTRIBUTE, source_volume.GetID())
    slicer.util.updateVolumeFromArray(output_volume, output_array)
    output_volume.SetIJKToRASMatrix(output_matrix_vtk)
    output_volume.SetName(OUTPUT_VOLUME_NAME)
    output_volume.SetAttribute(
        "CTInterpolation.TargetSpacingXYZmm",
        ",".join("%.6f" % value for value in TARGET_SPACING_XYZ_MM),
    )
    source_display_node = source_volume.GetDisplayNode()
    output_display_node = output_volume.GetDisplayNode()
    if source_display_node is not None and output_display_node is not None:
        output_display_node.SetWindow(source_display_node.GetWindow())
        output_display_node.SetLevel(source_display_node.GetLevel())

    actual_output_matrix_vtk = vtk.vtkMatrix4x4()
    output_volume.GetIJKToRASMatrix(actual_output_matrix_vtk)
    actual_output_matrix = _matrix_to_array(actual_output_matrix_vtk)
    actual_dimensions = output_volume.GetImageData().GetDimensions()
    if tuple(actual_dimensions) != tuple(output_dimensions):
        raise RuntimeError("Slicer created an output with unexpected dimensions.")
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

    if _volume_snapshot(source_volume) != source_snapshot:
        raise RuntimeError("The original CT changed during interpolation.")
    if (
        segmentation_node is not None
        and _segmentation_snapshot(segmentation_node) != segmentation_snapshot
    ):
        raise RuntimeError(
            "The SolidBody segmentation data changed during interpolation."
        )

    print(
        "Created %s using linear interpolation. Dimensions IJK: %s; "
        "spacing XYZ (mm): %s."
        % (
            OUTPUT_VOLUME_NAME,
            tuple(actual_dimensions),
            tuple(
                float(value)
                for value in np.linalg.norm(
                    actual_output_matrix[:3, :3], axis=0
                )
            ),
        )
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
