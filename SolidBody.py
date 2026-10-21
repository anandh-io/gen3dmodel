"""Fresh-scene head/neck body mask plus a visible excluded-material segment.

Load the new CT, set it as the Red slice background, and run this script.
TotalSegmentator's body task is run automatically. The main Body combines its
body_trunc and Extremity outputs, then restores small nearby thresholded
components (for example, nose and ears) omitted by the model. Small posterior
components present only in the AI Extremity mask are removed before merging.
A second segment, Removed_bed, shows posterior thresholded objects and body voxels
trimmed next to it. Other excluded thresholded material is kept separately
and hidden by default. A final cleanup removes small disconnected posterior
fragments while protecting details in the upper 180 mm of the head.

This excluded segment is a visual audit aid; it can also contain arms or other
non-trunk objects, so inspect it before treating it as bed.
"""
import slicer
import numpy as np
import vtk
from scipy import ndimage as ndi

HU_MIN = -300
PATCH_DISTANCE_MM = 5.0       # Restore small omitted parts close to the body mask
MAX_PATCH_VOLUME_ML = 12.0    # Ignore large objects such as the bed/support
MIN_BED_COMPONENT_ML = 2.0    # Include smaller separated bed/support pieces
BED_MARGIN_MM = 8.0           # Remove a narrow safety margin beside detected support
HEAD_PRESERVE_DEPTH_MM = 180.0  # Protect upper-head details such as nose and ears
TEMP_NAME = "SolidBody_TotSeg_temp"
OUTPUT_NAME = "SolidBody"


def active_ct():
    try:
        node = slicer.app.layoutManager().sliceWidget("Red").sliceLogic().GetBackgroundLayer().GetVolumeNode()
        if node is not None:
            return node
    except Exception:
        pass
    nodes = slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode")
    if len(nodes) == 1:
        return nodes[0]
    if len(nodes) > 1:
        raise RuntimeError("Several volumes are loaded. Select the new CT as the Red slice background.")
    return None


def largest_component(mask):
    labels, count = ndi.label(mask)
    if count <= 1:
        return mask
    sizes = np.bincount(labels.ravel())
    sizes[0] = 0
    return labels == int(sizes.argmax())


volume = active_ct()
if volume is None:
    raise RuntimeError("Load the new CT and select it as the Red slice background.")

try:
    slicer.util.selectModule("TotalSegmentator")
    widget = slicer.modules.totalsegmentator.widgetRepresentation().self()
except Exception as exc:
    raise RuntimeError("TotalSegmentator is not available. Install/load its Slicer extension, then rerun.") from exc

for node in slicer.util.getNodesByClass("vtkMRMLSegmentationNode"):
    if node.GetName() == TEMP_NAME:
        slicer.mrmlScene.RemoveNode(node)

temp_seg = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode", TEMP_NAME)
temp_seg.CreateDefaultDisplayNodes()
temp_seg.SetReferenceImageGeometryParameterFromVolumeNode(volume)
widget.ui.inputVolumeSelector.setCurrentNode(volume)
task_index = widget.ui.taskComboBox.findData("body")
if task_index < 0:
    slicer.mrmlScene.RemoveNode(temp_seg)
    raise RuntimeError("This TotalSegmentator version does not provide the CT body task.")
widget.ui.taskComboBox.setCurrentIndex(task_index)
widget.ui.outputSegmentationSelector.setCurrentNode(temp_seg)
slicer.app.processEvents()
widget.onApplyButton()
slicer.app.processEvents()

# Read the trunk and extremity outputs separately so posterior bed contact can
# be trimmed from the extremity mask while retaining the trunk.
segmentation = temp_seg.GetSegmentation()
available = []
trunk_ids = []
extremity_ids = []
whole_body_ids = []
for i in range(segmentation.GetNumberOfSegments()):
    sid = segmentation.GetNthSegmentID(i)
    name = segmentation.GetSegment(sid).GetName()
    available.append(name)
    key = name.strip().lower().replace(" ", "_")
    if key == "body_trunc":
        trunk_ids.append(sid)
    elif key in ("extremity", "extremities", "body_extremities"):
        extremity_ids.append(sid)
    elif key in ("body", "body_mask"):
        whole_body_ids.append(sid)

