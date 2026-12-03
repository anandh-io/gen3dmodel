"""Memory-aware 0.5-mm CT resampling for 3D Slicer."""

import ctypes
import hashlib
import math
import os

import numpy as np
import qt
import slicer
import vtk
from scipy import ndimage
from vtk.util.numpy_support import vtk_to_numpy

from .slicer_support import get_active_ct
from .config import AI_TITLE


OUTPUT_NAME = "CT_Interpolated_0_5mm"
TARGET_SPACING_XYZ_MM = (0.5, 0.5, 0.5)
PROVENANCE_ATTRIBUTE = "CTInterpolation.Pipeline"
SOURCE_ID_ATTRIBUTE = "CTInterpolation.SourceVolumeID"
PROVENANCE_VALUE = "linear-0.5mm-v1"
CHUNK_ROWS = 16
HASH_SLABS = 8
MEMORY_RESERVE_BYTES = 2 * 1024 ** 3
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


def _matrix_to_array(matrix):
    return np.array(
        [
            [matrix.GetElement(row, column) for column in range(4)]
            for row in range(4)
        ],
        dtype=np.float64,
    )


def _get_ijk_to_ras(volume):
    matrix = vtk.vtkMatrix4x4()
    volume.GetIJKToRASMatrix(matrix)
    return _matrix_to_array(matrix)


def _streaming_digest(array):
    digest = hashlib.sha256()
    digest.update(str(array.dtype).encode("ascii"))
    digest.update(repr(array.shape).encode("ascii"))
    for z_start in range(0, array.shape[0], HASH_SLABS):
        slab = np.ascontiguousarray(array[z_start:z_start + HASH_SLABS])
        digest.update(memoryview(slab).cast("B"))
    return digest.hexdigest()


def _source_snapshot(volume):
    image_data = volume.GetImageData()
    if image_data is None:
        raise RuntimeError("The selected CT volume has no image data.")
    array = slicer.util.arrayFromVolume(volume)
    matrix = _get_ijk_to_ras(volume)
    return {
        "name": volume.GetName(),
        "dimensions": tuple(image_data.GetDimensions()),
        "spacing": tuple(float(value) for value in volume.GetSpacing()),
        "origin": tuple(float(value) for value in volume.GetOrigin()),
        "matrix": tuple(tuple(float(value) for value in row) for row in matrix),
        "scalar_type": image_data.GetScalarType(),
        "array_digest": _streaming_digest(array),
    }


def _segmentation_snapshot(node):
    segmentation = node.GetSegmentation()
    segments = []
    for index in range(segmentation.GetNumberOfSegments()):
        segment_id = segmentation.GetNthSegmentID(index)
        segment = segmentation.GetSegment(segment_id)
        if (
            hasattr(segment, "ContainsRepresentation")
            and not segment.ContainsRepresentation("Binary labelmap")
        ):
            raise RuntimeError(
                "Segment '%s' has no existing binary labelmap representation; "
                "it was not converted or modified." % segment.GetName()
            )
        labelmap = slicer.util.arrayFromSegmentBinaryLabelmap(node, segment_id)
        if labelmap is None:
            raise RuntimeError(
                "Could not read the binary labelmap for segment '%s'."
                % segment.GetName()
            )
        segments.append(
            (
                segment_id,
                segment.GetName(),
                tuple(float(value) for value in segment.GetColor()),
                _streaming_digest(labelmap),
            )
        )
    reference_geometry = ""
    if hasattr(node, "GetReferenceImageGeometryParameter"):
        reference_geometry = node.GetReferenceImageGeometryParameter() or ""
    reference_role = None
    try:
        role = (
            slicer.vtkMRMLSegmentationNode
            .GetReferenceImageGeometryReferenceRole()
        )
        reference_role = node.GetNodeReferenceID(role)
    except (AttributeError, TypeError):
        pass
    transform_id = node.GetTransformNodeID()
    return {
        "name": node.GetName(),
        "reference_geometry": reference_geometry,
        "reference_node_id": reference_role,
        "transform_id": transform_id,
        "segments": tuple(segments),
    }


def _report_segmentation_candidates():
    nodes = slicer.util.getNodesByClass("vtkMRMLSegmentationNode")
    print("Segmentation nodes currently in the scene:")
    if not nodes:
        print("  (none)")
    for node in nodes:
        print(
            "  name=%r id=%s segments=%d transform=%s"
            % (
                node.GetName(),
                node.GetID(),
                node.GetSegmentation().GetNumberOfSegments(),
                node.GetTransformNodeID(),
            )
        )
    return nodes


