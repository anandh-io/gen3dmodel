"""Threshold the CT, make an adjustable posterior bed cut, and keep the body.

No AI or TotalSegmentator is used. The original threshold, posterior cut, and
first largest-island steps are followed by Open, Close, Gaussian, Hollow, and
a final largest-island step. Hollow makes Body itself a 3-mm shell.
"""

import slicer
import vtk
import numpy as np
from scipy import ndimage as ndi


# -------------------------- Adjust these values ---------------------------
HU_MIN = -240
POSTERIOR_CUT_DEPTH_MM = 145.0  # Existing value retained; increase to cut farther toward the patient.
OPENING_MM = 3.0                # Morphology-kernel diameter.
CLOSING_MM = 5.0                # Morphology-kernel diameter.
GAUSSIAN_SIGMA_MM = 3.0         # Gaussian standard deviation.
HOLLOW_THICKNESS_MM = 3.0       # Hollow Body itself to this inward wall thickness.
# ---------------------------------------------------------------------------

SEGMENTATION_NAME = "SolidBody"
BODY_NAME = "Body"
REMOVED_NAME = "RemovedBed_support"


def get_active_ct():
    """Use the Red slice background volume, or the only loaded scalar volume."""
    try:
        node = slicer.app.layoutManager().sliceWidget("Red").sliceLogic().GetBackgroundLayer().GetVolumeNode()
        if node is not None:
            return node
    except Exception:
        pass

    volumes = slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode")
    if len(volumes) == 1:
        return volumes[0]
    if not volumes:
        raise RuntimeError("Load the CT first, then run this script.")
    raise RuntimeError("Several volumes are loaded. Set the CT as the Red slice background and rerun.")


def ras_y_for_slice(matrix, k, j_indices, i_indices):
    """Return RAS Y coordinates for selected voxels in one K slice."""
    return (matrix.GetElement(1, 0) * i_indices
            + matrix.GetElement(1, 1) * j_indices
            + matrix.GetElement(1, 2) * k
            + matrix.GetElement(1, 3))


volume = get_active_ct()
ct = slicer.util.arrayFromVolume(volume)
candidate = ct > HU_MIN
if not np.any(candidate):
    raise RuntimeError("No voxels exceed the threshold. Check that the selected volume is the CT.")

# Determine the most posterior (lowest RAS Y) foreground voxel. Work one slice
# at a time to avoid allocating a second full-volume coordinate array.
ijk_to_ras = vtk.vtkMatrix4x4()
volume.GetIJKToRASMatrix(ijk_to_ras)
posterior_y_min = np.inf
for k in range(candidate.shape[0]):
    j_idx, i_idx = np.nonzero(candidate[k])
    if i_idx.size:
        y_values = ras_y_for_slice(ijk_to_ras, k, j_idx, i_idx)
        posterior_y_min = min(posterior_y_min, float(y_values.min()))

# RAS Y increases toward the front (anterior), so this plane cuts a posterior
# slab while preserving everything in front of the adjustable boundary.
cut_plane_ras_y = posterior_y_min + float(POSTERIOR_CUT_DEPTH_MM)
body_mask = candidate.copy()
cut_mask = np.zeros(candidate.shape, dtype=bool)
i_grid = np.arange(candidate.shape[2], dtype=np.float32)[None, :]
j_grid = np.arange(candidate.shape[1], dtype=np.float32)[:, None]
for k in range(candidate.shape[0]):
    y_grid = (ijk_to_ras.GetElement(1, 0) * i_grid
              + ijk_to_ras.GetElement(1, 1) * j_grid
              + ijk_to_ras.GetElement(1, 2) * k
              + ijk_to_ras.GetElement(1, 3))
    posterior_region = y_grid < cut_plane_ras_y
    cut_mask[k] = body_mask[k] & posterior_region
    body_mask[k] &= ~posterior_region

if not np.any(body_mask):
    raise RuntimeError(
        "The posterior cut removed the whole threshold mask. Lower "
        "POSTERIOR_CUT_DEPTH_MM and rerun."
    )

# Keep the largest remaining connected region. This original step is unchanged.
labels, component_count = ndi.label(body_mask)
component_sizes = np.bincount(labels.ravel())
component_sizes[0] = 0
largest_label = int(np.argmax(component_sizes))
largest_body = labels == largest_label
removed_mask = candidate & ~largest_body

# Replace output from an earlier run of this script.
for node in slicer.util.getNodesByClass("vtkMRMLSegmentationNode"):
    if node.GetName() == SEGMENTATION_NAME:
        slicer.mrmlScene.RemoveNode(node)

segmentation = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode", SEGMENTATION_NAME)
segmentation.CreateDefaultDisplayNodes()
segmentation.SetReferenceImageGeometryParameterFromVolumeNode(volume)
seg = segmentation.GetSegmentation()
body_id = seg.AddEmptySegment(BODY_NAME, BODY_NAME)
removed_id = seg.AddEmptySegment(REMOVED_NAME, REMOVED_NAME)
seg.GetSegment(body_id).SetColor(0.35, 0.72, 0.42)
seg.GetSegment(removed_id).SetColor(0.95, 0.38, 0.12)
slicer.util.updateSegmentBinaryLabelmapFromArray(largest_body.astype(np.uint8), segmentation, body_id, volume)
slicer.util.updateSegmentBinaryLabelmapFromArray(removed_mask.astype(np.uint8), segmentation, removed_id, volume)
segmentation.CreateClosedSurfaceRepresentation()

