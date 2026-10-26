"""Build the bed-cut body, apply cleanup, then add TotalSegmentator labels.

The original threshold, posterior cut, and largest-island steps are followed
by Open, Close, Gaussian, and Hollow. TotalSegmentator then adds the requested
internal tissues and selected bone labels to the same segmentation.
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


def physical_ball(diameter_mm):
    """Create an approximately spherical kernel using the CT voxel spacing."""
    radius_mm = float(diameter_mm) / 2.0
    spacing = volume.GetSpacing()
    spacing_array = (spacing[2], spacing[1], spacing[0])  # K, J, I order
    radii = [max(1, int(np.ceil(radius_mm / step))) for step in spacing_array]
    kz, jy, ix = np.ogrid[-radii[0]:radii[0] + 1,
                          -radii[1]:radii[1] + 1,
                          -radii[2]:radii[2] + 1]
    distance2 = ((kz * spacing_array[0]) ** 2
                 + (jy * spacing_array[1]) ** 2
                 + (ix * spacing_array[2]) ** 2)
    return distance2 <= radius_mm ** 2


def hollow_body(solid_body):
    """Remove the inside and return only a 3-mm-thick inner wall."""
    erosion_kernel = physical_ball(2.0 * HOLLOW_THICKNESS_MM)
    inner = ndi.binary_erosion(solid_body, structure=erosion_kernel, border_value=0)
    return solid_body & ~inner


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
# These operate on the existing Body output; the original threshold, posterior
# cut, and first largest-island steps above are kept unchanged.
spacing = volume.GetSpacing()
body_after_open = ndi.binary_opening(largest_body, structure=physical_ball(OPENING_MM))
body_after_close = ndi.binary_closing(body_after_open, structure=physical_ball(CLOSING_MM))
sigma_voxels = (GAUSSIAN_SIGMA_MM / spacing[2],
                GAUSSIAN_SIGMA_MM / spacing[1],
                GAUSSIAN_SIGMA_MM / spacing[0])
body_after_gaussian = ndi.gaussian_filter(
    body_after_close.astype(np.float32), sigma=sigma_voxels
) >= 0.5
if not np.any(body_after_gaussian):
    raise RuntimeError("The added smoothing removed the mask. Reduce the new smoothing values and rerun.")
# Run the same Segment Editor effects and parameter values as the manual UI.
slicer.util.selectModule("SegmentEditor")
editor = slicer.modules.segmenteditor.widgetRepresentation().self().editor
editor.setSegmentationNode(segmentation)
editor.setSourceVolumeNode(volume)
editor.setCurrentSegmentID(body_id)

# Hollow Body itself, then keep the largest island of the hollowed result.
hollowed_body = hollow_body(body_after_gaussian)
final_labels, final_count = ndi.label(hollowed_body)
final_sizes = np.bincount(final_labels.ravel())
final_sizes[0] = 0
final_largest_id = int(np.argmax(final_sizes))
final_body = final_labels == final_largest_id
slicer.util.updateSegmentBinaryLabelmapFromArray(final_body.astype(np.uint8), segmentation, body_id, volume)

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


# ---------------- TotalSegmentator add-on (runs AFTER Hollow) -------------
# Whole-body TotalSegmentator provides organs, lung lobes, brain, and the
# left/right autochthon (deep back muscle) pair. The separate brain_structures
# task provides brainstem and requires a TotalSegmentator license.
TS_QUALITY = "normal"       # Use "fast" to reduce runtime, with reduced accuracy.
TS_CPU_ONLY = False         # False uses the GPU when available.
TS_BRAIN_TASK = "brain_structures"
BONE_POSTERIOR_CUT_RAS_Y_MM = None  # Leave None to keep all segmented bone.
BONE_SMOOTHING_KERNEL_MM = 1.0

BONE_EXACT_NAMES = {
    "skull",
    "mandible",
    "teeth_upper",
    "teeth_lower",
    "sternum",
    "sacrum",
    "hyoid",
}
BONE_NAME_PREFIXES = (
    "vertebrae_",
    "vertebra_",
    "rib_",
    "clavicula_",
    "clavicle_",
    "scapula_",
    "humerus_",
    "zygomatic_arch_",
    "styloid_process_",
)
CRANIOFACIAL_BONE_NAMES = {"skull", "teeth_upper", "teeth_lower"}

TS_TOTAL_LABELS = [
    "brain",
    "liver",
    "heart",
    "thyroid_gland",
    "lung_upper_lobe_left",
    "lung_lower_lobe_left",
    "lung_upper_lobe_right",
    "lung_middle_lobe_right",
    "lung_lower_lobe_right",
    "autochthon_left",
    "autochthon_right",
]
TS_BRAIN_LABELS = ["brainstem"]


def _normalize_ts_name(name):
    return "".join(character.lower() for character in name if character.isalnum())


def _get_ts_mask(temp_segmentation, wanted_name):
    """Read one TotalSegmentator segment in the active CT's voxel geometry."""
    target = _normalize_ts_name(wanted_name)
    ts_segmentation = temp_segmentation.GetSegmentation()
    for segment_index in range(ts_segmentation.GetNumberOfSegments()):
        segment_id = ts_segmentation.GetNthSegmentID(segment_index)
        segment_name = ts_segmentation.GetSegment(segment_id).GetName()
        # Segment ID normally keeps the TotalSegmentator class name even when
        # Slicer changes the visible name to its terminology label.
        if (_normalize_ts_name(segment_id) == target
                or _normalize_ts_name(segment_name) == target):
            return slicer.util.arrayFromSegmentBinaryLabelmap(
                temp_segmentation, segment_id, volume
            ).astype(bool)
    available = [
        ts_segmentation.GetSegment(ts_segmentation.GetNthSegmentID(i)).GetName()
        for i in range(ts_segmentation.GetNumberOfSegments())
    ]
    raise RuntimeError(
        "TotalSegmentator did not return required label '%s'. Returned: %s"
        % (wanted_name, ", ".join(available))
    )