if not trunk_ids and not whole_body_ids:
    slicer.mrmlScene.RemoveNode(temp_seg)
    raise RuntimeError("No body_trunc/body segment found. Returned: " + ", ".join(available))

array_shape = slicer.util.arrayFromVolume(volume).shape
trunk = np.zeros(array_shape, dtype=bool)
extremities = np.zeros(array_shape, dtype=bool)
for source_id in trunk_ids:
    part = slicer.util.arrayFromSegmentBinaryLabelmap(temp_seg, source_id, volume)
    if part is not None:
        trunk |= part.astype(bool)
for source_id in extremity_ids:
    part = slicer.util.arrayFromSegmentBinaryLabelmap(temp_seg, source_id, volume)
    if part is not None:
        extremities |= part.astype(bool)

if not trunk_ids:
    for source_id in whole_body_ids:
        part = slicer.util.arrayFromSegmentBinaryLabelmap(temp_seg, source_id, volume)
        if part is not None:
            trunk |= part.astype(bool)
    extremities[:] = False

body = trunk | extremities

if not np.any(body):
    slicer.mrmlScene.RemoveNode(temp_seg)
    raise RuntimeError("The TotalSegmentator body masks are empty.")

# Find large posterior objects outside the model mask. There may be several
# separate rails, so consider all qualifying connected components.
hu = slicer.util.arrayFromVolume(volume)
excluded = (hu > HU_MIN) & ~body
excluded_labels, excluded_count = ndi.label(excluded)
bed_candidate = np.zeros(body.shape, dtype=bool)
bed_removed_from_model = np.zeros(body.shape, dtype=bool)
near_bed = np.zeros(body.shape, dtype=bool)
bed_spacing = volume.GetSpacing()[::-1]
body_center_kji = ndi.center_of_mass(trunk if np.any(trunk) else body)
ijk_to_ras = vtk.vtkMatrix4x4()
volume.GetIJKToRASMatrix(ijk_to_ras)

def ras_y(center_kji):
    p = ijk_to_ras.MultiplyPoint((center_kji[2], center_kji[1], center_kji[0], 1.0))
    return p[1]

def ras_z(center_kji):
    p = ijk_to_ras.MultiplyPoint((center_kji[2], center_kji[1], center_kji[0], 1.0))
    return p[2]

# Inspect voxels contributed only by TotalSegmentator's Extremity output.
# Small posterior extremity-only components can be support prongs attached to
# the trunk mask. Remove those before combining masks; preserve the trunk and
# the upper head where nose/ear detail is located.
source_removed = np.zeros(body.shape, dtype=bool)
if np.any(trunk) and np.any(extremities):
    extremity_only = extremities & ~trunk
    extremity_labels, extremity_count = ndi.label(extremity_only)
    if extremity_count:
        extremity_sizes = np.bincount(extremity_labels.ravel())
        max_fragment_voxels = int((MAX_PATCH_VOLUME_ML * 1000.0) / np.prod(volume.GetSpacing()))
        small_ids = np.flatnonzero((extremity_sizes > 0) & (extremity_sizes <= max_fragment_voxels))
        small_ids = small_ids[small_ids > 0]
        if small_ids.size:
            centers = ndi.center_of_mass(extremity_only, extremity_labels, small_ids.tolist())
            tk, tj, ti = np.where(trunk)
            trunk_z = (ijk_to_ras.GetElement(2, 0) * ti
                       + ijk_to_ras.GetElement(2, 1) * tj
                       + ijk_to_ras.GetElement(2, 2) * tk
                       + ijk_to_ras.GetElement(2, 3))
            upper_head_cutoff_z = float(np.max(trunk_z)) - HEAD_PRESERVE_DEPTH_MM
            del tk, tj, ti, trunk_z
            posterior_ids = [
                int(label_id) for label_id, center in zip(small_ids, centers)
                if (ras_y(center) < ras_y(body_center_kji)
                    and ras_z(center) < upper_head_cutoff_z)
            ]
            if posterior_ids:
                source_removed = np.isin(extremity_labels, posterior_ids)
                extremities &= ~source_removed
                body = trunk | extremities
    del extremity_labels