def _select_source_volume():
    try:
        return get_active_ct(slicer)
    except RuntimeError as selection_error:
        recovered_sources = {}
        for node in slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode"):
            is_current_output = (
                node.GetAttribute(PROVENANCE_ATTRIBUTE) == PROVENANCE_VALUE
            )
            is_existing_one_mm_output = (
                node.GetName() == "CT_Interpolated_1mm"
                and node.GetAttribute(PROVENANCE_ATTRIBUTE) == "linear-v1"
            )
            if not (is_current_output or is_existing_one_mm_output):
                continue
            source_id = node.GetAttribute(SOURCE_ID_ATTRIBUTE)
            source = slicer.mrmlScene.GetNodeByID(source_id) if source_id else None
            if (
                source is not None
                and source.IsA("vtkMRMLScalarVolumeNode")
                and source.GetID() != node.GetID()
            ):
                recovered_sources[source.GetID()] = source
        if len(recovered_sources) == 1:
            source = next(iter(recovered_sources.values()))
            print(
                "Using the original CT referenced by the existing 0.5-mm "
                "output for this safe rerun: %r (%s)."
                % (source.GetName(), source.GetID())
            )
            return source
        if len(recovered_sources) > 1:
            raise RuntimeError(
                "The active CT is ambiguous and existing 0.5-mm outputs refer "
                "to multiple source volumes. Set the intended CT as the Red "
                "slice background and rerun."
            ) from selection_error
        raise


def _matching_segmentation(source_volume, candidates):
    """Match only by exact serialized reference geometry; never guess by name."""
    if not hasattr(slicer.vtkMRMLSegmentationNode, "GetReferenceImageGeometryReferenceRole"):
        print(
            "This Slicer build exposes no segmentation reference-geometry role; "
            "no overlay was selected."
        )
        return None

    reference_role = (
        slicer.vtkMRMLSegmentationNode.GetReferenceImageGeometryReferenceRole()
    )
    exact_reference_matches = [
        node
        for node in candidates
        if node.GetNodeReferenceID(reference_role) == source_volume.GetID()
        and not node.GetTransformNodeID()
    ]
    if len(exact_reference_matches) == 1:
        return exact_reference_matches[0]
    if len(exact_reference_matches) > 1:
        print(
            "Multiple segmentations reference the selected CT; overlay "
            "selection is ambiguous, so none will be selected."
        )
        return None

    if not candidates or not hasattr(
        candidates[0], "GetReferenceImageGeometryParameter"
    ):
        print(
            "Segmentation reference geometry cannot be queried reliably; "
            "no overlay was selected."
        )
        return None

    temporary_node = slicer.mrmlScene.AddNewNodeByClass(
        "vtkMRMLSegmentationNode", "_CTInterpolationGeometryProbe"
    )
    try:
        temporary_node.SetReferenceImageGeometryParameterFromVolumeNode(
            source_volume
        )
        source_geometry = temporary_node.GetReferenceImageGeometryParameter()
        geometry_matches = [
            node
            for node in candidates
            if node.GetReferenceImageGeometryParameter() == source_geometry
            and not node.GetTransformNodeID()
        ]
    finally:
        slicer.mrmlScene.RemoveNode(temporary_node)

    if len(geometry_matches) == 1:
        return geometry_matches[0]
    if len(geometry_matches) > 1:
        print(
            "Multiple segmentation nodes have reference geometry identical to "
            "the selected CT; overlay selection is ambiguous."
        )
    else:
        print(
            "No segmentation reference geometry exactly matches the selected "
            "CT; no overlay was selected."
        )
    return None