def _is_selected_bone_label(label_name):
    normalized_name = _normalize_ts_name(label_name)
    exact_names = {
        _normalize_ts_name(name) for name in BONE_EXACT_NAMES
    }
    name_prefixes = tuple(
        _normalize_ts_name(prefix) for prefix in BONE_NAME_PREFIXES
    )
    return (
        normalized_name in exact_names
        or any(normalized_name.startswith(prefix) for prefix in name_prefixes)
    )


def _get_ts_bone_mask(temp_segmentation, task_name):
    """Combine only the selected skeletal labels from a task's result."""
    task_segmentation = temp_segmentation.GetSegmentation()
    bone_mask = np.zeros(ct.shape, dtype=bool)
    labels_used = set()
    craniofacial_only = {
        _normalize_ts_name(name) for name in CRANIOFACIAL_BONE_NAMES
    }

    for segment_index in range(task_segmentation.GetNumberOfSegments()):
        segment_id = task_segmentation.GetNthSegmentID(segment_index)
        segment_name = task_segmentation.GetSegment(segment_id).GetName()
        candidates = (segment_id, segment_name)
        label_name = next(
            (name for name in candidates if _is_selected_bone_label(name)),
            None
        )
        if label_name is None:
            continue

        normalized_name = _normalize_ts_name(label_name)
        if normalized_name in craniofacial_only and task_name != "craniofacial_structures":
            continue

        bone_mask |= slicer.util.arrayFromSegmentBinaryLabelmap(
            temp_segmentation, segment_id, volume
        ).astype(bool)
        labels_used.add(label_name.lower())

    return bone_mask, labels_used