# ---------------------- Newly appended cleanup steps ----------------------
# Run the same Segment Editor effects and parameter values as the manual UI.
slicer.util.selectModule("SegmentEditor")
editor = slicer.modules.segmenteditor.widgetRepresentation().self().editor
editor.setSegmentationNode(segmentation)
editor.setSourceVolumeNode(volume)
editor.setCurrentSegmentID(body_id)


def apply_segment_editor_effect(effect_name, parameters):
    editor.setActiveEffectByName(effect_name)
    effect = editor.activeEffect()
    if effect is None:
        raise RuntimeError("Could not activate Segment Editor effect: " + effect_name)
    for parameter_name, parameter_value in parameters.items():
        effect.setParameter(parameter_name, parameter_value)
    slicer.app.processEvents()
    effect.self().onApply()
    slicer.app.processEvents()


# 1. Smoothing: Morphological opening, 3 mm.
apply_segment_editor_effect("Smoothing", {
    "SmoothingMethod": "MORPHOLOGICAL_OPENING",
    "KernelSizeMm": OPENING_MM,
})

# 2. Smoothing: Morphological closing, 5 mm.
apply_segment_editor_effect("Smoothing", {
    "SmoothingMethod": "MORPHOLOGICAL_CLOSING",
    "KernelSizeMm": CLOSING_MM,
})

# 3. Smoothing: Gaussian, 3 mm standard deviation.
apply_segment_editor_effect("Smoothing", {
    "SmoothingMethod": "GAUSSIAN",
    "GaussianStandardDeviationMm": GAUSSIAN_SIGMA_MM,
})

# 4. Hollow: same as the attached UI reference (inside surface, 3 mm).
apply_segment_editor_effect("Hollow", {
    "ShellMode": "INSIDE_SURFACE",
    "ShellThicknessMm": HOLLOW_THICKNESS_MM,
})

# 5. Islands: Keep largest island.
apply_segment_editor_effect("Islands", {
    "Operation": "KEEP_LARGEST_ISLAND",
})

editor.setActiveEffectByName(None)  # Do not leave Scissors or another tool active.
segmentation.CreateClosedSurfaceRepresentation()
final_body = slicer.util.arrayFromSegmentBinaryLabelmap(segmentation, body_id, volume).astype(bool)


def keepLargestIsland():
    """Re-run after any optional Scissors touch-up to keep Body's largest island."""
    current_seg = slicer.util.getNode(SEGMENTATION_NAME)
    current_body_id = current_seg.GetSegmentation().GetSegmentIdBySegmentName(BODY_NAME)
    current_removed_id = current_seg.GetSegmentation().GetSegmentIdBySegmentName(REMOVED_NAME)
    current_body = slicer.util.arrayFromSegmentBinaryLabelmap(current_seg, current_body_id, volume).astype(bool)
    labels_now, count_now = ndi.label(current_body)
    if count_now == 0:
        raise RuntimeError("Body is empty. Undo the cut or rerun with a smaller posterior cut depth.")
    sizes_now = np.bincount(labels_now.ravel())
    sizes_now[0] = 0
    largest_now = labels_now == int(np.argmax(sizes_now))
    moved_to_removed = current_body & ~largest_now
    previous_removed = slicer.util.arrayFromSegmentBinaryLabelmap(
        current_seg, current_removed_id, volume
    ).astype(bool)
    slicer.util.updateSegmentBinaryLabelmapFromArray(
        largest_now.astype(np.uint8), current_seg, current_body_id, volume
    )
    slicer.util.updateSegmentBinaryLabelmapFromArray(
        (previous_removed | moved_to_removed).astype(np.uint8), current_seg, current_removed_id, volume
    )
    current_seg.CreateClosedSurfaceRepresentation()
    print("Kept Body's largest connected island.")


try:
    slicer.util.selectModule("SegmentEditor")
    editor = slicer.modules.segmenteditor.widgetRepresentation().self().editor
    editor.setSegmentationNode(segmentation)
    editor.setSourceVolumeNode(volume)
    editor.setCurrentSegmentID(body_id)
    editor.setActiveEffectByName(None)
except Exception as exc:
    print("Could not clear the active Segment Editor effect: " + str(exc))

spacing = volume.GetSpacing()
voxel_ml = abs(spacing[0] * spacing[1] * spacing[2]) / 1000.0
print("Completed original flow, then Opening, Closing, Gaussian, 3-mm Hollow on Body, and final Keep Largest Island.")
print("CT: " + volume.GetName())
print("POSTERIOR_CUT_DEPTH_MM = %.1f mm; RAS Y cut plane = %.2f mm" % (POSTERIOR_CUT_DEPTH_MM, cut_plane_ras_y))
print("Opening %.1f mm; Closing %.1f mm; Gaussian sigma %.1f mm; Hollow shell %.1f mm" %
      (OPENING_MM, CLOSING_MM, GAUSSIAN_SIGMA_MM, HOLLOW_THICKNESS_MM))
print("Final Body volume: %.1f mL" % (final_body.sum() * voxel_ml))
print("RemovedBed_support volume: %.1f mL" % (removed_mask.sum() * voxel_ml))
print("Green = Body itself, hollowed to a 3-mm wall; orange = removed bed/support candidates.")
print("Existing HU_MIN and POSTERIOR_CUT_DEPTH_MM were preserved; new step sizes are adjustable at the top.")
print("No Segment Editor effect is selected.")
print("After optional edits, run: keepLargestIsland()")