def _memory_status():
    if os.name == "nt":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = MEMORYSTATUSEX()
        status.dwLength = ctypes.sizeof(status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return int(status.ullAvailPhys), int(status.ullTotalPhys)
    return None, None


def _physical_bounds(matrix, dimensions):
    corners = []
    for i in (-0.5, dimensions[0] - 0.5):
        for j in (-0.5, dimensions[1] - 0.5):
            for k in (-0.5, dimensions[2] - 0.5):
                ras = matrix @ np.array((i, j, k, 1.0))
                corners.append(ras[:3])
    corners = np.asarray(corners)
    return corners.min(axis=0), corners.max(axis=0), corners


def _output_geometry(source_matrix, source_dimensions, target_spacing):
    spacing = np.linalg.norm(source_matrix[:3, :3], axis=0)
    if np.any(~np.isfinite(spacing)) or np.any(spacing <= 0):
        raise RuntimeError("The selected CT has invalid voxel spacing.")
    direction = source_matrix[:3, :3] / spacing[np.newaxis, :]
    if not np.allclose(direction.T @ direction, np.eye(3), atol=1e-5):
        raise RuntimeError(
            "The CT IJK-to-RAS axes are not orthonormal; refusing to resample "
            "without an explicitly validated affine/shear strategy."
        )

    output_dimensions = tuple(
        max(
            1,
            int(
                math.ceil(
                    (source_dimensions[axis] * spacing[axis])
                    / target_spacing[axis]
                    - 1e-10
                )
            ),
        )
        for axis in range(3)
    )
    output_matrix = np.eye(4, dtype=np.float64)
    output_matrix[:3, :3] = (
        direction * np.asarray(target_spacing)[np.newaxis, :]
    )
    center_shift_ijk = (
        np.asarray(target_spacing, dtype=np.float64) - spacing
    ) / 2.0
    output_matrix[:3, 3] = (
        source_matrix[:3, 3] + direction @ center_shift_ijk
    )
    return spacing, output_dimensions, output_matrix


def _validate_geometry(
    source_matrix,
    source_dimensions,
    output_matrix,
    output_dimensions,
    target_spacing,
):
    source_spacing = np.linalg.norm(source_matrix[:3, :3], axis=0)
    output_spacing = np.linalg.norm(output_matrix[:3, :3], axis=0)
    source_direction = source_matrix[:3, :3] / source_spacing[np.newaxis, :]
    output_direction = output_matrix[:3, :3] / output_spacing[np.newaxis, :]
    if not np.allclose(output_spacing, target_spacing, atol=1e-6):
        raise RuntimeError("Output spacing differs from the requested spacing.")
    if not np.allclose(source_direction, output_direction, atol=1e-6):
        raise RuntimeError("Output orientation differs from the original CT.")
    expected_output_origin = source_matrix[:3, 3] + source_direction @ (
        np.asarray(target_spacing, dtype=np.float64) - source_spacing
    ) / 2.0
    if not np.allclose(
        expected_output_origin, output_matrix[:3, 3], atol=1e-5
    ):
        raise RuntimeError(
            "Output origin does not preserve the original voxel-support bounds."
        )

    source_min, source_max, source_corners = _physical_bounds(
        source_matrix, source_dimensions
    )
    output_min, output_max, _ = _physical_bounds(
        output_matrix, output_dimensions
    )
    inverse_output = np.linalg.inv(output_matrix)
    for source_corner in source_corners:
        output_ijk = inverse_output @ np.append(source_corner, 1.0)
        for axis in range(3):
            if not (
                -0.5 - 1e-5
                <= output_ijk[axis]
                <= output_dimensions[axis] - 0.5 + 1e-5
            ):
                raise RuntimeError(
                    "Output volume does not cover an original physical-bound "
                    "corner."
                )
    source_center_ijk = (
        (np.asarray(source_dimensions, dtype=np.float64) - 1.0) / 2.0
    )
    source_center_ras = source_matrix @ np.append(source_center_ijk, 1.0)
    output_center_ijk = inverse_output @ source_center_ras
    round_trip_ras = output_matrix @ output_center_ijk
    if not np.allclose(source_center_ras, round_trip_ras, atol=1e-5):
        raise RuntimeError(
            "Corresponding source/output world-coordinate validation failed."
        )
    return source_min, source_max, output_min, output_max


def _source_coordinates(
    source_inverse, output_matrix, output_dimensions, output_k, row_start, row_stop
):
    output_j, output_i = np.meshgrid(
        np.arange(row_start, row_stop, dtype=np.float64),
        np.arange(output_dimensions[0], dtype=np.float64),
        indexing="ij",
    )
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
        source_inverse[0, 0] * ras_x
        + source_inverse[0, 1] * ras_y
        + source_inverse[0, 2] * ras_z
        + source_inverse[0, 3]
    )
    source_j = (
        source_inverse[1, 0] * ras_x
        + source_inverse[1, 1] * ras_y
        + source_inverse[1, 2] * ras_z
        + source_inverse[1, 3]
    )
    source_k = (
        source_inverse[2, 0] * ras_x
        + source_inverse[2, 1] * ras_y
        + source_inverse[2, 2] * ras_z
        + source_inverse[2, 3]
    )
    return np.stack((source_k, source_j, source_i))