def _run_ts_task(task_name, subset_labels, include_bone_labels=False):
    """Run one TS task to a temporary node, returning only requested masks."""
    slicer.util.selectModule("TotalSegmentator")
    slicer.app.processEvents()
    try:
        ts_widget = slicer.modules.totalsegmentator.widgetRepresentation().self()
    except Exception as exc:
        raise RuntimeError(
            "Could not open the TotalSegmentator module. Confirm that the "
            "TotalSegmentator extension is installed and enabled. Details: %s" % exc
        )
    ts_logic = ts_widget.logic
    if ts_logic is None:
        raise RuntimeError("TotalSegmentator module did not initialize its logic.")
    if task_name not in ts_logic.tasks:
        raise RuntimeError(
            "Installed TotalSegmentator extension does not provide task '%s'."
            % task_name
        )
    if ts_logic.isLicenseRequiredForTask(task_name):
        print("TotalSegmentator task '%s' is license-required." % task_name)

    # Dependencies are normally already installed when the extension has been
    # used before. This call follows the extension's normal Apply-button setup.
    ts_logic.setupPythonRequirements()
    ts_logic.useStandardSegmentNames = True
    ts_logic.robustCrop = False
    ts_logic.removeSmallBlobs = False
    ts_logic.higherOrderResampling = False
    ts_logic.bodyCrop = False

    temp_name = "_TS_Temporary_" + task_name
    for old_node in slicer.util.getNodesByClass("vtkMRMLSegmentationNode"):
        if old_node.GetName() == temp_name:
            slicer.mrmlScene.RemoveNode(old_node)
    temp_segmentation = slicer.mrmlScene.AddNewNodeByClass(
        "vtkMRMLSegmentationNode", temp_name
    )
    temp_segmentation.CreateDefaultDisplayNodes()
    temp_segmentation.SetReferenceImageGeometryParameterFromVolumeNode(volume)
    try:
        ts_logic.process(
            volume,
            temp_segmentation,
            quality=TS_QUALITY,
            cpu=TS_CPU_ONLY,
            task=task_name,
            subset=None if include_bone_labels else subset_labels,
            interactive=False,
        )
        results = {
            label: _get_ts_mask(temp_segmentation, label)
            for label in (subset_labels or [])
        }
        if include_bone_labels:
            results["_bone_mask"], results["_bone_labels"] = _get_ts_bone_mask(
                temp_segmentation, task_name
            )
        return results
    finally:
        slicer.mrmlScene.RemoveNode(temp_segmentation)


def _add_final_segment(segment_name, mask, color, visible=True):
    if mask.shape != ct.shape:
        raise RuntimeError(
            "Mask for '%s' does not match the selected CT geometry." % segment_name
        )
    segment_id = segmentation.GetSegmentation().AddEmptySegment(
        segment_name, segment_name, color
    )
    slicer.util.updateSegmentBinaryLabelmapFromArray(
        mask.astype(np.uint8), segmentation, segment_id, volume
    )
    segmentation.GetDisplayNode().SetSegmentVisibility(segment_id, visible)
    return segment_id


