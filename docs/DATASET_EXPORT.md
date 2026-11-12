# Export HeadNeck research data

In Gen3DModel's Results section, click **Export Dataset**. Select or enter your
main dataset folder (it may have any name, such as `HeadNeck_Research` or
`DATASET_R`, and may be a new folder), enter a patient number such as `1`
(formatted as `HN_001`) or a complete ID such as `HN_001`, and choose
**Create new patient** or **Update existing patient**. Required folders are
created before patient files are written on the first export.
Review the reference CT and segmentation selectors, then click **Export**.
The folder is remembered after a successful export; the patient field has a fixed HN_ prefix with only digits editable. The first
unused positive number is suggested from all three storage locations (including
incomplete entries), or 1 for an empty dataset. You may override the suggestion;
existing patients are never renumbered. After a successful create, the next unused
number is suggested. Update mode leaves the number under manual control.

Updates require confirmation and replace only the named patient's three files,
plus the shared metadata's `numTraining` count. Other patient files are untouched.

```text
DATASET_R/
  Scenes/
    HN_001.mrb
  dataset/
    cts/
      HN_001_0000.nii.gz
    labels/
      HN_001.nii.gz
    dataset.json
```

The MRB contains the complete current Slicer scene. CT and labels use the selected
CT's exact voxel grid. Segment names map to class IDs, not display colors or segment
order. The removed-bed/support diagnostic is excluded from training labels.
Only segments with their per-segment visibility enabled are written to the
training labelmap. Hidden segment voxels remain background (0). Class IDs in
dataset.json are retained, even for hidden classes; they are never renumbered.
The MRB still contains all scene data and segments, including hidden ones.
Selecting a segmentation automatically selects its recorded reference CT. If the
segmentation was made on an interpolated CT, that CT is exported with its labels;
the original CT remains in the MRB along with other loaded scene data.
The exporter rejects overlapping masks, unknown segment names, missing required
classes, transformed inputs, and a CT that differs from the segmentation's recorded
reference. Harden transforms and finish segmentation before exporting.

For a new dataset, labels are `background=0`, then Body, Bone, Eyes, Brain,
Spinal cord, Internal jugular vein, Parotid, Thyroid gland, Heart, Lungs, Liver,
Deep back muscle, Air, OtherOrg, Fat as IDs 1–15, and optional GTV as ID 16.
Cases without GTV retain that class in metadata but have no GTV voxels.
For an existing dataset, its
integer class mapping is reused unchanged, even if its class order differs.
All required class names must exist. Only single-channel CT `.nii.gz` datasets
with unique consecutive integer class IDs are supported; incompatible metadata
is reported rather than rewritten or guessed. Extra metadata fields are preserved.
An older dataset without a GTV mapping cannot receive a visible GTV segment until
its mapping is explicitly extended; the exporter will report the unmapped class
instead of changing existing class IDs automatically.

Existing CT/label pairs are checked for readable voxel data, matching geometry,
and allowed class values. Missing pairs, missing scenes, and patient subfolders
are reported. Problems belonging to other patients block export until repaired.
An explicit update can repair an incomplete entry for the selected patient.
`numTraining` counts verified CT/label pairs, rather than the largest patient ID.

Files are first written to a temporary staging folder under the selected root.
NIfTI geometry and class values and the MRB archive are checked before committing.
A failed replacement rolls back this patient's files and metadata. An export lock
prevents simultaneous writes by this exporter. A machine/process crash during
commit may require recovery: do not delete retained `.dataset-export-*` backups;
inspect them before removing a stale `.dataset-export.lock` file.

The writer is delivered with `/ui`; all image data and filesystem operations stay
local to Slicer. Deploy the updated API and reopen Gen3DModel to load this feature.

This is a custom storage layout. nnU-Net training tools expect imagesTr and
labelsTr under a DatasetXXX_Name directory, so organize a training copy in that
standard layout when preparing training. Existing exports in Original_Data and
nnUNet_Dataset are never renamed automatically; export stops with migration
instructions to avoid creating a second, disconnected patient collection.
