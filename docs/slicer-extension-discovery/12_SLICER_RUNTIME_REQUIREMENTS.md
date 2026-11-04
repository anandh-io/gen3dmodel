# Slicer runtime requirements and extension responsibilities

Verified findings below refer to source, not a supported-version certification. A local 3D Slicer 5.12.4 / Python 3.12 installation was available for inspection and tests. Supported Slicer/OS/Python ranges remain unknown until qualified.

## Dependencies and scene prerequisites

| Component | Existing requirement / source |
|---|---|
| Slicer application | MRML, volume/segmentation utilities, Qt, VTK, Segment Editor effects and display/layout APIs; [slicer_support.py](../../solidbody_pipeline/slicer_support.py), [pipeline.py](../../solidbody_pipeline/pipeline.py). A standalone pip package named slicer is insufficient. |
| Array/image libraries | NumPy, SciPy and VTK for masks/resampling; nibabel for model I/O/auditing; inspect imports in [totalsegmentator.py](../../solidbody_pipeline/totalsegmentator.py) and resampling modules. Additional model-package dependencies are installation-specific. Package/model versions are not comprehensively pinned here. |
| TotalSegmentator | Slicer extension/widget required for optional AI body path; local Python package/class maps, CLI executables, Torch/model dependencies required for internal inference. Model availability/license/download requirements depend on the installed task/version. |
| Execution platform | CLI discovery includes Windows `PythonSlicer.exe`/`TotalSegmentator.exe` assumptions in `_command_paths`; qualify other OSes before declaring support. |
| CT | Numeric CT volume with valid spacing/orientation, plausible HU values and no parent transform; validation is in `validate_original_ct` and `validate_interpolated_ct`. |
| Scene | Original selection uses active/background CT, provenance and uniqueness rules; interpolated targets require validated canonical named volumes. UI choice is not yet an explicit argument to `run_pipeline`. |

Backend requirements are separately pinned in [requirements.txt](../../requirements.txt): FastAPI 0.115.0 and Uvicorn 0.30.6. These are not a complete local Slicer dependency specification.

## Input selection and enhancement

[slicer_support.py](../../solidbody_pipeline/slicer_support.py) functions `get_active_ct`, `get_pipeline_ct`, `validate_original_ct` and `validate_interpolated_ct` enforce node selection and provenance. Native `original` and `2.5` are aliases for unchanged original CT, not a promise of 2.5 mm isotropic data. Targets `1` and `0.5` select existing validated outputs; pipeline does not first run enhancement.

[ct_resampling.py](../../solidbody_pipeline/ct_resampling.py) generates Float32 `CT_Interpolated_1mm` directly from original using linear interpolation, preserves lower voxel bounds and copies display settings. It builds a full array before copying into Slicer and has no equivalent memory preflight to the 0.5 mm path.

[ct_resampling_0_5mm.py](../../solidbody_pipeline/ct_resampling_0_5mm.py) also starts from original, uses VTK-backed allocation and 16-row chunks, checks available Windows memory with a 2 GiB reserve and uses linear interpolation. Output voxels scale with inverse voxel volume; interpolation does not create measured anatomical detail. Safe name-conflict suffixes in this path can conflict with the pipeline's canonical-name selector; an adapter must bind/resolve the actual returned node. Both helpers alter layouts and preserve scene overlays through different snapshot logic; qualify combined extension behavior.

## Local pipeline work

[pipeline.py](../../solidbody_pipeline/pipeline.py) `run_pipeline` validates input, creates/resumes a segmentation, builds external body/skin, optionally requests user confirmation, runs internal TotalSegmentator inference and specialist tasks, derives Air/Fat, enforces disjoint priority filling and audits coverage. [body.py](../../solidbody_pipeline/body.py) creates an outward fixed-voxel skin; legacy hollow-mm helpers/defaults are not the current shell mode. [partition.py](../../solidbody_pipeline/partition.py) reserves the skin and fills residual internal voxels as Fat. `RemovedBed_support` is a diagnostic segment outside the final class domain, not a competing tissue class.

[totalsegmentator.py](../../solidbody_pipeline/totalsegmentator.py) `_run_cli_task` and `run_total_task` manage subprocesses, caching, logs and label geometry checks. [bone.py](../../solidbody_pipeline/bone.py) executes craniofacial, head/neck bones/vessels and head glands tasks at normal quality, regardless of public speed; Eyes includes both optic nerves. [air_fat.py](../../solidbody_pipeline/air_fat.py) applies six-connected minimum-size filtering to Air only; current minimum is 1000 voxels, not the earlier conversational value 200.

For optional AI body extraction, `create_totalsegmentator_outer_body` sets input/output/task/speed/higher-order options but inherits other installed widget settings. Installed TotalSegmentator `onApplyButton` can set up packages/models and show installation prompts. Its external version is not pinned by this repository. Preflight must report actual device/model/runtime requirements; do not promise that every run uses GPU or that every task supports the selected quality.

## Results, temporary files and repetition

Outputs are local segmentation/volume nodes, display/surface representations and metadata/audits. There is no automatic exported mesh/file contract. Do not label closed-surface generation as a guaranteed saved model. Enhancement adds volume nodes and side-by-side layouts. The voxel checker [Check_Unused_Voxels.py](../../Check_Unused_Voxels.py) independently audits domain coverage/overlap without being an API route.

Model cache lives under the system temporary `SlicerTotalSegmentatorCache` directory and includes input NIfTI, task outputs, attempts, logs and audit JSON. No cleanup TTL exists. Resume decisions use input identity, pipeline and selected configuration/version attributes; they do not cover every potential future writable setting. Some intermediate nodes/results may remain after failure. Future adapter must report partial outputs, preserve unrelated scene nodes, and include normalized configuration identity in resume/cache policy.

## UI, timing, cancellation and outcome

Current pipeline uses a modal progress dialog, timers and parsed subprocess output; percentages are task-local and stages have unequal duration. Model downloads, CPU/GPU, CT extent/resolution, cache reuse and memory affect time. No reliable total duration estimate is implemented. Show stage + elapsed time and indeterminate progress when necessary.

Qt/MRML operations must remain on the Slicer main thread. Current source processes GUI events during long operations; moving all execution into a worker is unsafe. The extension should perform networking separately and schedule verified execution through a main-thread adapter with a run lock. Existing internal errors may be caught and reported through dialogs/logs without propagating a typed failure result. A returned `None` or absence of an exception is therefore not sufficient evidence of success.

Current scripts have no cooperative cancellation, subprocess timeout or safe rollback contract. Cancel must not falsely claim support. Future implementation needs checkpoints, process-tree shutdown where applicable, explicit partial-output policy and distinct completed/failed/cancelled outcomes. Do not forcibly terminate the Slicer process.

Backend owns configuration definitions, stage descriptions, schemas and artifact requirements. Local extension owns node objects/binding tokens, credentials, thread scheduling, run lock, actual progress/outcome display, memory/scene preflight and local result navigation. Successful operation requires both sides to honor the adapter contract.

Reference for Slicer-specific APIs: [official script repository](https://slicer.readthedocs.io/en/latest/developer_guide/script_repository.html). The generated code, rather than that reference alone, determines this project's actual requirements.