def _select_output_node(source_volume, output_name):
    matches = [
        node
        for node in slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode")
        if node.GetName() == output_name
    ]
    conflicts = [
        node
        for node in slicer.util.getNodesByClass("vtkMRMLNode")
        if node.GetName() == output_name
        and not node.IsA("vtkMRMLScalarVolumeNode")
    ]
    if conflicts:
        raise RuntimeError(
            "A non-volume scene node already uses '%s'; it was not changed."
            % output_name
        )
    if len(matches) > 1:
        raise RuntimeError(
            "Multiple scalar volumes are named '%s'; resolve the ambiguity "
            "before running." % output_name
        )
    if not matches:
        return None, output_name

    existing = matches[0]
    if existing is source_volume:
        raise RuntimeError(
            "The selected source CT already has the output node name."
        )
    is_owned = (
        existing.GetAttribute(PROVENANCE_ATTRIBUTE) == PROVENANCE_VALUE
        and existing.GetAttribute(SOURCE_ID_ATTRIBUTE) == source_volume.GetID()
    )
    if is_owned:
        return existing, output_name

    suffix = 1
    while True:
        candidate_name = "%s_%d" % (output_name, suffix)
        if not slicer.util.getNodesByName(candidate_name):
            print(
                "Existing '%s' is not owned by this pipeline and will remain "
                "untouched; output will use '%s'."
                % (output_name, candidate_name)
            )
            return None, candidate_name
        suffix += 1


def _allocate_output_array(output_volume, dimensions):
    existing_image = output_volume.GetImageData()
    if existing_image is not None and tuple(existing_image.GetDimensions()) == tuple(
        dimensions
    ):
        existing_scalars = existing_image.GetPointData().GetScalars()
        if (
            existing_scalars is not None
            and existing_scalars.GetDataType() == vtk.VTK_FLOAT
            and existing_scalars.GetNumberOfComponents() == 1
            and existing_scalars.GetNumberOfTuples() == int(np.prod(dimensions))
        ):
            output_volume.SetAttribute(PROVENANCE_ATTRIBUTE, PROVENANCE_VALUE)
            return vtk_to_numpy(existing_scalars).reshape(
                dimensions[2], dimensions[1], dimensions[0]
            )

    image_data = vtk.vtkImageData()
    image_data.SetDimensions(*dimensions)
    image_data.AllocateScalars(vtk.VTK_FLOAT, 1)
    scalars = image_data.GetPointData().GetScalars()
    if scalars is None or scalars.GetNumberOfTuples() != int(np.prod(dimensions)):
        raise MemoryError("VTK could not allocate the requested Float32 output.")
    output_volume.SetAndObserveImageData(image_data)
    output_volume.CreateDefaultDisplayNodes()
    output_volume.SetAttribute(PROVENANCE_ATTRIBUTE, PROVENANCE_VALUE)
    output_array = vtk_to_numpy(scalars).reshape(
        dimensions[2], dimensions[1], dimensions[0]
    )
    return output_array


def _set_output_matrix(volume, matrix):
    vtk_matrix = vtk.vtkMatrix4x4()
    for row in range(4):
        for column in range(4):
            vtk_matrix.SetElement(row, column, float(matrix[row, column]))
    volume.SetIJKToRASMatrix(vtk_matrix)


