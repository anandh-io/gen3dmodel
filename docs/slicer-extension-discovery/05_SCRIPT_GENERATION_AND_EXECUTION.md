# Script generation and local execution

**VERIFIED SOURCE**. Sources: [build_pipeline_script](../../api/index.py#L44), [build_ct_enhancement_script](../../api/index.py#L94), [run_pipeline](../../solidbody_pipeline/pipeline.py#L63).

## Segmentation generator

The order is `config -> slicer_support -> progress -> air_fat -> partition -> totalsegmentator -> body -> bone -> pipeline`. The generator reads each source as UTF-8, JSON-quotes the source map and module list, creates a package if absent, then creates/replaces `ModuleType` entries in `sys.modules`. It assigns `__package__`, compiles and executes each module, and finally invokes `run_pipeline` with the four selected keywords.

There is no external template engine. JSON quoting solves Python source-string escaping; it does not provide trust or integrity. Package namespaces are global to the caller. In-memory module state, including fingerprint caches, resets when modules are replaced; persisted model/cache files remain. Generation reads current deployed files on every request and has no immutable script manifest/signature.

## Enhancement generator

| target | Modules | Entry / behavior |
|---|---|---|
| original / 2.5 | slicer_support | Synthetic `Original_CT.py`: select and validate native CT; no interpolation |
| 1 | slicer_support, ct_resampling | `CT_Interpolated_1mm.py` invokes no-argument `run_ct_interpolation()` |
| 0.5 | slicer_support, ct_resampling_0_5mm | `CT_Interpolated_0_5mm.py` passes explicit output name and spacing |

Both interpolation paths preserve orientation/physical coverage using source-derived dimensions, half-voxel support alignment and linear `map_coordinates(order=1, mode='nearest', prefilter=False)`. Here `nearest` controls sampling beyond array bounds; it does not change linear interpolation into nearest-neighbor intensity interpolation. Float32 output is used. No fixed dimensions such as 562×562×440 are promised. [1 mm algorithm](../../solidbody_pipeline/ct_resampling.py#L236), [0.5 mm algorithm](../../solidbody_pipeline/ct_resampling_0_5mm.py#L590).

The implementations differ:

* **1 mm:** complete NumPy Float32 allocation, one output slice at a time, then Slicer volume update/copy; strict ownership/name conflict checks; only a segmentation exactly named `SolidBody` is considered for overlay; range/physical-coordinate comparisons; progress printed every eight slices. [entry](../../solidbody_pipeline/ct_resampling.py#L533).
* **0.5 mm:** writes 16-row chunks into VTK-backed Float32 output; a Windows memory probe checks output bytes plus a 2-GiB reserve; all segmentation data/geometry are snapshotted; reference-matched overlay selection; output names can be suffixed if an existing volume is unowned. It uses a noncancellable modal busy dialog. [entry](../../solidbody_pipeline/ct_resampling_0_5mm.py#L693).

A suffixed 0.5-mm output is not automatically selected by the segmentation API: `get_pipeline_ct` requires the canonical exact name. The new extension must not treat these operations as one uniform current endpoint implementation. [output selection](../../solidbody_pipeline/ct_resampling_0_5mm.py#L439), [input selection](../../solidbody_pipeline/slicer_support.py#L70).

## Stages and outputs

The pipeline validates the input before the progress dialog. It creates/resumes a body result, runs manual cut or AI body, smooths/seals the exterior, creates fixed-voxel skin and persists compressed envelope references. It runs total plus three sequential specialist tasks, audits/imports/groups predictions, applies partial ownership, then prompts to continue to Air/Fat. Final Air island cleanup occurs after priority subtraction, residual fill covers remaining interior voxels, and stored masks are re-read for overlap/gap/outside checks. Final surfaces, visibility and opacity are set locally.

Nine displayed milestones are preparation, body, total, craniofacial, head/neck, glands/cavities, Air, Fat and final display. Percentages count stages and are not runtime estimates. CLI windows/parts describe the current pass, not the whole pipeline. [progress implementation](../../solidbody_pipeline/progress.py#L19), [pipeline callbacks](../../solidbody_pipeline/pipeline.py#L141).

The CLI stores CT and per-task NIfTI masks under `<temp>/SlicerTotalSegmentatorCache/<input-sha256>/`, including attempt folders, `totalsegmentator.log` and `task_audit.json`. Fingerprints include voxels, dtype, dimensions, spacing and affine. Checks require readable integer masks matching dimensions/affine, successful exit status and task-specific nonempty labels. Cache files can contain patient images and local paths. The backend receives none of these data. [CLI runner](../../solidbody_pipeline/totalsegmentator.py#L210).

Final scene outputs are volumes, segmentations, closed-surface representations and attributes/audits. There is no automatic final `.seg.nrrd`, `.mrb`, STL or filesystem export. No API path delivers local results or URLs to them. The standalone `Check_Unused_Voxels.py` audit is not exposed through either route.

## Repetition, failure and cancellation

Safe scene resume is selective; ambiguous matching outputs raise rather than guess. An earlier partial group may be removed after a local confirmation. Validation and checkpoint attributes support recovery but do not provide a transaction/rollback guarantee. Some failures leave scene nodes/cache files. A normal `run_pipeline` return does not prove success, because extraction/Fat errors are caught and displayed. [error/resume paths](../../solidbody_pipeline/pipeline.py#L650).

Cancel buttons are removed; the CLI runner has no timeout/terminate protocol. On orchestration exceptions it can still wait for a child. `processEvents()` and polling allow some GUI updates but do not make long NumPy/SciPy/effect calls asynchronous. No structured progress callback or error/result object is returned to the future extension. Download progress, server generation completion and local execution progress must be distinct future states.

**PROPOSED adapter:** asynchronous network work, main-thread MRML/Qt execution, one active run, structured stage events and results, explicit skipped/failed/cancelled states, supported checkpoint cancellation and output references. This discovery implements none of those changes.
