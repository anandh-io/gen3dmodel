# Export HeadNeck research data

In Gen3DModel's Results section, click **Export Dataset**. Select or enter your
main dataset folder (it may have any name, such as `HeadNeck_Research` or
`DATASET_R`, and may be a new folder), enter a patient number such as `1`
(formatted as `HN_001`) or a complete ID such as `HN_001`, and choose
**Create new patient** or **Update existing patient**. Required folders are
created before patient files are written on the first export.
Review the reference CT and segmentation selectors, then click **Export**.
The folder is remembered after a successful export; the patient field has a fixed HN_ prefix with an editable patient suffix (letters, digits, underscores, hyphens or dots). The first
unused positive number is suggested from all three storage locations (including
incomplete entries), or 1 for an empty dataset. You may override the suggestion;
existing patients are never renumbered. After a successful create, the next unused
number is suggested. Update mode leaves the number under manual control.

Updates require confirmation and replace only the named patient's three files,
plus that patient's tracking record and the shared metadata's `numTraining` count. Other patient files are untouched.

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
order. The Support diagnostic is excluded from training labels.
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

For a new dataset, IDs are background=0, Air=1, Body=2, Bone=3, Brain=4,
Eyes=5, Lungs=6, Thyroid=7, CS=8, Other=9, GTV=10, Parotid=11.
Brain includes Spinal cord. CS merges jugular veins, Liver, Heart and OtherOrg.
Deep back muscle predictions are discarded. Support is reference-only and never
appears in training labels. GTV remains in metadata even when absent in a case.
See [Final classes](FINAL_CLASSES.md) for the complete mapping.
Old dataset class schemes are rejected; use a new dataset folder rather than
changing an existing dataset's IDs.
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

## Patient identity and duplicate protection

The fixed `HN_` prefix remains visible in the export field. Enter `PATIENT_A12` to create `HN_PATIENT_A12_0000.nii.gz`, `HN_PATIENT_A12.nii.gz`, and `HN_PATIENT_A12.mrb`. Numeric suffixes retain the old zero-padding (`1` becomes `HN_001`). IDs are restricted to filename-safe ASCII characters; case-only duplicates are rejected. Filenames remain flat inside `cts` and `labels`.

`dataset/dataset.json` retains all standard training fields and class IDs. A custom `gen3dmodel.patients` object stores each exported `patientId`, relative CT/label/scene paths, included classes, UTC creation/update timestamps, and available source DICOM PatientID/StudyInstanceUID. This metadata remains local. No extra files or patient subfolders are added to the training directories.

Create rejects an existing filename or registered ID. Update rejects a missing entry and requires confirmation in the UI. When available, source DICOM PatientID blocks exporting the same patient under a different ID or updating an entry using another patient's CT. Legacy exports without recorded source identifiers remain usable and gain a tracking record when explicitly updated. Source-identity duplicate detection cannot retroactively identify unrecorded legacy cases, nor CTs without a reliable DICOM PatientID. Without that source identifier, duplicate checking uses the chosen filename ID.

All metadata and patient files participate in the same staged verification/rollback transaction. Other patient entries and the class-to-ID mapping remain unchanged. The custom `Scenes`, `dataset/cts`, and `dataset/labels` folder layout is preserved; nnU-Net's conventional `imagesTr`/`labelsTr` layout still requires a separate training import/mapping step.

## Export performance and validation

The confirmation dialog performs only structure/ID checks. The writer validates the dataset once under its export lock. NIfTI verification keeps gzip streams open for sequential reads instead of reopening compressed CT/label files for each slice. It still checks CT/label geometry, finite values, allowed class IDs and nonempty labels.

`gen3dmodel.verifiedPairs` records successful pair validation with class mapping and file size, modification/creation-change timestamps and file identity. Unchanged pairs reuse that result; new, changed, unrecorded or mapping-changed pairs are scanned again. This cache detects ordinary filesystem changes, not adversarial changes that preserve all file signatures. `inspect_dataset(..., force_verify=True)` bypasses cached checks for other existing cases. Folder structure, pairing and scene-file existence are checked each time. The selected patient's newly staged CT/labels are always fully verified before commit.

Scene saving still writes the complete current scene to MRB, followed by ZIP integrity verification. That includes all loaded volumes, RTSTRUCTs and segmentations, not only visible labels, and can remain expensive with a large scene. MRB is a recovery artifact; training consumes CT, labels and dataset.json. Export currently retains MRB as requested. Console and success report now show individual stage durations and total export time, including scene saving and archive checking.

A synthetic compressed 192 x 192 x 96 CT/label pair measured 1.392 seconds with the previous slice-reading method versus 0.047 seconds with persistent streams. This is a validation-only benchmark, not a promised total export time.
