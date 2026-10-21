"""Fresh-scene head/neck body mask plus a visible excluded-material segment.

Load the new CT, set it as the Red slice background, and run this script.
TotalSegmentator's body task is run automatically. The main Body combines its
body_trunc and Extremity outputs, then restores small nearby thresholded
components (for example, nose and ears) omitted by the model. A second segment,
Excluded_bed_candidates, shows thresholded CT material still outside Body.

This excluded segment is a visual audit aid; it can also contain arms or other
non-trunk objects, so inspect it before treating it as bed.
"""
import slicer
import numpy as np
from scipy import ndimage as ndi

HU_MIN = -300
PATCH_DISTANCE_MM = 5.0       # Restore small omitted parts close to the body mask
MAX_PATCH_VOLUME_ML = 12.0    # Ignore large objects such as the bed/support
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

# Combine the anatomy-bearing outputs. In this extension version, the head and
# hands are in Extremity, while body_trunc contains the torso and neck.
segmentation = temp_seg.GetSegmentation()
available = []
body_ids = []
for i in range(segmentation.GetNumberOfSegments()):
    sid = segmentation.GetNthSegmentID(i)
    name = segmentation.GetSegment(sid).GetName()
    available.append(name)
    key = name.strip().lower().replace(" ", "_")
    if key in ("body_trunc", "extremity", "extremities", "body_extremities"):
        body_ids.append(sid)

if not body_ids:
    # Compatibility with versions that return one complete body segment.
    for i in range(segmentation.GetNumberOfSegments()):
        sid = segmentation.GetNthSegmentID(i)
        if segmentation.GetSegment(sid).GetName().strip().lower() in ("body", "body_mask"):
            body_ids.append(sid)

if not body_ids:
    slicer.mrmlScene.RemoveNode(temp_seg)
    raise RuntimeError("No body_trunc/body segment found. Returned: " + ", ".join(available))

body = np.zeros(slicer.util.arrayFromVolume(volume).shape, dtype=bool)
for source_id in body_ids:
    part = slicer.util.arrayFromSegmentBinaryLabelmap(temp_seg, source_id, volume)
    if part is not None:
        body |= part.astype(bool)

if not np.any(body):
    slicer.mrmlScene.RemoveNode(temp_seg)
    raise RuntimeError("The TotalSegmentator body masks are empty.")

# Drop disconnected scanner/support specks while keeping the connected patient mask.
body = largest_component(body)
hu = slicer.util.arrayFromVolume(volume)
excluded = (hu > HU_MIN) & ~body

# Restore small CT-positive components near the model surface. This is aimed
# at facial details such as nose/ears; the large bed remains excluded.
spacing_kji = volume.GetSpacing()[::-1]
radii = np.ceil(PATCH_DISTANCE_MM / np.asarray(spacing_kji)).astype(int)
kk, jj, ii = np.ogrid[-radii[0]:radii[0] + 1,
                       -radii[1]:radii[1] + 1,
                       -radii[2]:radii[2] + 1]
nearby_structure = ((kk * spacing_kji[0]) ** 2
                    + (jj * spacing_kji[1]) ** 2
                    + (ii * spacing_kji[2]) ** 2) <= PATCH_DISTANCE_MM ** 2
near_body = ndi.binary_dilation(body, structure=nearby_structure)
excluded_labels, excluded_count = ndi.label(excluded)
if excluded_count:
    sizes = np.bincount(excluded_labels.ravel())
    touching_labels = np.unique(excluded_labels[near_body & excluded])
    max_patch_voxels = int((MAX_PATCH_VOLUME_ML * 1000.0) / np.prod(volume.GetSpacing()))
    patch_labels = touching_labels[
        (touching_labels > 0) & (sizes[touching_labels] <= max_patch_voxels)
    ]
    if patch_labels.size:
        body |= np.isin(excluded_labels, patch_labels)
        excluded = (hu > HU_MIN) & ~body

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

excluded_id = outseg.AddEmptySegment("Excluded_bed_candidates", "Excluded bed candidates")
outseg.GetSegment(excluded_id).SetColor(0.95, 0.35, 0.12)
slicer.util.updateSegmentBinaryLabelmapFromArray(excluded.astype(np.uint8), out, excluded_id, volume)
out.GetDisplayNode().SetSegmentVisibility(excluded_id, True)
out.CreateClosedSurfaceRepresentation()
slicer.mrmlScene.RemoveNode(temp_seg)

spacing = volume.GetSpacing()
body_ml = int(np.count_nonzero(body)) * float(np.prod(spacing)) / 1000.0
excluded_ml = int(np.count_nonzero(excluded)) * float(np.prod(spacing)) / 1000.0
print("Created SolidBody from:", volume.GetName())
print("Body volume after small-part restoration: %.1f mL" % body_ml)
print("Excluded thresholded material: %.1f mL" % excluded_ml)
print("The orange segment is excluded material for inspection, not a guaranteed bed-only mask.")