excluded = (hu > HU_MIN) & ~body
excluded_labels, excluded_count = ndi.label(excluded)

if excluded_count:
    sizes = np.bincount(excluded_labels.ravel())
    sizes[0] = 0
    min_bed_voxels = int((MIN_BED_COMPONENT_ML * 1000.0) / np.prod(volume.GetSpacing()))
    candidate_ids = np.flatnonzero(sizes >= min_bed_voxels)
    candidate_ids = candidate_ids[candidate_ids > 0]
    if candidate_ids.size:
        centers = ndi.center_of_mass(excluded, excluded_labels, candidate_ids.tolist())
        posterior_ids = [
            int(label_id) for label_id, center in zip(candidate_ids, centers)
            if np.isfinite(center[0]) and ras_y(center) < ras_y(body_center_kji)
        ]
        if posterior_ids:
            bed_candidate = np.isin(excluded_labels, posterior_ids)
            bed_radii = np.ceil(BED_MARGIN_MM / np.asarray(bed_spacing)).astype(int)
            bk, bj, bi = np.ogrid[-bed_radii[0]:bed_radii[0] + 1,
                                  -bed_radii[1]:bed_radii[1] + 1,
                                  -bed_radii[2]:bed_radii[2] + 1]
            bed_structure = ((bk * bed_spacing[0]) ** 2
                             + (bj * bed_spacing[1]) ** 2
                             + (bi * bed_spacing[2]) ** 2) <= BED_MARGIN_MM ** 2
            near_bed = ndi.binary_dilation(bed_candidate, structure=bed_structure)
            bed_removed_from_model = body & near_bed
            body &= ~near_bed
bed_removed = source_removed | bed_candidate | bed_removed_from_model

# Restore small CT-positive components near the body, except in the bed margin.
spacing_kji = volume.GetSpacing()[::-1]
radii = np.ceil(PATCH_DISTANCE_MM / np.asarray(spacing_kji)).astype(int)
kk, jj, ii = np.ogrid[-radii[0]:radii[0] + 1,
                       -radii[1]:radii[1] + 1,
                       -radii[2]:radii[2] + 1]
nearby_structure = ((kk * spacing_kji[0]) ** 2
                    + (jj * spacing_kji[1]) ** 2
                    + (ii * spacing_kji[2]) ** 2) <= PATCH_DISTANCE_MM ** 2
near_body = ndi.binary_dilation(body, structure=nearby_structure)
patch_source = (hu > HU_MIN) & ~body & ~near_bed & ~source_removed
component_labels, patch_count = ndi.label(patch_source)
if patch_count:
    sizes = np.bincount(component_labels.ravel())
    touching_labels = np.unique(component_labels[near_body & patch_source])
    max_patch_voxels = int((MAX_PATCH_VOLUME_ML * 1000.0) / np.prod(volume.GetSpacing()))
    patch_ids = touching_labels[
        (touching_labels > 0) & (sizes[touching_labels] <= max_patch_voxels)
    ]
    if patch_ids.size:
        body |= np.isin(component_labels, patch_ids)

