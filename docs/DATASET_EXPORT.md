# Export HeadNeck research data

In Gen3DModel's Results section, click **Export Dataset**. Select or enter your
main dataset folder (it may have any name, such as `HeadNeck_Research` or
`DATASET_R`, and may be a new folder), enter the original patient ID (for
example `2603826`, `A16E693`, or `HN_001`), and choose
**Create new patient** or **Update existing patient**. Required folders are
created before patient files are written on the first export.
Review the reference CT and segmentation selectors, then click **Export**.
The folder is remembered after a successful export. When the selected CT has a
DICOM Patient ID, it is filled into the patient field automatically; mixed
alphanumeric IDs are preserved and may be edited before export. No automatic
`001`, `002`, … numbering is used.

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

New datasets use background ID 0 and the existing IDs 1–21 for Air, Body,
Skull, Mandible, costal_cartilages, Brain, SpinalCord, Eye_L/R, Submandibular_L/R,
Parotid_L/R, Thyroid, InternalJugular_L/R, CricoidCartilage, SubclavianArtery_L/R
and CommonCarotidArtery_L/R, in that order. ThyroidCartilage uses ID 22 and
Hyoid uses ID 23. Trachea uses ID 24. Oesophagus uses ID 25.
InternalCarotid_L and InternalCarotid_R use IDs 26 and 27 respectively.
Brainstem uses ID 28. Use a new dataset folder when adding Brainstem.
Existing 27-class datasets continue to accept scenes without Brainstem.
Empty manual segments stay in the MRB without changing the training schema.
When exporting visible manual contours, use a new dataset folder. The export
reserves ID 28 for Brainstem and assigns IDs 29-32 to Cochlea_L, Cochlea_R,
OpticChiasm and CavernousSinus, respectively. A missing Brainstem prediction
contributes no voxels.
Air keeps ID 1 and excludes
Trachea in split datasets. Support and optional GTV remain auxiliary scene segments.
Only visible classes contribute voxels to the training mask.

Use a new dataset folder for the 27-class mapping. Existing 25-class datasets
continue to accept scenes without the internal carotid pair. The specialist
task creates both segments even when one prediction is empty.

To export Oesophagus, run Tissues and Air + Trachea and select a new dataset
folder. Existing 24-class datasets remain compatible with scenes from before
Oesophagus was added. The exporter keeps these two mappings separate.

Existing 21- and 23-class datasets retain their IDs and combined Air masks.
For split Air and Trachea, choose a new dataset folder. Scenes with combined
Air cannot be mixed with split scenes in either direction. To convert a scene,
rerun Air + Trachea in Gen3DModel before exporting. The exporter requires one CT channel, consecutive integer class
IDs and `.nii.gz` files. Extra metadata fields are preserved.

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

The original patient ID is used as the filename stem with the required `HN_`
prefix. For example, `2603826` creates `HN_2603826_0000.nii.gz`,
`HN_2603826.nii.gz`, and `HN_2603826.mrb`; `A16E693` is preserved similarly.
An explicitly entered `HN_001` remains `HN_001`.
IDs are restricted to filename-safe ASCII characters; case-only duplicates are
rejected. Filenames remain flat inside `cts` and `labels`.

`dataset/dataset.json` retains all standard training fields and class IDs. A custom `gen3dmodel.patients` object stores each exported `patientId`, relative CT/label/scene paths, included classes, UTC creation/update timestamps, and available source DICOM PatientID/StudyInstanceUID. This metadata remains local. No extra files or patient subfolders are added to the training directories.

Create rejects an existing filename or registered ID. Update rejects a missing entry and requires confirmation in the UI. When available, source DICOM PatientID blocks exporting the same patient under a different ID or updating an entry using another patient's CT. Legacy exports without recorded source identifiers remain usable and gain a tracking record when explicitly updated. Source-identity duplicate detection cannot retroactively identify unrecorded legacy cases, nor CTs without a reliable DICOM PatientID. Without that source identifier, duplicate checking uses the chosen filename ID.

All metadata and patient files participate in the same staged verification/rollback transaction. Other patient entries and the class-to-ID mapping remain unchanged. The custom `Scenes`, `dataset/cts`, and `dataset/labels` folder layout is preserved; nnU-Net's conventional `imagesTr`/`labelsTr` layout still requires a separate training import/mapping step.

## Export performance and validation

The confirmation dialog performs only structure/ID checks. The writer validates the dataset once under its export lock. NIfTI verification keeps gzip streams open for sequential reads instead of reopening compressed CT/label files for each slice. It still checks CT/label geometry, finite values, allowed class IDs and nonempty labels.

`gen3dmodel.verifiedPairs` records successful pair validation with class mapping and file size, modification/creation-change timestamps and file identity. Unchanged pairs reuse that result; new, changed, unrecorded or mapping-changed pairs are scanned again. This cache detects ordinary filesystem changes, not adversarial changes that preserve all file signatures. `inspect_dataset(..., force_verify=True)` bypasses cached checks for other existing cases. Folder structure, pairing and scene-file existence are checked each time. The selected patient's newly staged CT/labels are always fully verified before commit.

Scene saving still writes the complete current scene to MRB, followed by ZIP integrity verification. That includes all loaded volumes, RTSTRUCTs and segmentations, not only visible labels, and can remain expensive with a large scene. MRB is a recovery artifact; training consumes CT, labels and dataset.json. Export currently retains MRB as requested. Console and success report now show individual stage durations and total export time, including scene saving and archive checking.

A synthetic compressed 192 x 192 x 96 CT/label pair measured 1.392 seconds with the previous slice-reading method versus 0.047 seconds with persistent streams. This is a validation-only benchmark, not a promised total export time.