try:
    print("Starting TotalSegmentator after the body Hollow and largest-island steps...")
    total_masks = _run_ts_task("total", TS_TOTAL_LABELS, include_bone_labels=True)
    bone_mask = total_masks["_bone_mask"]
    bone_labels_used = set(total_masks["_bone_labels"])

    # Add craniofacial bones/teeth and selected head/neck bones to the same
    # Bone segment. Skull and teeth are sourced only from craniofacial task.
    craniofacial_bones = _run_ts_task(
        "craniofacial_structures", None, include_bone_labels=True
    )
    required_craniofacial = {
        _normalize_ts_name(name) for name in CRANIOFACIAL_BONE_NAMES
    }
    found_craniofacial = {
        _normalize_ts_name(name) for name in craniofacial_bones["_bone_labels"]
    }
    missing_craniofacial = required_craniofacial - found_craniofacial
    if missing_craniofacial:
        raise RuntimeError(
            "craniofacial_structures did not produce required Bone labels: %s"
            % ", ".join(sorted(missing_craniofacial))
        )
    bone_mask |= craniofacial_bones["_bone_mask"]
    bone_labels_used.update(craniofacial_bones["_bone_labels"])

    headneck_bones = _run_ts_task(
        "headneck_bones_vessels", None, include_bone_labels=True
    )
    bone_mask |= headneck_bones["_bone_mask"]
    bone_labels_used.update(headneck_bones["_bone_labels"])

    if BONE_POSTERIOR_CUT_RAS_Y_MM is not None:
        ijk_to_ras = vtk.vtkMatrix4x4()
        volume.GetIJKToRASMatrix(ijk_to_ras)
        i_grid = np.arange(bone_mask.shape[2], dtype=np.float32)[None, :]
        j_grid = np.arange(bone_mask.shape[1], dtype=np.float32)[:, None]
        for slice_index in range(bone_mask.shape[0]):
            ras_y = (
                ijk_to_ras.GetElement(1, 0) * i_grid
                + ijk_to_ras.GetElement(1, 1) * j_grid
                + ijk_to_ras.GetElement(1, 2) * slice_index
                + ijk_to_ras.GetElement(1, 3)
            )
            bone_mask[slice_index] &= ras_y >= float(BONE_POSTERIOR_CUT_RAS_Y_MM)

    if BONE_SMOOTHING_KERNEL_MM > 0:
        spacing_kji = volume.GetSpacing()[::-1]
        kernel_size = []
        for axis_spacing in spacing_kji:
            size = max(1, int(np.ceil(BONE_SMOOTHING_KERNEL_MM / axis_spacing)))
            if size % 2 == 0:
                size += 1
            kernel_size.append(size)
        bone_mask = ndi.median_filter(
            bone_mask.astype(np.uint8),
            size=tuple(kernel_size),
            mode="nearest"
        ).astype(bool)

    if not np.any(bone_mask):
        raise RuntimeError(
            "No Bone voxels were produced. Check the TotalSegmentator task outputs."
        )

    brainstem_task_error = None
    try:
        brain_masks = _run_ts_task(TS_BRAIN_TASK, TS_BRAIN_LABELS)
        brainstem_mask = brain_masks["brainstem"]
    except Exception as brain_error:
        # Preserve all labels from the whole-body task if the optional,
        # license-required brain task is not available on this installation.
        brainstem_task_error = brain_error
        brainstem_mask = np.zeros(ct.shape, dtype=bool)
        print("Brainstem segmentation was skipped: %s" % brain_error)
    # Keep the requested Brain and Brainstem labels separate where the whole-
    # body brain mask overlaps the dedicated brainstem result.
    brain_mask = total_masks["brain"] & ~brainstem_mask

    lungs_mask = np.zeros(ct.shape, dtype=bool)
    for lung_label in (
        "lung_upper_lobe_left",
        "lung_lower_lobe_left",
        "lung_upper_lobe_right",
        "lung_middle_lobe_right",
        "lung_lower_lobe_right",
    ):
        lungs_mask |= total_masks[lung_label]

    deep_back_muscle_mask = (
        total_masks["autochthon_left"] | total_masks["autochthon_right"]
    )

    _add_final_segment("Bone", bone_mask, (0.90, 0.78, 0.48))
    _add_final_segment("Brain", brain_mask, (0.72, 0.45, 0.82))
    _add_final_segment("Brainstem", brainstem_mask, (0.88, 0.40, 0.42))
    _add_final_segment("Lungs", lungs_mask, (0.35, 0.67, 0.90), visible=False)
    _add_final_segment("Thyroid gland", total_masks["thyroid_gland"], (0.90, 0.32, 0.72))
    _add_final_segment("Deep back muscle", deep_back_muscle_mask, (0.84, 0.72, 0.28))
    _add_final_segment("Liver", total_masks["liver"], (0.70, 0.38, 0.22))
    _add_final_segment("Heart", total_masks["heart"], (0.90, 0.18, 0.20))

    segmentation.CreateClosedSurfaceRepresentation()
    slicer.util.selectModule("SegmentEditor")
    editor = slicer.modules.segmenteditor.widgetRepresentation().self().editor
    editor.setSegmentationNode(segmentation)
    editor.setSourceVolumeNode(volume)
    editor.setActiveEffectByName(None)
    print("TotalSegmentator complete. Added: Bone, Brain, Brainstem, Lungs (hidden), Thyroid gland, Deep back muscle, Liver, Heart.")
    print("Bone labels combined: %s" % ", ".join(sorted(bone_labels_used)))
    print("The paired autochthon_left/right labels were combined into Deep back muscle.")
    if brainstem_task_error is None:
        print("Brainstem was removed from the Brain mask to keep those two labels separate.")
    else:
        print("Brainstem segment is empty; set up the required TotalSegmentator license and rerun.")
except Exception as ts_error:
    print("Body processing completed, but TotalSegmentator add-on did not finish: %s" % ts_error)
    raise