# Remove small disconnected posterior fragments that remain inside the model
# mask (or were restored above), while protecting nose/ear details in the
# upper head region.
body_k, body_j, body_i = np.where(body)
body_z = (ijk_to_ras.GetElement(2, 0) * body_i
          + ijk_to_ras.GetElement(2, 1) * body_j
          + ijk_to_ras.GetElement(2, 2) * body_k
          + ijk_to_ras.GetElement(2, 3))
upper_head_cutoff_z = float(np.max(body_z)) - HEAD_PRESERVE_DEPTH_MM
del body_k, body_j, body_i, body_z

body_labels, body_component_count = ndi.label(body)
if body_component_count:
    body_sizes = np.bincount(body_labels.ravel())
    max_fragment_voxels = int((MAX_PATCH_VOLUME_ML * 1000.0) / np.prod(volume.GetSpacing()))
    small_body_ids = np.flatnonzero((body_sizes > 0) & (body_sizes <= max_fragment_voxels))
    small_body_ids = small_body_ids[small_body_ids > 0]
    if small_body_ids.size:
        body_centers = ndi.center_of_mass(body, body_labels, small_body_ids.tolist())
        posterior_fragment_ids = [
            int(label_id) for label_id, center in zip(small_body_ids, body_centers)
            if (ras_y(center) < ras_y(body_center_kji)
                and ras_z(center) < upper_head_cutoff_z)
        ]
        if posterior_fragment_ids:
            posterior_fragments = np.isin(body_labels, posterior_fragment_ids)
            body &= ~posterior_fragments
            bed_removed |= posterior_fragments
del body_labels

# Recompute the final excluded material after bed removal and small-part repair.
excluded = (hu > HU_MIN) & ~body
bed_removed &= excluded
other_excluded = excluded & ~bed_removed

for node in slicer.util.getNodesByClass("vtkMRMLSegmentationNode"):
    if node.GetName() == OUTPUT_NAME:
        slicer.mrmlScene.RemoveNode(node)

out = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode", OUTPUT_NAME)
out.CreateDefaultDisplayNodes()
out.SetReferenceImageGeometryParameterFromVolumeNode(volume)
outseg = out.GetSegmentation()

body_id = outseg.AddEmptySegment("Body", "Body")
outseg.GetSegment(body_id).SetColor(0.35, 0.72, 0.42)
slicer.util.updateSegmentBinaryLabelmapFromArray(body.astype(np.uint8), out, body_id, volume)

bed_id = outseg.AddEmptySegment("Removed_bed", "Removed bed/support")
outseg.GetSegment(bed_id).SetColor(0.95, 0.35, 0.12)
slicer.util.updateSegmentBinaryLabelmapFromArray(bed_removed.astype(np.uint8), out, bed_id, volume)
other_id = outseg.AddEmptySegment("Other_excluded", "Other excluded thresholded material")
outseg.GetSegment(other_id).SetColor(0.95, 0.65, 0.15)
slicer.util.updateSegmentBinaryLabelmapFromArray(other_excluded.astype(np.uint8), out, other_id, volume)
out.GetDisplayNode().SetSegmentVisibility(bed_id, True)
out.GetDisplayNode().SetSegmentVisibility(other_id, False)
out.CreateClosedSurfaceRepresentation()
slicer.mrmlScene.RemoveNode(temp_seg)

spacing = volume.GetSpacing()
body_ml = int(np.count_nonzero(body)) * float(np.prod(spacing)) / 1000.0
excluded_ml = int(np.count_nonzero(bed_removed)) * float(np.prod(spacing)) / 1000.0
print("Created SolidBody from:", volume.GetName())
print("Body volume after small-part restoration: %.1f mL" % body_ml)
source_removed_ml = int(np.count_nonzero(source_removed)) * float(np.prod(spacing)) / 1000.0
print("Posterior Extremity-only pieces removed: %.1f mL" % source_removed_ml)
print("Removed posterior bed/support candidates: %.1f mL" % excluded_ml)
print("Inspect green Body and orange Removed_bed; confirm the orange components are bed rails before use.")