def _copy_display_settings(source_volume, output_volume):
    source_display = source_volume.GetDisplayNode()
    output_display = output_volume.GetDisplayNode()
    if source_display is None or output_display is None:
        raise RuntimeError(
            "Both CT volumes must have display nodes to synchronize their "
            "window, level, grayscale lookup table, and auto-window-level mode."
        )

    color_node_id = source_display.GetColorNodeID()
    if color_node_id:
        output_display.SetAndObserveColorNodeID(color_node_id)
    else:
        source_lut = source_display.GetLookupTable()
        output_lut = output_display.GetLookupTable()
        if source_lut is None or output_lut is None:
            raise RuntimeError(
                "Could not copy the original CT grayscale lookup table to "
                "the interpolated volume."
            )
        output_lut.DeepCopy(source_lut)
        output_display.Modified()

    source_window = float(source_display.GetWindow())
    source_level = float(source_display.GetLevel())
    source_auto_window_level = bool(source_display.GetAutoWindowLevel())

    output_display.SetAutoWindowLevel(False)
    output_display.SetWindow(source_window)
    output_display.SetLevel(source_level)
    output_display.SetAutoWindowLevel(source_auto_window_level)
    if (
        float(output_display.GetWindow()) != source_window
        or float(output_display.GetLevel()) != source_level
    ):
        output_display.SetWindow(source_window)
        output_display.SetLevel(source_level)

    if (
        output_display.GetColorNodeID() != color_node_id
        or bool(output_display.GetAutoWindowLevel()) != source_auto_window_level
        or float(output_display.GetWindow()) != source_window
        or float(output_display.GetLevel()) != source_level
    ):
        raise RuntimeError(
            "Interpolated CT display settings do not exactly match the "
            "original CT."
        )

    print(
        "Synchronized CT display: window=%g, level=%g, color node=%r, "
        "auto-window-level=%s."
        % (
            source_window,
            source_level,
            color_node_id,
            source_auto_window_level,
        )
    )


def _resample_into_output(source_array, output_array, source_matrix, output_matrix):
    source_inverse = np.linalg.inv(source_matrix)
    output_dimensions = (
        output_array.shape[2],
        output_array.shape[1],
        output_array.shape[0],
    )
    for output_k in range(output_dimensions[2]):
        for row_start in range(0, output_dimensions[1], CHUNK_ROWS):
            row_stop = min(row_start + CHUNK_ROWS, output_dimensions[1])
            coordinates = _source_coordinates(
                source_inverse,
                output_matrix,
                output_dimensions,
                output_k,
                row_start,
                row_stop,
            )
            chunk = ndimage.map_coordinates(
                source_array,
                coordinates,
                order=1,
                mode="nearest",
                prefilter=False,
                output=np.float32,
            )
            if not np.all(np.isfinite(chunk)):
                raise RuntimeError(
                    "Non-finite intensity values were produced during resampling."
                )
            output_array[output_k, row_start:row_stop, :] = chunk
            del chunk, coordinates
        if output_k % 8 == 0 or output_k == output_dimensions[2] - 1:
            percent = 100.0 * (output_k + 1) / output_dimensions[2]
            print(
                "0.5-mm CT resampling: slice %d/%d (%.1f%%)"
                % (output_k + 1, output_dimensions[2], percent)
            )
            slicer.app.processEvents()


def _hash_segmentation_nodes(nodes):
    return tuple((node.GetID(), _segmentation_snapshot(node)) for node in nodes)


def _configure_views(source_volume, output_volume, overlay_node):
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
        raise RuntimeError("Could not create the side-by-side comparison views.")

    center_ijk = np.append(
        (np.asarray(source_volume.GetImageData().GetDimensions()) - 1) / 2.0,
        1.0,
    )
    center_ras = _get_ijk_to_ras(source_volume) @ center_ijk
    for widget, volume in (
        (original_widget, source_volume),
        (output_widget, output_volume),
    ):
        widget.mrmlSliceNode().SetOrientation("Axial")
        composite = widget.mrmlSliceCompositeNode()
        composite.SetBackgroundVolumeID(volume.GetID())
        composite.SetLinkedControl(True)
        widget.sliceLogic().FitSliceToAll()
        widget.sliceLogic().SetSliceOffset(float(center_ras[2]))

    overlay_visible = False
    if overlay_node is not None:
        display_node = overlay_node.GetDisplayNode()
        if display_node is not None:
            overlay_visible = bool(display_node.GetVisibility2D())
            view_count = (
                display_node.GetNumberOfViewNodeIDs()
                if hasattr(display_node, "GetNumberOfViewNodeIDs")
                else 0
            )
            if view_count:
                configured_view_ids = {
                    display_node.GetNthViewNodeID(index)
                    for index in range(view_count)
                }
                overlay_visible = overlay_visible and all(
                    widget.mrmlSliceNode().GetID() in configured_view_ids
                    for widget in (original_widget, output_widget)
                )
            print(
                "Matched segmentation %r (%s); visible in both comparison "
                "views under its unchanged display settings=%s."
                % (overlay_node.GetName(), overlay_node.GetID(), overlay_visible)
            )
    return overlay_visible


def run_ct_interpolation(
    output_name=OUTPUT_NAME,
    target_spacing_xyz_mm=TARGET_SPACING_XYZ_MM,
):
    requested_spacing = tuple(float(value) for value in target_spacing_xyz_mm)
    if len(requested_spacing) != 3 or any(
        not np.isfinite(value) or value <= 0 for value in requested_spacing
    ):
        raise ValueError("Target spacing must contain three positive finite values.")
    if not np.allclose(requested_spacing, (0.5, 0.5, 0.5), atol=1e-8):
        raise ValueError("This pipeline is configured only for 0.5-mm isotropic output.")

    source_volume = _select_source_volume()
    if source_volume.GetTransformNodeID():
        raise RuntimeError(
            "The selected CT has a parent transform. Remove or harden it first; "
            "this pipeline will not guess transformed physical bounds."
        )

    source_dims = tuple(source_volume.GetImageData().GetDimensions())
    source_matrix = _get_ijk_to_ras(source_volume)
    source_spacing, output_dims, output_matrix = _output_geometry(
        source_matrix, source_dims, requested_spacing
    )
    source_bounds_min, source_bounds_max, output_bounds_min, output_bounds_max = (
        _validate_geometry(
            source_matrix,
            source_dims,
            output_matrix,
            output_dims,
            requested_spacing,
        )
    )
    output_voxels = int(np.prod(output_dims, dtype=np.int64))
    output_bytes = output_voxels * np.dtype(np.float32).itemsize
    available_bytes, total_bytes = _memory_status()
    estimated_minimum = output_bytes + MEMORY_RESERVE_BYTES

    print("Selected CT: %r (%s)" % (source_volume.GetName(), source_volume.GetID()))
    print("Original dimensions IJK: %s" % (source_dims,))
    print("Original spacing XYZ (mm): %s" % (tuple(source_spacing),))
    print("Original origin RAS (mm): %s" % (tuple(source_matrix[:3, 3]),))
    print("Original IJK-to-RAS:\n%s" % source_matrix)
    print("Output dimensions IJK: %s" % (output_dims,))
    print("Output spacing XYZ (mm): %s" % (requested_spacing,))
    print("Output origin RAS (mm): %s" % (tuple(output_matrix[:3, 3]),))
    print("Output IJK-to-RAS:\n%s" % output_matrix)
    print(
        "Original physical bounds RAS min/max: %s / %s"
        % (tuple(source_bounds_min), tuple(source_bounds_max))
    )
    print(
        "Output physical bounds RAS min/max: %s / %s"
        % (tuple(output_bounds_min), tuple(output_bounds_max))
    )
    print(
        "Float32 output allocation: %.2f GB (%.2f GiB); "
        "estimated minimum including 2-GiB reserve: %.2f GiB."
        % (
            output_bytes / 1e9,
            output_bytes / 1024 ** 3,
            estimated_minimum / 1024 ** 3,
        )
    )
    if total_bytes is not None:
        print(
            "Windows physical memory available: %.2f GiB / %.2f GiB."
            % (available_bytes / 1024 ** 3, total_bytes / 1024 ** 3)
        )
        if available_bytes < estimated_minimum:
            raise MemoryError(
                "Insufficient available physical memory for the Float32 "
                "output plus the safety reserve. Close applications or use "
                "a smaller target volume."
            )
    else:
        print(
            "Available physical memory could not be queried; allocation will "
            "be attempted with MemoryError handling."
        )

    all_segmentation_nodes = _report_segmentation_candidates()
    overlay_node = _matching_segmentation(
        source_volume, all_segmentation_nodes
    ) if all_segmentation_nodes else None
    source_state = _source_snapshot(source_volume)
    segmentation_state = _hash_segmentation_nodes(all_segmentation_nodes)
    source_array = slicer.util.arrayFromVolume(source_volume)
    if tuple(source_array.shape) != tuple(reversed(source_dims)):
        raise RuntimeError("CT array shape disagrees with image dimensions.")

    output_volume, actual_output_name = _select_output_node(
        source_volume, output_name
    )
    if output_volume is None:
        output_volume = slicer.mrmlScene.AddNewNodeByClass(
            "vtkMRMLScalarVolumeNode", actual_output_name
        )
    output_volume.SetName(actual_output_name)
    output_volume.SetAttribute(SOURCE_ID_ATTRIBUTE, source_volume.GetID())

    progress = qt.QProgressDialog(
        "Resampling CT to 0.5 mm. Please wait.",
        "",
        0,
        0,
        slicer.util.mainWindow(),
    )
    progress.setWindowTitle(AI_TITLE)
    progress.setCancelButton(None)
    progress.setMinimumDuration(0)
    progress.setAutoClose(False)
    progress.show()
    slicer.app.processEvents()

    try:
        output_array = _allocate_output_array(output_volume, output_dims)
        _set_output_matrix(output_volume, output_matrix)

        _resample_into_output(
            source_array, output_array, source_matrix, output_matrix
        )
        del output_array
        output_scalars = output_volume.GetImageData().GetPointData().GetScalars()
        output_scalars.Modified()
        output_volume.GetImageData().Modified()
        output_volume.Modified()

        actual_matrix = _get_ijk_to_ras(output_volume)
        actual_dims = tuple(output_volume.GetImageData().GetDimensions())
        actual_spacing = np.linalg.norm(actual_matrix[:3, :3], axis=0)
        if actual_dims != output_dims:
            raise RuntimeError("Output dimensions changed during volume creation.")
        if not np.allclose(actual_spacing, requested_spacing, atol=1e-6):
            raise RuntimeError("Output volume spacing validation failed.")
        if not np.allclose(actual_matrix, output_matrix, atol=1e-5):
            raise RuntimeError("Output IJK-to-RAS matrix validation failed.")
        _, _, output_bounds_min, output_bounds_max = _validate_geometry(
            source_matrix,
            source_dims,
            actual_matrix,
            actual_dims,
            requested_spacing,
        )

        output_scalars = output_volume.GetImageData().GetPointData().GetScalars()
        output_view = vtk_to_numpy(output_scalars).reshape(
            actual_dims[2], actual_dims[1], actual_dims[0]
        )
        for z_start in range(0, actual_dims[2], HASH_SLABS):
            if not np.all(
                np.isfinite(output_view[z_start:z_start + HASH_SLABS])
            ):
                raise RuntimeError(
                    "Output contains NaN or infinite intensity values."
                )
        del output_view

        overlay_visible = _configure_views(
            source_volume, output_volume, overlay_node
        )
        _copy_display_settings(source_volume, output_volume)
        if _source_snapshot(source_volume) != source_state:
            raise RuntimeError("Original CT data or geometry changed.")
        if _hash_segmentation_nodes(all_segmentation_nodes) != segmentation_state:
            raise RuntimeError(
                "A segmentation node's labelmap or geometry changed during "
                "resampling."
            )

        print("Geometry validation: PASS")
        print("  Dimensions IJK: %s" % (actual_dims,))
        print("  Spacing XYZ (mm): %s" % (tuple(actual_spacing),))
        print("  Origin RAS (mm): %s" % (tuple(actual_matrix[:3, 3]),))
        print("  Physical coverage contains all original voxel support: PASS")
        print("  Orientation and corresponding world coordinates: PASS")
        print("  Output finite-value check: PASS")
        print("Original CT voxel data and geometry unchanged: PASS")
        print("All existing segmentation labelmaps and geometry unchanged: PASS")
        if overlay_node is None:
            print(
                "No unambiguous segmentation reference match was found. "
                "Available nodes are listed above; no overlay was guessed."
            )
        elif not overlay_visible:
            print(
                "Matched segmentation is currently hidden in 2D. It was left "
                "hidden to preserve its display settings."
            )
        else:
            print(
                "Matched segmentation overlay is visible in both views using "
                "its existing display state."
            )
        print(
            "Interpolation only creates a denser grid; it does not recover "
            "anatomical information absent from the source."
        )
        print("Created output volume: %r" % output_volume.GetName())
        return output_volume
    except MemoryError as exc:
        raise MemoryError(
            "Could not allocate/process the %.2f-GiB Float32 output. The "
            "original CT and segmentation were not intentionally modified; "
            "a partial output node may remain and can be safely rerun."
            % (output_bytes / 1024 ** 3)
        ) from exc
    finally:
        progress.close()
        slicer.app.processEvents()
